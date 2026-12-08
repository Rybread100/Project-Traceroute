"""Evaluate Paris, Dublin and Yarrp over a target list (experiment 07).

    tracelab evaluate run TARGETS --out DIR [--runs 3] [--tools paris,dublin,yarrp]
    tracelab evaluate report DIR --out RESULTS [--topo TOPOLOGY]

``run`` measures (inside the lab, or as root on a real host); ``report`` computes the
team's evaluation framework from the saved runs, writes report.md, metrics.json and
SVG charts. Each tool is run the way the team runs it:

* Paris:  ``paris-traceroute -n -q 1 -m 32 -w 1 TARGET`` per target, ONE at a time:
          parallel paris-traceroute processes on one host take each other's replies
          (even with different source ports), which corrupts both traces;
* Dublin: ``dublin-traceroute TARGET --npaths=1 --max-ttl=32 --sport=20000+i`` per
          target, 2 workers (as in the team's run_dublin.py);
* Yarrp:  one ``yarrp -t UDP -m 32`` over the whole target file.

All three use UDP (the team's group B). Definitions (team rules: destination
replies are not interfaces; a path ends at the first unreachable reply, or where
the same router answers again because the path stopped advancing). An
unreachable reply from a router counts as an interface and for coverage, but not
for depth or edges: a router that cannot route the target answers at many TTLs,
rate-limited, so the TTL it happens to answer at says nothing about its position.

interface   distinct replying router address (not the target itself)
edge        two routers answering at consecutive TTLs of one target's path
coverage    targets with at least one reply (router or destination)
max TTL     deepest TTL that answered on a target's path, destination included
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import dashboard, parsers, svgplot
from .model import Trace, dump_jsonl, load_jsonl

TOOLS = ("paris", "dublin", "yarrp")
NAMES = {"paris": "Paris", "dublin": "Dublin", "yarrp": "Yarrp"}


# --------------------------------------------------------------------------
# Running the tools over a target list
# --------------------------------------------------------------------------


def load_targets(path: str | Path) -> list[str]:
    out = []
    for line in Path(path).read_text().splitlines():
        addr = line.split("#", 1)[0].strip()
        if addr:
            out.append(socket.gethostbyname(addr))
    return out


def _need(prog: str) -> str:
    path = shutil.which(prog)
    if not path:
        raise SystemExit(f"tracelab evaluate: {prog} not found on PATH (run 'make build')")
    return path


def run_paris(targets: list[str], max_ttl: int, wait: float, **_) -> list[Trace]:
    """Sequential on purpose: see the module docstring (parallel runs mix up replies)."""
    prog = _need("paris-traceroute")

    def one(target: str) -> Trace:
        res = subprocess.run([prog, "-n", "-q", "1", "-m", str(max_ttl), "-w", str(wait), target],
                             capture_output=True, text=True, timeout=600)
        done = time.time()  # Paris prints no per-reply times: use when the trace finished
        t = parsers.parse_traceroute(res.stdout, "paris-traceroute", "paris")
        t.dst = target
        t.meta.update(probes_sent=len(t.probes), times=[done if p.addr else None for p in t.probes])
        return t

    return [one(t) for t in targets]


def run_dublin(targets: list[str], max_ttl: int, workers: int, gap: float, **_) -> list[Trace]:
    prog = _need("dublin-traceroute")

    def one(item: tuple[int, str]) -> Trace:
        i, target = item
        with tempfile.TemporaryDirectory(prefix="dublin-") as tmp:
            subprocess.run([prog, target, "--npaths=1", "--min-ttl=1", f"--max-ttl={max_ttl}",
                            f"--delay={max(1, round(gap))}", f"--sport={20000 + i}"],
                           cwd=tmp, capture_output=True, text=True, timeout=600)
            out = Path(tmp) / "trace.json"
            if out.exists():
                return parsers.parse_dublin(out.read_text(), target, ttls_per_flow=max_ttl)
        return Trace("dublin-traceroute", "paris", target, meta={"probes_sent": max_ttl, "times": []})

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, enumerate(targets)))


def run_yarrp(targets: list[str], max_ttl: int, gap: float, **_) -> list[Trace]:
    prog = "yarrp-lab" if os.environ.get("NETLAB_TOPO") and shutil.which("yarrp-lab") else "yarrp"
    _need(prog)
    max_ttl = 1 << max(0, max_ttl - 1).bit_length()  # yarrp needs a power of two
    pps = max(1, round(1000 / gap)) if gap > 0 else 1000
    with tempfile.TemporaryDirectory(prefix="yarrp-") as tmp:
        tfile, out = Path(tmp) / "targets.txt", Path(tmp) / "out.yrp"
        tfile.write_text("\n".join(targets) + "\n")
        env = os.environ | {"HOME": tmp}  # private instance lock (see cli.run_yarrp)
        subprocess.run([prog, "-i", str(tfile), "-t", "UDP", "-m", str(max_ttl), "-r", str(pps),
                        "-o", str(out)], capture_output=True, text=True, timeout=3600, env=env)
        text = out.read_text() if out.exists() else ""
    pkts = next((int(l.split(":")[1]) for l in text.splitlines() if l.startswith("# Pkts:")), 0)
    by_dst = {t.dst: t for t in parsers.parse_yarrp(text)}
    traces = [by_dst.get(d) or Trace("yarrp", "udp", d, meta={"times": []}) for d in targets]
    for t in traces:  # spread the real packet count over the targets
        t.meta["probes_sent"] = pkts / len(targets) if pkts else max_ttl
    return traces


RUNNERS = {"paris": run_paris, "dublin": run_dublin, "yarrp": run_yarrp}


def cmd_run(args) -> int:
    targets = load_targets(args.targets)
    tools = [t.strip() for t in args.tools.split(",") if t.strip()]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for k in range(1, args.runs + 1):
        # rotate the tool order each run so no tool always goes first
        order = tools[(k - 1) % len(tools):] + tools[:(k - 1) % len(tools)]
        for tool in order:
            started = time.time()
            traces = RUNNERS[tool](targets, max_ttl=args.max_ttl, workers=args.workers,
                                   wait=args.wait, gap=args.gap)
            finished = time.time()
            for t in traces:
                t.meta.update(run=k, tool_key=tool)
            with open(out / f"{tool}-run{k}.jsonl", "w") as fh:
                dump_jsonl(traces, fh)
            summary = {"tool": tool, "run": k, "started": started, "finished": finished,
                       "targets": len(targets), "probes_sent": sum(t.meta.get("probes_sent", 0) for t in traces),
                       "max_ttl": args.max_ttl, "workers": args.workers, "gap_ms": args.gap,
                       "topology": os.environ.get("NETLAB_TOPO")}
            (out / f"{tool}-run{k}.json").write_text(json.dumps(summary, indent=1) + "\n")
            print(f"evaluate: run {k}/{args.runs} {tool:7s} {finished - started:6.1f} s, "
                  f"{summary['probes_sent']:.0f} probes", file=sys.stderr)
    return 0


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------


def clean_path(trace: Trace) -> tuple[list[str | None], bool, list[float | None], list[tuple]]:
    """(hops by TTL from 1, reached destination?, reply time per hop, unreachables).

    Router hops only; the path ends at the destination's reply, at the first
    unreachable reply (returned separately as (addr, time), not as a hop), or
    where an address answers again at a later TTL.
    """
    times = trace.meta.get("times") or [None] * len(trace.probes)
    first: dict[int, tuple] = {}
    for p, t in zip(trace.probes, times):
        if p.ttl not in first or (first[p.ttl][0].addr is None and p.addr):
            first[p.ttl] = (p, t)
    hops: list[str | None] = []
    when: list[float | None] = []
    unreach: list[tuple] = []
    seen: set[str] = set()
    reached = False
    for ttl in range(1, max(first, default=0) + 1):
        p, t = first.get(ttl, (None, None))
        addr = p.addr if p else None
        if addr and addr == trace.dst:
            reached = True
            hops.append("DST")
            when.append(t)
            break
        if p and p.kind == "dest-unreach":
            unreach.append((addr, t))
            break
        if addr and addr in seen:
            break
        hops.append(addr)
        when.append(t if addr else None)
        if addr:
            seen.add(addr)
    while hops and hops[-1] is None:
        hops.pop()
        when.pop()
    return hops, reached, when, unreach


def router_hops(hops: list[str | None]) -> list[str | None]:
    return [None if h == "DST" else h for h in hops]


def edges_of(hops: list[str | None]) -> set[tuple[str, str]]:
    r = router_hops(hops)
    return {(a, b) for a, b in zip(r, r[1:]) if a and b and a != b}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def edit_distance(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def run_metrics(traces: list[Trace], summary: dict, truth: dict | None = None) -> dict:
    runtime = summary["finished"] - summary["started"]
    probes = summary["probes_sent"]
    ifaces: set[str] = set()
    edges: set[tuple[str, str]] = set()
    events: list[tuple[float, str, object]] = []
    max_ttls, covered, reached = [], 0, 0
    paths = {}
    for t in traces:
        hops, got_dst, when, unreach = clean_path(t)
        paths[t.dst] = ["*" if h is None else h for h in hops]
        for h, w in list(zip(hops, when)) + unreach:
            if h and h != "DST":
                ifaces.add(h)
                events.append((w if w is not None else summary["finished"], "i", h))
        r = router_hops(hops)
        for k in range(len(r) - 1):
            if r[k] and r[k + 1] and r[k] != r[k + 1]:
                w = max(x for x in (when[k], when[k + 1], summary["started"]) if x is not None)
                events.append((w, "e", (r[k], r[k + 1])))
        edges |= edges_of(hops)
        answered = [i + 1 for i, h in enumerate(hops) if h]
        covered += bool(answered or unreach)
        max_ttls.append(max(answered, default=0))
        reached += got_dst
    curve_i, curve_e, seen_i, seen_e = [], [], set(), set()
    for w, kind, item in sorted(events, key=lambda e: e[0]):
        x = max(0.0, w - summary["started"])
        if kind == "i" and item not in seen_i:
            seen_i.add(item)
            curve_i.append((round(x, 3), len(seen_i)))
        elif kind == "e" and item not in seen_e:
            seen_e.add(item)
            curve_e.append((round(x, 3), len(seen_e)))
    n = len(traces)
    m = {
        "interfaces": len(ifaces), "edges": len(edges),
        "iface_rate": len(ifaces) / runtime, "edge_rate": len(edges) / runtime,
        "runtime_s": runtime, "probes": probes, "probe_rate": probes / runtime,
        "ifaces_per_1k_probes": 1000 * len(ifaces) / probes if probes else 0.0,
        "coverage_pct": 100 * covered / n, "reached_pct": 100 * reached / n,
        "max_ttl_mean": statistics.mean(max_ttls), "max_ttl_median": statistics.median(max_ttls),
        "max_ttl_max": max(max_ttls),
        "_ifaces": ifaces, "_edges": edges, "_paths": paths, "_max_ttls": dict(zip((t.dst for t in traces), max_ttls)),
        "_curve_i": curve_i, "_curve_e": curve_e,
    }
    if truth:
        owner = truth["addr"]
        adjacent = {frozenset(e) for e in truth["edges"]}
        routers = {k for k, v in truth["nodes"].items() if v["kind"] == "router"}
        false = {e for e in edges if not (e[0] in owner and e[1] in owner
                                          and frozenset((owner[e[0]], owner[e[1]])) in adjacent)}
        m["false_edges"] = len(false)
        m["edge_precision_pct"] = 100 * (len(edges) - len(false)) / len(edges) if edges else 100.0
        m["routers_found"] = len({owner[a] for a in ifaces if a in owner} & routers)
        m["routers_total"] = len(routers)
    return m


def evaluate(run_dir: Path, truth: dict | None) -> dict:
    """{tool: {"runs": [per-run metrics], plus repeatability}} for every tool found."""
    result = {}
    for tool in TOOLS:
        runs = []
        for k in range(1, 100):
            jf, sf = run_dir / f"{tool}-run{k}.jsonl", run_dir / f"{tool}-run{k}.json"
            if not jf.exists():
                break
            runs.append(run_metrics(list(load_jsonl(str(jf))), json.loads(sf.read_text()), truth))
        # Paris is sequential: workers applies to Dublin only (recorded for the report)
        if not runs:
            continue
        pairs = list(zip(runs, runs[1:]))
        rep = {"jaccard_ifaces": [jaccard(a["_ifaces"], b["_ifaces"]) for a, b in pairs],
               "jaccard_edges": [jaccard(a["_edges"], b["_edges"]) for a, b in pairs]}
        per = [(d, k + 1, edit_distance(a["_paths"][d], b["_paths"].get(d, [])))
               for k, (a, b) in enumerate(pairs) for d in a["_paths"]]
        dists = [x[2] for x in per]
        rep["path_edit_mean"] = statistics.mean(dists) if dists else 0.0
        rep["path_identical_pct"] = 100 * sum(d == 0 for d in dists) / len(dists) if dists else 100.0
        result[tool] = {"runs": runs, "repeat": rep,
                        "_changed": [{"target": d, "runs": [k, k + 1], "distance": n,
                                      "before": pairs[k - 1][0]["_paths"][d],
                                      "after": pairs[k - 1][1]["_paths"].get(d, [])}
                                     for d, k, n in per if n],
                        "union_ifaces": len(set().union(*(r["_ifaces"] for r in runs))),
                        "union_edges": len(set().union(*(r["_edges"] for r in runs)))}
    return result


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

ROWS = [  # (category, number, label, key, unit, format, better)
    ("1 Topology discovery", 1, "Unique interfaces discovered", "interfaces", "", "{:.1f}", "higher"),
    ("1 Topology discovery", 2, "Unique edges discovered", "edges", "", "{:.1f}", "higher"),
    ("1 Topology discovery", 3, "Interface discovery rate", "iface_rate", "per s", "{:.2f}", "higher"),
    ("1 Topology discovery", 4, "Edge discovery rate", "edge_rate", "per s", "{:.2f}", "higher"),
    ("2 Efficiency and performance", 5, "Wall-clock runtime", "runtime_s", "s", "{:.1f}", "lower"),
    ("2 Efficiency and performance", 6, "Total probes transmitted", "probes", "", "{:,.0f}", "lower"),
    ("2 Efficiency and performance", 7, "Actual probe rate", "probe_rate", "probes/s", "{:.1f}", None),
    ("2 Efficiency and performance", 8, "Interface discovery efficiency", "ifaces_per_1k_probes",
     "interfaces / 1,000 probes", "{:.1f}", "higher"),
    ("3 Coverage and path depth", 9, "Target coverage", "coverage_pct", "%", "{:.1f}", "higher"),
    ("3 Coverage and path depth", "9b", "Destination reached (extra)", "reached_pct", "%", "{:.1f}", "higher"),
    ("3 Coverage and path depth", 10, "Maximum responding TTL: mean", "max_ttl_mean", "TTL", "{:.2f}", None),
    ("3 Coverage and path depth", "", "Maximum responding TTL: median / max", "max_ttl_median", "TTL", "{:.0f}", None),
]


def shown_path(path: Path) -> str:
    """A path as reports print it: relative to the project when inside it, so no home folder leaks."""
    root = Path(__file__).resolve().parents[2]
    try:
        return str(Path(path).resolve().relative_to(root))
    except ValueError:
        return Path(path).name


def _mean_sd(vals: list[float], fmt: str) -> str:
    if len(vals) > 1 and statistics.pstdev(vals) > 0:
        return f"{fmt.format(statistics.mean(vals))} ± {fmt.format(statistics.stdev(vals))}"
    return fmt.format(statistics.mean(vals))


def cmd_report(args) -> int:
    run_dir, out = Path(args.run_dir), Path(args.out)
    truth = None
    if args.topo:
        from .netlab import load_plan
        truth = load_plan(args.topo).truth()
    res = evaluate(run_dir, truth)
    if not res:
        raise SystemExit(f"tracelab evaluate: no runs found in {run_dir}")
    out.mkdir(parents=True, exist_ok=True)
    tools = [t for t in TOOLS if t in res]
    names = [NAMES[t] for t in tools]
    nruns = {t: len(res[t]["runs"]) for t in tools}
    first = json.loads((run_dir / f"{tools[0]}-run1.json").read_text())
    mean = lambda t, key: statistics.mean(r[key] for r in res[t]["runs"])  # noqa: E731

    md = [f"# Evaluation: {', '.join(names)}", "",
          f"Generated by `tracelab evaluate report` from `{shown_path(run_dir)}`. "
          f"{first['targets']} targets, {nruns[tools[0]]} runs per tool, max TTL {first['max_ttl']}, "
          f"UDP probes" + (f", lab topology `{first['topology']}`" if first.get("topology") else "") + ".",
          "Values are the mean over runs (± sample standard deviation when runs differ).", ""]
    header = "| # | Metric | " + " | ".join(names) + " |"
    sep = "|---|---|" + "---|" * len(names)
    cat = None
    for category, num, label, key, unit, fmt, better in ROWS:
        if category != cat:
            md += ["", f"## Category {category}", "", header, sep]
            cat = category
        if key == "max_ttl_median":
            cells = [f"{statistics.mean(r['max_ttl_median'] for r in res[t]['runs']):.0f} / "
                     f"{max(r['max_ttl_max'] for r in res[t]['runs'])}" for t in tools]
        else:
            cells = [_mean_sd([r[key] for r in res[t]["runs"]], fmt) for t in tools]
        unit_s = f" ({unit})" if unit else ""
        md.append(f"| {num} | {label}{unit_s} | " + " | ".join(cells) + " |")
    md += ["", "## Category 4 Repeatability and stability", "", header, sep]
    for num, label, key, fmt in [(11, "Interface repeatability (Jaccard, successive runs)", "jaccard_ifaces", "{:.3f}"),
                                 (11, "Edge repeatability (Jaccard, successive runs)", "jaccard_edges", "{:.3f}")]:
        md.append(f"| {num} | {label} | " + " | ".join(_mean_sd(res[t]["repeat"][key], fmt) if res[t]["repeat"][key]
                                                        else "n/a" for t in tools) + " |")
    md.append("| 12 | Path stability: mean edit distance per target | " +
              " | ".join(f"{res[t]['repeat']['path_edit_mean']:.2f}" for t in tools) + " |")
    md.append("| 12 | Path stability: targets with identical path (%) | " +
              " | ".join(f"{res[t]['repeat']['path_identical_pct']:.1f}" for t in tools) + " |")
    md.append("| | Interfaces / edges, union of all runs | " +
              " | ".join(f"{res[t]['union_ifaces']} / {res[t]['union_edges']}" for t in tools) + " |")
    if truth:
        md += ["", "## Extra: accuracy against ground truth (lab only)", "", header, sep]
        md.append("| | False edges (links that do not exist) | " +
                  " | ".join(_mean_sd([r["false_edges"] for r in res[t]["runs"]], "{:.1f}") for t in tools) + " |")
        md.append("| | Edge precision (%) | " +
                  " | ".join(_mean_sd([r["edge_precision_pct"] for r in res[t]["runs"]], "{:.1f}") for t in tools) + " |")
        md.append("| | Routers found (of all routers) | " +
                  " | ".join(f"{mean(t, 'routers_found'):.1f} / {res[t]['runs'][0]['routers_total']}" for t in tools) + " |")
    md += ["", "## How to read this", "",
           "- Interfaces and edges are router-only (destination replies are not counted). A path "
           "ends at the destination, at an unreachable reply, or where a router repeats.",
           "- Paris prints no per-reply timestamps: its discoveries are timed when each target's "
           "trace finished, so its discovery curve is slightly late.",
           "- Paris is run one target at a time: parallel paris-traceroute processes take each "
           "other's replies (see docs/findings.md). Dublin uses 2 workers with a unique source port "
           "per target; Yarrp probes every target in one run.",
           "- Paris stops at the destination; Dublin and Yarrp always send every TTL up to the "
           "maximum, which is why they send more probes."]
    if first.get("topology"):
        md += ["- Lab run: Yarrp is `yarrp-lab`, which waits 2 s after its last probe. Stock Yarrp "
               "waits 60 s, which would dominate its runtime and rates on a target list this small."]
    md += ["", "## Graphs", "",
           "Interactive version, one button per metric: open `dashboard.html` in a browser "
           "(VS Code status bar: **Dashboard**).", "",
           "![All metrics](metrics.svg)", "", "![Interfaces discovered over time](discovery-interfaces.svg)", "",
           "![Edges discovered over time](discovery-edges.svg)", "", "![Maximum responding TTL](max-ttl.svg)", ""]
    if truth:
        md += ["![Accuracy](accuracy.svg)", ""]
    (out / "report.md").write_text("\n".join(md) + "\n")

    # ---- charts
    def panel(title, key, unit, better=None, note=None, src="runs"):
        if src == "runs":
            vals = [mean(t, key) for t in tools]
        else:
            vals = [statistics.mean(res[t]["repeat"][key]) if res[t]["repeat"][key] else 0.0 for t in tools]
        return {"title": title, "unit": unit, "values": vals, "better": better, "note": note}

    rep_vals = lambda key: [res[t]["repeat"][key] for t in tools]  # noqa: E731
    panels = [
        panel("1  Unique interfaces", "interfaces", "interfaces", "higher"),
        panel("2  Unique edges", "edges", "edges", "higher"),
        panel("3  Interface discovery rate", "iface_rate", "interfaces per second", "higher"),
        panel("4  Edge discovery rate", "edge_rate", "edges per second", "higher"),
        panel("5  Wall-clock runtime", "runtime_s", "seconds", "lower"),
        panel("6  Probes transmitted", "probes", "probes", "lower"),
        panel("7  Actual probe rate", "probe_rate", "probes per second"),
        panel("8  Discovery efficiency", "ifaces_per_1k_probes", "interfaces per 1,000 probes", "higher"),
        panel("9  Target coverage", "coverage_pct", "% of targets", "higher"),
        panel("10  Max responding TTL (mean)", "max_ttl_mean", "TTL"),
        panel("11  Edge repeatability", "jaccard_edges", "Jaccard, successive runs", "higher", src="repeat",
              note="Interface Jaccard: " + ", ".join(
                  f"{NAMES[t]} {statistics.mean(res[t]['repeat']['jaccard_ifaces'] or [1]):.2f}" for t in tools)),
        {"title": "12  Identical paths across runs", "unit": "% of targets", "better": "higher",
         "values": rep_vals("path_identical_pct")},
    ]
    sub = (f"{first['targets']} targets, mean of {nruns[tools[0]]} runs per tool, max TTL {first['max_ttl']}, UDP"
           + (f", lab network {first['topology']}" if first.get("topology") else ""))
    (out / "metrics.svg").write_text(svgplot.bar_panels("Paris vs Dublin vs Yarrp: evaluation metrics", sub, names, panels))
    for kind, label in (("i", "interfaces"), ("e", "edges")):
        series = {NAMES[t]: res[t]["runs"][0][f"_curve_{kind}"] for t in tools}
        ends = {NAMES[t]: res[t]["runs"][0]["runtime_s"] for t in tools}
        (out / f"discovery-{'interfaces' if kind == 'i' else 'edges'}.svg").write_text(svgplot.step_lines(
            f"Unique {label} discovered over time (run 1)",
            f"Cumulative count from the start of each tool's run (steeper = faster discovery); each line "
            f"runs until that tool finished. Paris prints no per-reply times, so its replies count "
            f"when each target's trace ends.",
            series, "seconds since the tool started", f"unique {label}", ends=ends))
    rows = {NAMES[t]: [(v, d) for d, v in res[t]["runs"][0]["_max_ttls"].items()] for t in tools}
    (out / "max-ttl.svg").write_text(svgplot.dot_rows(
        "Maximum responding TTL per target (run 1)",
        "One dot per target: the deepest TTL that answered on its path (destination included; 0 = nothing).",
        rows, "maximum responding TTL"))
    if truth:
        acc = [panel("False edges", "false_edges", "links that do not exist", "lower"),
               panel("Edge precision", "edge_precision_pct", "% of edges that are real", "higher"),
               panel("Routers found", "routers_found", f"of {res[tools[0]]['runs'][0]['routers_total']} routers", "higher",
                     note="The one never found (z1) is built to stay silent.")]
        (out / "accuracy.svg").write_text(svgplot.bar_panels(
            "Accuracy against the lab's ground truth", sub, names, acc))
    clean = {t: {"runs": [{k: v for k, v in r.items() if not k.startswith("_")} for r in res[t]["runs"]],
                 "repeat": res[t]["repeat"], "union_ifaces": res[t]["union_ifaces"],
                 "union_edges": res[t]["union_edges"]} for t in tools}
    (out / "metrics.json").write_text(json.dumps(clean, indent=1) + "\n")
    (out / "dashboard.html").write_text(dashboard.page(dashboard_data(res, tools, first, run_dir, truth)))
    print((out / "report.md").read_text())
    print(f"Interactive dashboard: {out / 'dashboard.html'}")
    return 0


def dashboard_data(res: dict, tools: list[str], first: dict, run_dir: Path, truth: dict | None) -> dict:
    """Everything the interactive dashboard draws, as plain JSON."""
    out = {"meta": {"targets": first["targets"], "max_ttl": first["max_ttl"], "topology": first.get("topology"),
                    "run_dir": shown_path(run_dir), "truth": bool(truth), "tools": tools,
                    "generated": time.strftime("%Y-%m-%d %H:%M"), "gap_ms": first.get("gap_ms"),
                    "workers": first.get("workers")},
           "tools": {}}
    for t in tools:
        r = res[t]
        run1 = r["runs"][0]
        out["tools"][t] = {
            "name": NAMES[t],
            "runs": [{k: v for k, v in m.items() if not k.startswith("_")} for m in r["runs"]],
            "repeat": r["repeat"], "union_ifaces": r["union_ifaces"], "union_edges": r["union_edges"],
            "curve_i": run1["_curve_i"], "curve_e": run1["_curve_e"], "end": run1["runtime_s"],
            "max_ttls": sorted(run1["_max_ttls"].items()), "changed": r["_changed"],
        }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tracelab evaluate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="run the tools over a target list, several times")
    p.add_argument("targets", help="file with one address per line ('#' comments allowed)")
    p.add_argument("--out", required=True, help="directory for raw runs")
    p.add_argument("--tools", default=",".join(TOOLS))
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("-m", "--max-ttl", type=int, default=32)
    p.add_argument("--workers", type=int, default=2,
                   help="parallel targets for Dublin (default 2, as run_dublin.py); Paris always runs one at a time")
    p.add_argument("--wait", type=float, default=1.0, help="Paris reply timeout in s (default 1)")
    p.add_argument("--gap", type=float, default=2.0,
                   help="ms between probes: Dublin --delay, Yarrp rate 1000/gap pps (default 2 = 500 pps)")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("report", help="compute the metrics, write report.md, metrics.json and SVG charts")
    p.add_argument("run_dir")
    p.add_argument("--out", required=True)
    p.add_argument("--topo", help="lab topology, for accuracy against ground truth")
    p.set_defaults(fn=cmd_report)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
