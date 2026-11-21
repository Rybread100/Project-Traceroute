"""Our own traceroute implementations (IPv4/UDP, raw sockets, stdlib only).

Three algorithms share one probing engine so that the *only* difference
between them is how they choose flow identifiers:

classic   every probe uses a new destination port, hence a new flow. A
          per-flow load balancer may send each probe down a different path.
paris     every probe carries the same 5-tuple, so all probes follow one
          path. Probes are told apart by the UDP checksum, which we steer by
          choosing the payload (the trick from the Paris traceroute paper).
mda       a simplified Multipath Detection Algorithm: enumerate the interfaces
          of each hop by varying the flow id until a statistical stopping rule
          says no interface was missed, and reuse flow ids across hops to
          recover links. See ``mda`` for what is simplified.

Needs CAP_NET_RAW: run inside the lab (``netlab run ...``) or as root.
"""

from __future__ import annotations

import math
import select
import socket
import struct
import time
from dataclasses import dataclass

from .model import Probe, Trace

ICMP_DEST_UNREACH = 3
ICMP_TIME_EXCEEDED = 11
PAYLOAD_LEN = 12


def ones_sum(data: bytes) -> int:
    """16-bit one's-complement sum (not inverted)."""
    if len(data) % 2:
        data += b"\0"
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return total


def udp_checksum(src: str, dst: str, segment: bytes) -> int:
    pseudo = socket.inet_aton(src) + socket.inet_aton(dst) + struct.pack("!BBH", 0, 17, len(segment))
    return ~ones_sum(pseudo + segment) & 0xFFFF


def udp_segment(src: str, dst: str, sport: int, dport: int, checksum: int) -> bytes:
    """Build a UDP datagram whose checksum field equals ``checksum``.

    The checksum is *valid*: the first two payload bytes are chosen so that the
    real checksum comes out as requested. This gives each probe a unique tag
    inside the first 8 transport bytes (the part routers quote back in ICMP
    errors) without touching the fields load balancers hash on.
    """
    if not 1 <= checksum <= 0xFFFE:
        raise ValueError("checksum tag must be in 1..0xFFFE")
    header = struct.pack("!HHHH", sport, dport, 8 + PAYLOAD_LEN, 0)
    base = ones_sum(
        socket.inet_aton(src) + socket.inet_aton(dst)
        + struct.pack("!BBH", 0, 17, 8 + PAYLOAD_LEN) + header + bytes(PAYLOAD_LEN)
    )
    want = ~checksum & 0xFFFF
    fudge = want + (~base & 0xFFFF)
    fudge = (fudge & 0xFFFF) + (fudge >> 16)
    payload = struct.pack("!H", fudge) + bytes(PAYLOAD_LEN - 2)
    return struct.pack("!HHHH", sport, dport, 8 + PAYLOAD_LEN, checksum) + payload


def parse_icmp_reply(packet: bytes) -> tuple[str, str, str, int, int, int] | None:
    """(replier, kind, quoted_dst, sport, dport, checksum) for a UDP probe reply."""
    if len(packet) < 20:
        return None
    ihl = (packet[0] & 0x0F) * 4
    if len(packet) < ihl + 8 + 20 + 8:
        return None
    icmp_type, icmp_code = packet[ihl], packet[ihl + 1]
    if icmp_type == ICMP_TIME_EXCEEDED:
        kind = "time-exceeded"
    elif icmp_type == ICMP_DEST_UNREACH:
        kind = "dest-unreach" if icmp_code == 3 else f"unreach-{icmp_code}"
    else:
        return None
    inner = packet[ihl + 8:]
    inner_ihl = (inner[0] & 0x0F) * 4
    if inner[9] != socket.IPPROTO_UDP or len(inner) < inner_ihl + 8:
        return None
    sport, dport, _, cksum = struct.unpack("!HHHH", inner[inner_ihl:inner_ihl + 8])
    return (
        socket.inet_ntoa(packet[12:16]), kind,
        socket.inet_ntoa(inner[16:20]), sport, dport, cksum,
    )


