"""Export what the website shows without a server: lab networks, saved results, example traces.

    tracelab webdata [--out web/data] [--examples]

Writes topologies.json, experiments.json, evaluation.html (the 12-metric dashboard) and
metrics.json from results/. ``--examples`` also runs every lab tool once on every lab
network (inside netlab, about 3 minutes) and saves the output as examples.json, so the
Lab page can show a real result even when no server is connected.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from .server import LAB_TOOLS, LAB_TOPOLOGIES, ROOT, all_topologies, run_trace

EXPERIMENTS = [
    {"id": "01-loops", "title": "Loops", "topologies": ["unequal-diamond", "line"],
     "question": "Do traceroute “loops” come from the flow identifier changing between probes?",
     "expect": "Classic traceroute shows a loop or false link in most traces on unequal-diamond; Paris shows none. "
               "On line (no load balancer) nobody makes mistakes."},
    {"id": "02-false-links", "title": "False links", "topologies": ["diamond"],
     "question": "With two branches of equal length, what goes wrong instead of a loop?",
     "expect": "Classic traceroute reports links between the two branches that do not exist. Paris reports none, "
               "but sees only one branch per trace."},
    {"id": "03-mda-coverage", "title": "Finding every path (MDA)", "topologies": ["wide-diamond", "unequal-diamond", "diamond"],
     "question": "How much of the network does each algorithm find, and how many probes does it cost?",
     "expect": "MDA finds every router and link with no false links, at 4 to 9 times the probes of a single Paris trace."},
    {"id": "04-per-packet", "title": "Per-packet balancing", "topologies": ["diamond-per-packet"],
     "question": "What happens when a router balances every packet randomly?",
     "expect": "Keeping the flow fixed no longer helps: Paris makes false links in about half the traces and MDA in all."},
    {"id": "05-three-tools", "title": "Paris vs Dublin vs Yarrp", "topologies": LAB_TOPOLOGIES[:6],
     "question": "Are the team's three tools accurate on every kind of network, and what does each cost?",
     "expect": "All three: 0% false links on per-flow balancers. Paris sends 4–5 probes per trace, Dublin and Yarrp 32."},
    {"id": "06-nat", "title": "Behind a NAT", "topologies": ["nat", "nat-control"],
     "question": "Which tools and probe types still work when the source is behind a NAT (like a home router)?",
     "expect": "Paris with TCP probes sees only the NAT box; every other tool and protocol works."},
    {"id": "07-evaluation", "title": "The 12-metric evaluation", "topologies": ["internet-sim"],
     "question": "Over 43 targets, how do Paris, Dublin and Yarrp compare on discovery, cost, coverage and repeatability?",
     "expect": "Same topology found by all three; Paris uses about 3.7× fewer probes; Yarrp is fastest in the lab."},
    {"id": "08-icmp-balancing", "title": "Is load balancing only a UDP problem?", "topologies": ["diamond", "diamond-transport"],
     "question": "Do routers that hash the ICMP checksum split ICMP traceroutes the way per-flow balancers split UDP ones?",
     "expect": "Yes. On diamond-transport classic ICMP made false links in 40% of traces and Paris ICMP (tag stored in the "
               "ICMP checksum) in 100%; Yarrp ICMP (constant checksum) and every UDP Paris-style tool in 0%."},
    {"id": "09-real-network", "title": "The real network", "topologies": ["8 public targets"], "real": True,
     "question": "Outside the lab, do real load balancers split traceroutes, and how do Paris, Dublin and Yarrp compare?",
     "expect": "Classic UDP traceroute was split by load balancers on 7 of 8 paths; classic ICMP, Paris UDP and Paris ICMP "
               "never were (these routers do not hash the ICMP checksum). Paris found about 15 routers against about 22 for "
               "Dublin and Yarrp, because by default it gives up after three silent hops in a row."},
]


def real_network_tables() -> list[dict]:
    """Experiment 09 summarized without any address: target names and counts only."""
    names = []
    for line in (ROOT / "experiments/09-real-network/targets.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            names.append("our gateway" if line == "_gateway" else line)
    tables = []
    raw = ROOT / "data/raw/09-real-network/balance.jsonl"
    if raw.exists():
        per: dict[str, dict] = {}
        for line in raw.read_text().splitlines():
            if not line.strip():
                continue
            t = json.loads(line)
            hops: dict[int, set] = {}
            for pr in t["probes"]:
                if pr["addr"]:
                    hops.setdefault(pr["ttl"], set()).add(pr["addr"])
            per.setdefault(t["dst"], {})[t["tool"]] = (sum(len(a) > 1 for a in hops.values()), len(hops))
        cols = [("traceroute", "classic UDP"), ("traceroute-icmp", "classic ICMP"),
                ("paris-traceroute", "Paris UDP"), ("paris-traceroute-icmp", "Paris ICMP")]
        md = ["| target | " + " | ".join(c for _, c in cols) + " |", "|---|" + "---|" * len(cols)]
        for i, r in enumerate(per.values()):  # same order as targets.txt
            name = names[i] if i < len(names) else f"target {i + 1}"
            md.append(f"| {name} | " + " | ".join(f"{r[k][0]} of {r[k][1]}" if k in r else "–" for k, _ in cols) + " |")
        tables.append({"name": "hops split by a load balancer, of hops that answered", "markdown": "\n".join(md)})
    m = ROOT / "results/09-real-network/eval/metrics.json"
    if m.exists():
        mt = json.loads(m.read_text())
        tools = [t for t in ("paris", "dublin", "yarrp") if t in mt]
        mean = lambda t, k: sum(r[k] for r in mt[t]["runs"]) / len(mt[t]["runs"])  # noqa: E731
        rows = [("unique interfaces", "interfaces", 1), ("unique edges", "edges", 1), ("runtime (s)", "runtime_s", 1),
                ("probes sent", "probes", 0), ("interfaces per 1,000 probes", "ifaces_per_1k_probes", 1),
                ("deepest responding TTL (mean)", "max_ttl_mean", 2)]
        md = ["| metric | " + " | ".join(t.capitalize() for t in tools) + " |", "|---|" + "---|" * len(tools)]
        md += [f"| {label} | " + " | ".join(f"{mean(t, k):,.{d}f}" for t in tools) + " |" for label, k, d in rows]
        tables.append({"name": "Paris, Dublin and Yarrp, 3 runs each", "markdown": "\n".join(md)})
    return tables

# example traces: the tools worth seeing on each network
EXAMPLE_TOOLS = ("traceroute", "paris-traceroute", "paris-traceroute-mda", "dublin", "dublin-multi", "yarrp-udp")
EXTRA_EXAMPLES = {"nat": ("paris-traceroute-tcp", "paris-traceroute-icmp", "yarrp-tcp"),
                  "diamond-transport": ("traceroute-icmp", "paris-traceroute-icmp", "yarrp-icmp"),
                  "nat-control": ("paris-traceroute-tcp",), "anonymous": ("yarrp-icmp",)}


def experiments() -> list[dict]:
    out = []
    for e in EXPERIMENTS:
        folder = ROOT / "results" / e["id"]
        order = {t: i for i, t in enumerate(e["topologies"])}
        tables = [{"name": p.stem, "markdown": p.read_text()}
                  for p in sorted(folder.glob("*.md"), key=lambda p: (order.get(p.stem, 99), p.stem)) if p.name != "report.md"]
        stamp = max((p.stat().st_mtime for p in folder.glob("*")), default=None) if folder.exists() else None
        if e.get("real"):
            tables = real_network_tables()
        out.append({**e, "tables": tables, "saved": time.strftime("%Y-%m-%d", time.localtime(stamp)) if stamp else None})
    return out


def examples(log=print) -> dict:
    res = {}
    for topo in LAB_TOPOLOGIES:
        for tool in EXAMPLE_TOOLS + EXTRA_EXAMPLES.get(topo, ()):
            assert tool in LAB_TOOLS
            try:
                res[f"{topo}/{tool}"] = run_trace(topo, tool, 1)
                log(f"webdata: {topo:20s} {tool:22s} ok")
            except Exception as exc:  # noqa: BLE001
                log(f"webdata: {topo:20s} {tool:22s} FAILED: {exc}")
    return {"generated": time.strftime("%Y-%m-%d"), "traces": res}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tracelab webdata", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "data")
    ap.add_argument("--examples", action="store_true", help="also run example traces in the lab (~3 min)")
    args = ap.parse_args(argv)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "topologies.json").write_text(json.dumps(all_topologies(), indent=1) + "\n")
    (out / "experiments.json").write_text(json.dumps(experiments(), indent=1) + "\n")
    ev = ROOT / "results" / "07-evaluation"
    for name in ("dashboard.html", "metrics.json"):
        if (ev / name).exists():
            shutil.copy(ev / name, out / ("evaluation.html" if name == "dashboard.html" else name))
    guide = ROOT / "docs" / "Project-Guide.pdf"
    if guide.exists():
        shutil.copy(guide, out / "Project-Guide.pdf")
    if args.examples:
        (out / "examples.json").write_text(json.dumps(examples(lambda m: print(m, file=sys.stderr)), indent=1) + "\n")
    print(f"webdata: wrote {', '.join(sorted(p.name for p in out.iterdir()))} to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
