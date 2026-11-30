"""Common trace representation shared by every tool, parser and analysis."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Iterable, Iterator


@dataclass
class Probe:
    ttl: int
    addr: str | None = None  # replying interface; None = no reply ("*")
    rtt_ms: float | None = None
    flow: int | None = None  # flow identifier, when the tool controls it
    kind: str | None = None  # "time-exceeded" | "dest-unreach" | None


@dataclass
class Trace:
    tool: str  # program that produced it, e.g. "traceroute", "tracelab"
    algorithm: str  # "classic" | "paris" | "mda"
    dst: str
    probes: list[Probe] = field(default_factory=list)
    # Links the tool itself asserts (MDA). Empty => derive them from probes.
    links: list[tuple[str, str]] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"{self.tool}/{self.algorithm}"

    def ttls(self) -> list[int]:
        return sorted({p.ttl for p in self.probes})

    def hop(self, ttl: int) -> list[Probe]:
        return [p for p in self.probes if p.ttl == ttl]

    def addrs(self, ttl: int) -> list[str]:
        """Distinct replying addresses at a hop, in first-seen order."""
        return list(dict.fromkeys(p.addr for p in self.hop(ttl) if p.addr))

    def hop_sets(self) -> dict[int, list[str]]:
        return {t: self.addrs(t) for t in self.ttls()}

    def to_dict(self) -> dict:
        d = asdict(self)
        d["links"] = [list(l) for l in self.links]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Trace":
        return cls(
            tool=d["tool"],
            algorithm=d["algorithm"],
            dst=d["dst"],
            probes=[Probe(**p) for p in d.get("probes", [])],
            links=[tuple(l) for l in d.get("links", [])],
            meta=d.get("meta", {}),
        )

    def render(self, names: dict[str, str] | None = None) -> str:
        """traceroute-like text; ``names`` maps address -> label."""
        names = names or {}
        out = [f"{self.label} to {self.dst}"]
        for ttl in self.ttls():
            cells, last = [], None
            for p in self.hop(ttl):
                if p.addr is None:
                    cells.append("*")
                    continue
                if p.addr != last:
                    shown = f"{names[p.addr]} ({p.addr})" if p.addr in names else p.addr
                    cells.append(shown)
                    last = p.addr
                if p.rtt_ms is not None:
                    cells.append(f"{p.rtt_ms:.3f} ms")
            out.append(f"{ttl:>2}  " + "  ".join(cells))
        for a, b in self.links:
            out.append(f"    link {names.get(a, a)} -> {names.get(b, b)}")
        return "\n".join(out)


def dump_jsonl(traces: Iterable[Trace], fh) -> None:
    for t in traces:
        fh.write(json.dumps(t.to_dict(), separators=(",", ":")) + "\n")


def load_jsonl(path: str) -> Iterator[Trace]:
    with open(path) as fh:
        for line in fh:
            if line.strip():
                yield Trace.from_dict(json.loads(line))
