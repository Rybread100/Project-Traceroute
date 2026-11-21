"""Parsers for the output of traceroute(8), paris-traceroute, Dublin traceroute and Yarrp."""

from __future__ import annotations

import json
import re

from .model import Probe, Trace

_IP = r"\d{1,3}(?:\.\d{1,3}){3}"
_HOP = re.compile(r"^\s*(\d+)\s+(.*)$")
_TOKEN = re.compile(
    rf"\((?P<paren>{_IP})\)"  # "name (1.2.3.4)"
    rf"|(?P<ip>{_IP})"  # bare address (-n)
    r"|(?P<rtt>\d+(?:\.\d+)?)\s*ms"  # "0.123 ms" or "0.123ms"
    r"|(?P<star>\*)"
)
_HEADER_DST = re.compile(rf"\(({_IP})\)")
_MDA_LINE = re.compile(r"^(\d+)\s+(\S+)\s+->\s+(\S+)\s+\[")
_MDA_FLOW = re.compile(r"(?<=[ {])(\d+)[*!? ](\d+)(?=[,} ])")
_LATTICE_LINE = re.compile(r"^(\S+)\s+->\s+\[(.*)\]")


def parse_traceroute(text: str, tool: str = "traceroute", algorithm: str = "classic") -> Trace:
    """Parse the hop table printed by traceroute(8) or paris-traceroute.

    Both print ``TTL  addr rtt rtt addr2 rtt ...`` with ``*`` for lost probes.
    Hostnames are ignored unless followed by the address in parentheses, so
    run the tools with ``-n`` or keep the default ``name (addr)`` format.
    """
    dst = ""
    probes: list[Probe] = []
    for line in text.splitlines():
        if not dst and "traceroute to" in line:
            m = _HEADER_DST.search(line)
            dst = m.group(1) if m else ""
            continue
        m = _HOP.match(line)
        if not m:
            continue
        ttl, rest = int(m.group(1)), m.group(2)
        current: str | None = None
        named = "(" in rest
        for tok in _TOKEN.finditer(rest):
            if tok.group("paren"):
                current = tok.group("paren")
            elif tok.group("ip"):
                if not named:  # with "name (ip)" output a bare IP is the name
                    current = tok.group("ip")
            elif tok.group("rtt"):
                probes.append(Probe(ttl, current, float(tok.group("rtt"))))
            elif tok.group("star"):
                probes.append(Probe(ttl))
    return Trace(tool, algorithm, dst, probes)


def parse_mda(text: str, tool: str = "paris-traceroute") -> Trace:
    """Parse ``paris-traceroute -a mda`` output.

    Progress lines ``TTL  A -> B [flows...]`` tell us which hop each address
    sits at (A at hop TTL, B at TTL+1; ``None`` is an unresponsive hop). The
    final ``Lattice:`` section (``A -> [ B, C ]``) is the authoritative link
    list; progress lines alone can omit a sibling link.
    """
    dst = ""
    hop_of: dict[str, int] = {}
    progress: list[tuple[str, str]] = []
    lattice: list[tuple[str, str]] = []
    in_lattice = False
    sent: set[tuple[str, str]] = set()  # (ttl, flow) pairs listed by the tool
    for line in text.splitlines():
        if not dst and line.startswith("mda to"):
            m = _HEADER_DST.search(line)
            dst = m.group(1) if m else ""
            continue
        if line.startswith("Lattice:"):
            in_lattice = True
            continue
        if in_lattice:
            m = _LATTICE_LINE.match(line)
            if m and m.group(1) != "None":
                for b in re.findall(_IP, m.group(2)):
                    lattice.append((m.group(1), b))
            continue
        m = _MDA_LINE.match(line)
        if not m:
            continue
        ttl, a, b = int(m.group(1)), m.group(2), m.group(3)
        sent.update(tok for tok in _MDA_FLOW.findall(line) if tok[0] != "0")
        for hop, addr in ((ttl, a), (ttl + 1, b)):
            if hop >= 1 and addr != "None":
                hop_of.setdefault(addr, hop)
        if a != "None" and b != "None":
            progress.append((a, b))
    links = list(dict.fromkeys(lattice or progress))
    for a, b in links:  # addresses only named in the lattice
        if b not in hop_of and a in hop_of:
            hop_of[b] = hop_of[a] + 1
    probes = [Probe(hop, addr) for addr, hop in sorted(hop_of.items(), key=lambda kv: kv[1])]
    # The text output has one entry per discovered address, not per probe; the
    # real probe count is recovered from the "TTL<state>FLOW" tables.
    return Trace(tool, "mda", dst, probes, links, {"probes_sent": len(sent)})


def _kind(icmp_type: int | None, text: str = "") -> str | None:
    if icmp_type == 11 or "TTL expired" in text:
        return "time-exceeded"
    if icmp_type == 3 or "nreachable" in text:
        return "dest-unreach"
    return None


def _trim_after_destination(probes: list[Probe], dst: str) -> list[Probe]:
    """Drop probes sent beyond the first TTL at which the destination answered.

    Dublin and Yarrp probe every TTL up to the maximum, so the destination
    answers again and again (one reply per extra TTL). Those replies say nothing
    about the path; they are still counted in ``meta["probes_sent"]``.
    """
    first = min((p.ttl for p in probes if p.addr and p.addr == dst), default=None)
    return probes if first is None else [p for p in probes if p.ttl <= first]


