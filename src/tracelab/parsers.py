"""Parsers for the text output of traceroute(8) and paris-traceroute."""

from __future__ import annotations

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
