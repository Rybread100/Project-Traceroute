"""tracelab command line: probe, parse, run campaigns, analyse."""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import anomalies, parsers
from .model import Trace, dump_jsonl, load_jsonl

# name -> (algorithm, argv builder). {flow} lets a campaign vary the flow id
# between runs for tools that keep it constant within a run.
EXTERNAL = {
    "traceroute": ("classic", lambda a: ["traceroute", "-n", "-q", str(a.queries), "-w", str(a.wait), a.dst]),
    "traceroute-icmp": ("classic", lambda a: ["traceroute", "-n", "-I", "-q", str(a.queries), "-w", str(a.wait), a.dst]),
    "paris-traceroute": ("paris", lambda a: ["paris-traceroute", "-n", "-q", str(a.queries), "-w", str(a.wait),
                                             "-s", str(33456 + a.flow), a.dst]),
    "paris-traceroute-mda": ("mda", lambda a: ["paris-traceroute", "-n", "-a", "mda", "-w", str(a.wait),
                                               "-s", str(33456 + a.flow), a.dst]),
    # Paris with other probe protocols (its TCP probes carry no TCP flags).
    "paris-traceroute-tcp": ("paris", lambda a: ["paris-traceroute", "-n", "-T", "-p", "80", "-q", str(a.queries),
                                                 "-m", str(a.max_ttl), "-w", str(a.wait),
                                                 "-s", str(33456 + a.flow), a.dst]),
    "paris-traceroute-icmp": ("paris", lambda a: ["paris-traceroute", "-n", "-I", "-q", str(a.queries),
                                                  "-m", str(a.max_ttl), "-w", str(a.wait), a.dst]),
}
# Tools whose trace label differs from the program name (so tables keep them apart).
LABEL = {"paris-traceroute-tcp": "paris-traceroute-tcp", "paris-traceroute-icmp": "paris-traceroute-icmp",
         "traceroute-icmp": "traceroute-icmp"}
# Dublin traceroute: "dublin" probes one flow (a Paris path), as the team runs it;
# "dublin-multi" probes --paths flows (Dublin's own default is 20).
DUBLIN = ("dublin", "dublin-multi")
YARRP = {"yarrp-udp": "UDP", "yarrp-icmp": "ICMP", "yarrp-tcp": "TCP_ACK"}
INTERNAL = ("tracelab-classic", "tracelab-paris", "tracelab-mda")
ALL_TOOLS = (*EXTERNAL, *DUBLIN, *YARRP, *INTERNAL)


def _need(prog: str) -> str:
    path = shutil.which(prog)
    if not path:
        raise SystemExit(f"tracelab: {prog} not found on PATH (run 'make build')")
    return path


def run_dublin(name: str, args) -> Trace:
    """Dublin writes trace.json into its working directory: run it in a temp dir."""
    paths = 1 if name == "dublin" else args.paths
    argv = [_need("dublin-traceroute"), args.dst, f"--npaths={paths}", "--min-ttl=1",
            f"--max-ttl={args.max_ttl}", f"--delay={max(1, round(args.gap))}",
            f"--sport={args.sport or 12345}", f"--dport={33434 + args.flow * paths}"]
    with tempfile.TemporaryDirectory(prefix="dublin-") as tmp:
        res = subprocess.run(argv, cwd=tmp, capture_output=True, text=True, timeout=args.deadline)
        out = Path(tmp) / "trace.json"
        if out.exists():
            trace = parsers.parse_dublin(out.read_text(), socket.gethostbyname(args.dst),
                                         ttls_per_flow=args.max_ttl)
        else:
            trace = Trace("dublin-traceroute", "paris" if paths == 1 else "multipath", args.dst)
            trace.meta["error"] = (res.stderr or res.stdout).strip()[-300:]
    trace.meta["argv"] = ["dublin-traceroute", *argv[1:]]
    return trace


