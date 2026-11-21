"""Traceroute anomalies, after Augustin et al., "Avoiding traceroute anomalies
with Paris traceroute" (IMC 2006), plus comparison against lab ground truth.

Definitions used here, on the set S_i of addresses answering at hop i:

loop     an address present at two consecutive hops (x in S_i and S_i+1).
cycle    an address present at hops i and j >= i+2 with a different address
         somewhere in between.
diamond  a hop with >= 2 distinct addresses that has responding hops on both
         sides: several "middles" between a head and a tail.

For multipath tools that report links (MDA) the same address legitimately
appears at several hops when branches differ in length, so loops are only
counted as self-links and cycles are not evaluated; a diamond there is a
discovery rather than an artefact.

On the real Internet these are only *signatures*: a diamond may be a true
multipath, a loop may be a real forwarding loop. In the lab we know the true
topology, so ``check_truth`` can say which inferred links do not exist.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .model import Trace


def loops(trace: Trace) -> list[tuple[int, str]]:
    if trace.links:  # multipath tools: unequal branches are not loops
        return [(0, a) for a, b in trace.links if a == b]
    sets = trace.hop_sets()
    return [
        (ttl, a)
        for ttl in sorted(sets)
        for a in sets[ttl]
        if a in sets.get(ttl + 1, ()) and a != trace.dst
    ]


def cycles(trace: Trace) -> list[tuple[str, int, int]]:
    if trace.links:
        return []
    sets = trace.hop_sets()
    ttls = sorted(sets)
    out = []
    for n, i in enumerate(ttls):
        for a in sets[i]:
            if a == trace.dst:
                continue
            for j in ttls[n + 2:]:
                between = [x for k in ttls if i < k < j for x in sets[k]]
                if a in sets[j] and any(x != a for x in between):
                    out.append((a, i, j))
                    break
    return out


def diamonds(trace: Trace) -> list[tuple[int, list[str]]]:
    sets = trace.hop_sets()
    return [
        (ttl, mids)
        for ttl, mids in sorted(sets.items())
        if len(mids) >= 2 and sets.get(ttl - 1) and sets.get(ttl + 1)
    ]


def inferred_links(trace: Trace) -> set[tuple[str, str]]:
    """Links a reader would infer from the trace.

    * tool-reported links (MDA) are used as is;
    * if probes carry flow ids that repeat across hops, consecutive replies of
      the same flow are linked (sound under per-flow load balancing);
    * otherwise the k-th probe of hop i is linked to the k-th probe of hop
      i+1, which is how a traceroute table is conventionally read.
    """
    if trace.links:
        return set(trace.links)
    links: set[tuple[str, str]] = set()
    ttls = trace.ttls()
    by_flow: dict[int, dict[int, str]] = defaultdict(dict)
    for p in trace.probes:
        if p.flow is not None and p.addr:
            by_flow[p.flow][p.ttl] = p.addr
    if any(len(h) > 1 for h in by_flow.values()):
        for hops in by_flow.values():
            for ttl, a in hops.items():
                b = hops.get(ttl + 1)
                if b:
                    links.add((a, b))
        return links
    for ttl in ttls:
        for p, q in zip(trace.hop(ttl), trace.hop(ttl + 1)):
            if p.addr and q.addr:
                links.add((p.addr, q.addr))
    return links


@dataclass
class TruthReport:
    true_links: set[tuple[str, str]] = field(default_factory=set)
    false_links: set[tuple[str, str]] = field(default_factory=set)
    unknown: set[str] = field(default_factory=set)
    nodes_seen: set[str] = field(default_factory=set)


def check_truth(trace: Trace, truth: dict) -> TruthReport:
    """Classify inferred links against a ``netlab show --json`` ground truth.

    A link (a, b) is true when the routers owning a and b are adjacent in the
    real topology; it is false when they are not, or are the same router.
    """
    owner = truth["addr"]
    adjacent = {frozenset(e) for e in truth["edges"]}
    rep = TruthReport()
    for p in trace.probes:
        if p.addr:
            (rep.nodes_seen if p.addr in owner else rep.unknown).add(owner.get(p.addr, p.addr))
    for a, b in inferred_links(trace):
        if a not in owner or b not in owner:
            continue
        na, nb = owner[a], owner[b]
        if a == trace.dst and b == trace.dst:
            continue  # destination answering at several TTLs is not a link
        (rep.true_links if frozenset((na, nb)) in adjacent else rep.false_links).add((na, nb))
    return rep


def summarize(traces: list[Trace], truth: dict | None = None) -> list[dict]:
    """One row per tool/algorithm: how often each anomaly shows up."""
    groups: dict[str, list[Trace]] = defaultdict(list)
    for t in traces:
        groups[t.label].append(t)
    rows = []
    for label, ts in groups.items():
        n = len(ts)
        row = {
            "tool": label,
            "traces": n,
            "probes/trace": round(sum(t.meta.get("probes_sent", len(t.probes)) for t in ts) / n, 1),
            "loops %": round(100 * sum(bool(loops(t)) for t in ts) / n, 1),
            "cycles %": round(100 * sum(bool(cycles(t)) for t in ts) / n, 1),
            "diamonds %": round(100 * sum(bool(diamonds(t)) for t in ts) / n, 1),
        }
        if truth:
            reps = [check_truth(t, truth) for t in ts]
            routers = {k for k, v in truth["nodes"].items() if v["kind"] == "router"}
            row["false-link %"] = round(100 * sum(bool(r.false_links) for r in reps) / n, 1)
            row["false links (union)"] = len(set().union(*(r.false_links for r in reps)))
            row["routers/trace"] = round(sum(len(r.nodes_seen & routers) for r in reps) / n, 2)
            row["routers (union)"] = (
                f"{len(set().union(*(r.nodes_seen for r in reps)) & routers)}/{len(routers)}"
            )
            # links between two routers (host links depend on whether the
            # tool records the destination's reply, which Yarrp ICMP/TCP never do)
            real = {frozenset(e) for e in truth["edges"] if set(e) <= routers}
            found = set().union(*({frozenset(l) for l in r.true_links} for r in reps)) & real
            row["router links (union)"] = f"{len(found)}/{len(real)}"
        row["s/trace"] = round(sum(t.meta.get("seconds", 0) for t in ts) / n, 2)
        rows.append(row)
    return rows


def to_markdown(rows: list[dict]) -> str:
    if not rows:
        return "(no traces)"
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(lines)