@dataclass
class Prober:
    """Sends UDP probes with a chosen (ttl, flow) and collects ICMP replies.

    A flow id maps to the destination port: ``dport = base_dport + flow``.
    """

    dst: str
    sport: int = 33456
    base_dport: int = 33457
    timeout: float = 1.0

    def __post_init__(self) -> None:
        self.dst = socket.gethostbyname(self.dst)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((self.dst, 9))
            self.src = s.getsockname()[0]
        self._tx = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW)
        self._rx = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
        self._rx.setblocking(False)
        self._seq = 0
        self.sent = 0

    def close(self) -> None:
        self._tx.close()
        self._rx.close()

    def __enter__(self) -> "Prober":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def probe(self, specs: list[tuple[int, int]]) -> list[Probe]:
        """Send one probe per (ttl, flow) and wait for the replies."""
        pending: dict[tuple[int, int, int], tuple[int, float]] = {}
        results = [Probe(ttl, flow=flow) for ttl, flow in specs]
        for idx, (ttl, flow) in enumerate(specs):
            self._seq = self._seq % 0xFFFE + 1
            dport = self.base_dport + flow
            if dport > 0xFFFF:
                raise ValueError("flow id too large for the port range")
            seg = udp_segment(self.src, self.dst, self.sport, dport, self._seq)
            ip = struct.pack(
                "!BBHHHBBH4s4s", 0x45, 0, 20 + len(seg), self._seq, 0, ttl,
                socket.IPPROTO_UDP, 0, socket.inet_aton(self.src), socket.inet_aton(self.dst),
            )
            pending[(self.sport, dport, self._seq)] = (idx, time.monotonic())
            self._tx.sendto(ip + seg, (self.dst, 0))
            self.sent += 1
            self._drain(pending, results, 0)
        deadline = time.monotonic() + self.timeout
        while pending and (left := deadline - time.monotonic()) > 0:
            self._drain(pending, results, left)
        return results

    def _drain(self, pending, results, wait: float) -> None:
        while pending and select.select([self._rx], [], [], wait)[0]:
            wait = 0
            try:
                packet = self._rx.recv(2048)
            except BlockingIOError:
                return
            now = time.monotonic()
            reply = parse_icmp_reply(packet)
            if not reply:
                continue
            addr, kind, quoted_dst, sport, dport, cksum = reply
            hit = pending.pop((sport, dport, cksum), None) if quoted_dst == self.dst else None
            if hit:
                idx, sent_at = hit
                results[idx].addr = addr
                results[idx].kind = kind
                results[idx].rtt_ms = round((now - sent_at) * 1000, 3)


def _done(probes: list[Probe]) -> bool:
    return any(p.kind and p.kind != "time-exceeded" for p in probes)


def classic(prober: Prober, max_ttl: int = 30, nprobes: int = 3, max_stars: int = 3) -> Trace:
    """Van Jacobson traceroute: a fresh destination port for every probe."""
    trace = Trace("tracelab", "classic", prober.dst)
    flow = stars = 0
    for ttl in range(1, max_ttl + 1):
        hop = prober.probe([(ttl, flow + i) for i in range(nprobes)])
        flow += nprobes
        trace.probes += hop
        stars = 0 if any(p.addr for p in hop) else stars + 1
        if _done(hop) or stars >= max_stars:
            break
    return trace


def paris(prober: Prober, max_ttl: int = 30, nprobes: int = 3, flow: int = 0,
          max_stars: int = 3) -> Trace:
    """Paris traceroute: one flow id for the whole trace."""
    trace = Trace("tracelab", "paris", prober.dst, meta={"flow": flow})
    stars = 0
    for ttl in range(1, max_ttl + 1):
        hop = prober.probe([(ttl, flow)] * nprobes)
        trace.probes += hop
        stars = 0 if any(p.addr for p in hop) else stars + 1
        if _done(hop) or stars >= max_stars:
            break
    return trace