def run_yarrp(name: str, args) -> Trace:
    """Yarrp reads targets from a file and writes a .yrp file.

    Inside the lab the ``yarrp-lab`` build is used (2 s instead of 60 s final
    wait, startup race fixed; see scripts/build-tools.sh); elsewhere plain yarrp.
    """
    prog = "yarrp-lab" if os.environ.get("NETLAB_TOPO") and shutil.which("yarrp-lab") else "yarrp"
    _need(prog)
    pps = max(1, round(1000 / args.gap)) if args.gap > 0 else 1000
    # Yarrp needs a power-of-two max TTL (see parsers.parse_yarrp); round up.
    max_ttl = 1 << max(0, args.max_ttl - 1).bit_length()
    with tempfile.TemporaryDirectory(prefix="yarrp-") as tmp:
        targets, out = Path(tmp) / "targets.txt", Path(tmp) / "out.yrp"
        addr = socket.gethostbyname(args.dst)  # yarrp takes addresses only
        targets.write_text(addr + "\n")
        argv = [prog, "-i", str(targets), "-t", YARRP[name], "-m", str(max_ttl), "-r", str(pps),
                "-p", str(80 + args.flow), "-o", str(out)]
        # Yarrp allows one instance per machine via a lock in $HOME/.yarrp/.
        # Parallel labs are separate networks, so give each run its own lock.
        env = os.environ | {"HOME": tmp} if os.environ.get("NETLAB_TOPO") else None
        res = subprocess.run(argv, capture_output=True, text=True, timeout=args.deadline, env=env)
        traces = parsers.parse_yarrp(out.read_text()) if out.exists() else []
    trace = next((t for t in traces if t.dst == addr), None)
    if trace is None:
        trace = Trace("yarrp", YARRP[name].lower(), addr, meta={"probes_sent": max_ttl})
        trace.meta["error"] = (res.stderr or res.stdout).strip()[-300:] or "no replies recorded"
    trace.meta["argv"] = [prog, "-t", YARRP[name], "-m", str(max_ttl), "-r", str(pps), "-p", str(80 + args.flow)]
    return trace


def run_tool(name: str, args) -> Trace:
    """Run one measurement with tool ``name`` and return it as a Trace."""
    started = time.time()
    if name in EXTERNAL:
        algorithm, build = EXTERNAL[name]
        argv = build(args)
        if not shutil.which(argv[0]):
            raise SystemExit(f"tracelab: {argv[0]} not found on PATH (run 'make build'?)")
        res = subprocess.run(argv, capture_output=True, text=True, timeout=args.deadline)
        tool = LABEL.get(name, argv[0])
        if algorithm == "mda":
            trace = parsers.parse_mda(res.stdout, tool)
        else:
            trace = parsers.parse_traceroute(res.stdout, tool, algorithm)
        trace.meta["argv"] = argv
        if res.returncode != 0 or not trace.probes:
            trace.meta["error"] = (res.stderr or res.stdout).strip()[-300:]
    elif name in DUBLIN:
        trace = run_dublin(name, args)
    elif name in YARRP:
        trace = run_yarrp(name, args)
    elif name in INTERNAL:
        from . import probing

        algorithm = name.split("-", 1)[1]
        # Like traceroute(8), classic picks a new source port per invocation;
        # the Paris-style algorithms keep it fixed and vary only --flow.
        sport = args.sport or (_rng(args).randrange(32768, 61000) if algorithm == "classic" else 33456)
        with probing.Prober(args.dst, sport=sport, timeout=args.wait) as prober:
            if algorithm == "classic":
                trace = probing.classic(prober, args.max_ttl, args.queries)
            elif algorithm == "paris":
                trace = probing.paris(prober, args.max_ttl, args.queries, flow=args.flow)
            else:
                trace = probing.mda(prober, args.max_ttl, alpha=args.alpha)
            trace.meta.update(probes_sent=prober.sent, sport=sport)
    else:
        raise SystemExit(f"tracelab: unknown tool {name!r}; choose from {', '.join(ALL_TOOLS)}")
    if not trace.dst:
        trace.dst = args.dst
    trace.meta.update(started=round(started, 3), seconds=round(time.time() - started, 3))
    if os.environ.get("NETLAB_TOPO"):
        trace.meta["topology"] = os.environ["NETLAB_TOPO"]
    return trace