def parse_dublin(text: str, dst: str = "", tool: str = "dublin-traceroute",
                 ttls_per_flow: int | None = None) -> Trace:
    """Parse the ``trace.json`` written by Dublin traceroute 0.4.x.

    Layout: ``{"flows": {"<dst port>": [hop, ...]}}``; a hop has ``sent.ip.ttl``,
    ``received.ip.src`` (absent when there was no reply), ``rtt_usec`` and
    ``nat_id``. Each flow (destination port) is one Paris-style path; with
    several flows the per-flow successive hops are reported as links, like MDA.
    Version 0.4.2 swaps the ICMP type and code fields, so the reply kind is
    taken from the description text, never from ``type``.

    Dublin sends every TTL from min to max on every flow, but the JSON stops
    listing a flow at the destination. Pass ``ttls_per_flow`` (max - min + 1)
    to get the true probe count; otherwise only the listed probes are counted.
    """
    data = json.loads(text)
    flows: dict = data.get("flows") or {}
    probes: list[Probe] = []
    when: dict[int, float] = {}  # id(probe) -> reply time (s since epoch)
    nat_ids: set[int] = set()
    sent = 0
    for port, hops in sorted(flows.items(), key=lambda kv: int(kv[0])):
        flow_probes = []
        for h in hops:
            sent += 1
            ttl = h["sent"]["ip"]["ttl"]
            dst = dst or h["sent"]["ip"]["dst"]
            rec = h.get("received")
            if not rec:
                flow_probes.append(Probe(ttl, flow=int(port)))
                continue
            icmp = rec.get("icmp") or {}
            codes = {icmp.get("type"), icmp.get("code")}  # swapped in 0.4.2
            kind = _kind(11 if 11 in codes else 3 if 3 in codes else None, icmp.get("description", ""))
            if h.get("nat_id"):
                nat_ids.add(h["nat_id"])
            p = Probe(ttl, rec["ip"]["src"], round(h.get("rtt_usec", 0) / 1000, 3), int(port), kind)
            if rec.get("timestamp"):
                when[id(p)] = float(rec["timestamp"])
            flow_probes.append(p)
        probes += _trim_after_destination(sorted(flow_probes, key=lambda p: p.ttl), dst)
    multi = len(flows) > 1
    links: list[tuple[str, str]] = []
    if multi:
        by_flow: dict[int, dict[int, str]] = {}
        for p in probes:
            if p.addr:
                by_flow.setdefault(p.flow, {})[p.ttl] = p.addr
        for hops in by_flow.values():
            for ttl, a in hops.items():
                b = hops.get(ttl + 1)
                if b and b != a:
                    links.append((a, b))
        links = list(dict.fromkeys(links))
    if ttls_per_flow:
        sent = ttls_per_flow * len(flows)
    meta = {"probes_sent": sent, "paths": len(flows), "nat_detected": bool(nat_ids),
            "times": [when.get(id(p)) for p in probes]}
    return Trace(tool, "multipath" if multi else "paris", dst, probes, links, meta)


def parse_yarrp(text: str, tool: str = "yarrp") -> list[Trace]:
    """Parse a Yarrp ``.yrp`` file into one Trace per target.

    Records are ``target sec usec type code ttl hop rtt ipid psize rsize rttl
    rtos mpls count``; ``#`` lines are a header (``# Trace_Type: UDP``) and a
    statistics footer (``# Pkts: 8``). Yarrp writes one line per ICMP reply that
    quotes a probe, in arrival order. It does not record echo replies or TCP
    RSTs from the destination, so ICMP and TCP traces never "reach" the target.
    TTLs that got no reply (up to the deepest one answered) become ``*`` probes.

    Yarrp v0.8 decodes its probe permutation with floor(log2(max TTL)) bits, so
    a max TTL that is not a power of two sends some probes to whatever lies past
    the end of its target list (seen as target 0.0.0.0) and never probes the
    top TTLs. Such records are dropped and counted in ``meta["bogus_replies"]``.
    """
    header: dict[str, str] = {}
    by_target: dict[str, dict[int, Probe]] = {}
    when: dict[int, float] = {}
    bogus = 0
    for line in text.splitlines():
        if line.startswith("#"):
            key, _, value = line[1:].partition(":")
            header[key.strip()] = value.strip()
            continue
        f = line.split()
        if len(f) < 8:
            continue
        target, icmp_type, ttl, hop, rtt = f[0], int(f[3]), int(f[5]), f[6], int(f[7])
        if target == "0.0.0.0":
            bogus += 1
            continue
        scale = 1000 if header.get("RTT_Granularity", "us") == "us" else 1
        hops = by_target.setdefault(target, {})
        if ttl not in hops:
            hops[ttl] = Probe(ttl, hop, round(rtt / scale, 3), None, _kind(icmp_type))
            when[id(hops[ttl])] = int(f[1]) + int(f[2]) / 1e6
    proto = header.get("Trace_Type", "?").lower()
    max_ttl = int(header.get("Max_TTL", "0") or 0)
    pkts = int(header.get("Pkts", "0") or 0)
    traces = []
    for target, replies in by_target.items():
        deepest = max(replies)
        probes = [replies.get(t, Probe(t)) for t in range(1, deepest + 1)]
        meta = {"protocol": proto, "max_ttl": max_ttl,
                "probes_sent": round(pkts / max(1, len(by_target)), 1), "bogus_replies": bogus}
        kept = _trim_after_destination(probes, target)
        meta["times"] = [when.get(id(p)) for p in kept]
        traces.append(Trace(tool, proto, target, kept, [], meta))
    return traces