def stopping_point(k: int, alpha: float = 0.05) -> int:
    """Probes needed to rule out a (k+1)-th interface after seeing k.

    If k+1 next hops were used uniformly, n probes would all miss a given one
    with probability (k/(k+1))^n; a union bound over the k+1 candidates gives
    n_k = ceil( ln(alpha/(k+1)) / ln(k/(k+1)) ).  For alpha = 0.05 this yields
    6, 11, 16, 21, 27, 33, ... as in Veitch et al. (INFOCOM 2009); their
    published table is computed exactly and is one lower at a few larger k.
    """
    if k < 1:
        raise ValueError("k must be >= 1")
    return math.ceil(math.log(alpha / (k + 1)) / math.log(k / (k + 1)))


def mda(prober: Prober, max_ttl: int = 30, alpha: float = 0.05, max_flows: int = 256,
        max_stars: int = 3) -> Trace:
    """Hop-level Multipath Detection Algorithm.

    For each TTL: probe the flows that answered at the previous hop (this gives
    links for free), then keep adding new flow ids until ``stopping_point`` is
    satisfied for the number of interfaces found. New flows are also sent to
    the previous TTL so every interface gets a predecessor.

    Simplification versus the full MDA: the stopping rule is applied to the
    hop as a whole rather than to the successors of each individual interface
    (no node control). It is therefore exact for a single load balancer per
    hop but can under-probe when several balancers sit at the same hop, and it
    does not classify balancers as per-flow / per-packet. This is essentially
    MDA-Lite (Vermeulen et al., IMC 2018) without the meshing test.
    """
    trace = Trace("tracelab", "mda", prober.dst, meta={"alpha": alpha})
    seen: dict[int, dict[int, str]] = {}  # ttl -> flow -> addr
    finished: set[int] = set()  # flows that already reached the destination
    active = list(range(stopping_point(1, alpha)))
    next_flow = len(active)
    links: dict[tuple[str, str], None] = {}
    stars = 0
    for ttl in range(1, max_ttl + 1):
        here = seen.setdefault(ttl, {})
        probed: set[int] = set()
        batch = list(active)
        reached: set[int] = set()
        while batch:
            fresh = [f for f in batch if f not in seen.get(ttl - 1, {})] if ttl > 1 else []
            if fresh:  # give new flows a predecessor at the previous hop
                for p in prober.probe([(ttl - 1, f) for f in fresh]):
                    trace.probes.append(p)
                    if p.kind and p.kind != "time-exceeded":
                        finished.add(p.flow)  # shorter path: already at dst
                    elif p.addr:
                        seen[ttl - 1][p.flow] = p.addr
            batch = [f for f in batch if f not in finished]
            for p in prober.probe([(ttl, f) for f in batch]):
                trace.probes.append(p)
                probed.add(p.flow)
                if p.addr:
                    here[p.flow] = p.addr
                    if p.kind != "time-exceeded":
                        reached.add(p.flow)
            k = len(set(here.values()))
            need = stopping_point(k, alpha) if k else 0
            missing = min(need, max_flows) - len(probed)
            batch = list(range(next_flow, next_flow + max(0, missing)))
            next_flow += len(batch)
        for flow, addr in here.items():
            prev = seen.get(ttl - 1, {}).get(flow)
            if prev and prev != addr:
                links[(prev, addr)] = None
        finished |= reached
        active = [f for f in probed if f not in finished and f in here] or \
                 [f for f in probed if f not in finished]
        stars = 0 if here else stars + 1
        if not active or stars >= max_stars or (here and all(f in finished for f in here)):
            break
    trace.links = list(links)
    trace.meta["flows"] = next_flow
    return trace


ALGORITHMS = {"classic": classic, "paris": paris, "mda": mda}