def _rng(args) -> random.Random:
    if not hasattr(args, "_rng"):
        args._rng = random.Random(args.seed)  # seed None => OS entropy
    return args._rng


def load_truth(args) -> dict | None:
    if getattr(args, "topo", None):
        from .netlab import load_plan

        return load_plan(args.topo).truth()
    path = getattr(args, "truth", None) or os.environ.get("NETLAB_MAP")
    return json.loads(Path(path).read_text()) if path else None


def _names(truth: dict | None) -> dict[str, str]:
    return dict(truth["addr"]) if truth else {}


def cmd_trace(args) -> int:
    trace = run_tool(args.tool, args)
    truth = load_truth(args)
    if args.json:
        print(json.dumps(trace.to_dict()))
    else:
        print(trace.render(_names(truth)))
        _print_findings(trace, truth)
    return 0


def findings(trace: Trace, truth: dict | None) -> list[str]:
    """The '!' lines printed under a trace: anomalies, and false links when the truth is known."""
    names = _names(truth)
    nm = lambda a: names.get(a, a)  # noqa: E731
    out = [f"  ! loop: {nm(a)} at hops {ttl} and {ttl + 1}" for ttl, a in anomalies.loops(trace)]
    out += [f"  ! cycle: {nm(a)} at hops {i} and {j}" for a, i, j in anomalies.cycles(trace)]
    out += [f"  ! diamond: {len(mids)} interfaces at hop {ttl}: {', '.join(map(nm, mids))}"
            for ttl, mids in anomalies.diamonds(trace)]
    if truth:
        rep = anomalies.check_truth(trace, truth)
        out += [f"  ! FALSE LINK (not in topology): {a} -> {b}" for a, b in sorted(rep.false_links)]
    return out


def _print_findings(trace: Trace, truth: dict | None) -> None:
    for line in findings(trace, truth):
        print(line)


def cmd_campaign(args) -> int:
    tools = [t.strip() for t in args.tools.split(",") if t.strip()]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    base_flow = args.flow
    with open(out, "a" if args.append else "w") as fh:
        for run in range(args.runs):
            for tool in tools:
                args.flow = base_flow + (run if args.vary_flow else 0)
                trace = run_tool(tool, args)
                trace.meta["run"] = run
                dump_jsonl([trace], fh)
            if not args.quiet and (run + 1) % max(1, args.runs // 10) == 0:
                print(f"tracelab: run {run + 1}/{args.runs}", file=sys.stderr)
    print(f"tracelab: wrote {args.runs * len(tools)} traces to {out}", file=sys.stderr)
    return 0


def cmd_parse(args) -> int:
    text = Path(args.file).read_text() if args.file != "-" else sys.stdin.read()
    if args.format == "mda":
        trace = parsers.parse_mda(text)
    else:
        trace = parsers.parse_traceroute(text, args.format, "paris" if "paris" in args.format else "classic")
    print(json.dumps(trace.to_dict()))
    return 0


def cmd_analyze(args) -> int:
    traces = [t for f in args.files for t in load_jsonl(f)]
    truth = load_truth(args)
    rows = anomalies.summarize(traces, truth)
    table = anomalies.to_markdown(rows)
    print(table)
    if args.md:
        Path(args.md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md).write_text(table + "\n")
    if args.show:
        for t in traces[: args.show]:
            print("\n" + t.render(_names(truth)))
            _print_findings(t, truth)
    return 0


def cmd_graph(args) -> int:
    """Graphviz DOT of everything a set of traces discovered."""
    truth = load_truth(args)
    owner = _names(truth)
    edges: dict[tuple[str, str], set[str]] = {}
    for f in args.files:
        for t in load_jsonl(f):
            if args.tool and t.label != args.tool:
                continue
            for a, b in anomalies.inferred_links(t):
                a, b = owner.get(a, a), owner.get(b, b)
                if a != b:
                    edges.setdefault((a, b), set()).add(t.label)
    real = {frozenset(e) for e in truth["edges"]} if truth else None
    print("digraph traces {\n  rankdir=LR; node [shape=box, fontname=monospace];")
    for (a, b), _labels in sorted(edges.items()):
        false = real is not None and frozenset((a, b)) not in real
        style = ' [color=red, style=dashed, label="false"]' if false else ""
        print(f'  "{a}" -> "{b}"{style};')
    print("}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["evaluate"]:  # its own sub-commands and --help
        from . import evaluate
        return evaluate.main(argv[1:])
    if argv[:1] == ["serve"]:
        from . import server
        return server.main(argv[1:])
    if argv[:1] == ["webdata"]:
        from . import webdata
        return webdata.main(argv[1:])
    ap = argparse.ArgumentParser(prog="tracelab", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    def probing_opts(p):
        p.add_argument("dst")
        p.add_argument("-q", "--queries", type=int, default=3, help="probes per hop (default 3)")
        p.add_argument("-w", "--wait", type=float, default=1.0, help="reply timeout in s (default 1)")
        p.add_argument("-m", "--max-ttl", type=int, default=30)
        p.add_argument("--flow", type=int, default=0, help="flow id for Paris-style tools")
        p.add_argument("--sport", type=int, help="fix the UDP source port of tracelab-* tools")
        p.add_argument("--seed", type=int, help="seed for random choices (reproducible campaigns)")
        p.add_argument("--alpha", type=float, default=0.05, help="MDA failure bound (default 0.05)")
        p.add_argument("--deadline", type=float, default=120, help="kill external tools after N s")
        p.add_argument("--gap", type=float, default=1.0,
                       help="ms between probes for dublin (--delay) and yarrp (rate = 1000/gap pps); default 1")
        p.add_argument("--paths", type=int, default=20, help="flows probed by dublin-multi (default 20)")

    def truth_opts(p):
        p.add_argument("--topo", help="lab topology to use as ground truth")
        p.add_argument("--truth", help="ground-truth JSON (default: $NETLAB_MAP inside the lab)")

    p = sub.add_parser("trace", help="run one measurement and print it")
    p.add_argument("-t", "--tool", default="tracelab-paris", choices=ALL_TOOLS)
    p.add_argument("--json", action="store_true")
    probing_opts(p)
    truth_opts(p)
    p.set_defaults(fn=cmd_trace)

    p = sub.add_parser("campaign", help="repeat measurements with several tools, save JSONL")
    p.add_argument("--tools", default="traceroute,paris-traceroute", help=f"comma list of: {', '.join(ALL_TOOLS)}")
    p.add_argument("--runs", type=int, default=20)
    p.add_argument("--out", required=True)
    p.add_argument("--append", action="store_true")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--no-vary-flow", dest="vary_flow", action="store_false",
                   help="keep the Paris flow id fixed across runs (default: run N uses flow N)")
    probing_opts(p)
    p.set_defaults(fn=cmd_campaign)

    p = sub.add_parser("parse", help="convert saved tool output to trace JSON")
    p.add_argument("-f", "--format", default="traceroute", choices=("traceroute", "paris-traceroute", "mda"))
    p.add_argument("file", help="text file, or - for stdin")
    p.set_defaults(fn=cmd_parse)

    p = sub.add_parser("analyze", help="anomaly statistics for JSONL trace files")
    p.add_argument("files", nargs="+")
    p.add_argument("--md", help="also write the table to this Markdown file")
    p.add_argument("--show", type=int, default=0, metavar="N", help="print the first N traces")
    truth_opts(p)
    p.set_defaults(fn=cmd_analyze)

    p = sub.add_parser("graph", help="Graphviz DOT of the links found in JSONL trace files")
    p.add_argument("files", nargs="+")
    p.add_argument("--tool", help="only this tool/algorithm label, e.g. traceroute/classic")
    truth_opts(p)
    p.set_defaults(fn=cmd_graph)

    sub.add_parser("evaluate", help="evaluate Paris, Dublin and Yarrp over a target list (run / report)")
    sub.add_parser("serve", help="HTTP API that runs lab measurements for the website (see docs/website.md)")
    sub.add_parser("webdata", help="export topologies, results and examples for the website (web/data/)")

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except PermissionError:
        raise SystemExit("tracelab: raw sockets need privileges; run inside 'netlab run ...' or as root")
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
