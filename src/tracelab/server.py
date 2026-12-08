"""tracelab serve: the HTTP API behind the project website.

The website (web/, hosted on GitHub Pages) can run measurements on a server that has
this repository and its lab. Every measurement runs inside netlab, the simulated network:
no probe ever leaves the server, so the public can start runs without anyone's real
network being probed. Only fixed choices are accepted (lab networks, tools, experiments,
small run counts), commands are argument lists (never a shell), one job runs at a time,
the queue and each visitor's share of it are limited, every job has a time limit, and
old jobs are deleted.

    GET  /api/health                  what this server can run, queue length
    GET  /api/topologies              every lab network with its ground truth
    POST /api/jobs                    {"kind": "trace", "topo": "diamond", "tool": "traceroute", "queries": 1}
                                      {"kind": "experiment", "experiment": "05-three-tools", "runs": 10}
                                      {"kind": "evaluate", "runs": 3}
    GET  /api/jobs                    recent jobs (no logs)
    GET  /api/jobs/ID                 one job: state, queue position, log, result
    GET  /api/jobs/ID/files/NAME      a result file (report.md, dashboard.html, metrics.json, ...)

    tracelab serve [--port 8080] [--allow-origin URL] [--token SECRET] [--site web]

``--site DIR`` also serves the website itself, so one command gives a complete local copy.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
import uuid
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import cli
from .model import Trace
from .netlab import load_plan

ROOT = Path(__file__).resolve().parents[2]
NETLAB = str(ROOT / "bin" / "netlab")

# Networks a visitor can trace through (internet-sim has no single "dst": it is for evaluate)
LAB_TOPOLOGIES = ("line", "unequal-diamond", "diamond", "wide-diamond", "diamond-per-packet",
                  "anonymous", "nat", "nat-control", "diamond-transport")
LAB_TOOLS = ("traceroute", "traceroute-icmp", "paris-traceroute", "paris-traceroute-mda",
             "paris-traceroute-tcp", "paris-traceroute-icmp", "dublin", "dublin-multi",
             "yarrp-udp", "yarrp-tcp", "yarrp-icmp", "tracelab-classic", "tracelab-paris", "tracelab-mda")
# experiment -> (environment variable for the run count, min, max, default, time limit in s)
EXPERIMENTS = {
    "01-loops": ("RUNS", 5, 50, 20, 900),
    "02-false-links": ("RUNS", 5, 50, 20, 900),
    "03-mda-coverage": ("RUNS", 5, 30, 10, 1200),
    "04-per-packet": ("RUNS", 5, 50, 20, 900),
    "05-three-tools": ("RUNS", 3, 20, 5, 1800),
    "06-nat": ("RUNS", 3, 20, 5, 1200),
    "07-evaluation": ("EVAL_RUNS", 2, 3, 3, 1500),
    "08-icmp-balancing": ("RUNS", 5, 30, 10, 1500),
}
SERVABLE = {".md", ".json", ".html", ".dot", ".svg", ".txt"}
LOG_LIMIT = 200_000
TRACE_TIMEOUT = 180


class BadRequest(ValueError):
    pass


def tool_env() -> dict:
    env = dict(os.environ)
    env["PATH"] = f"{ROOT / 'bin'}:{ROOT / '.prefix' / 'bin'}:{env.get('PATH', '')}"
    env["PYTHONPATH"] = f"{ROOT / 'src'}:{env.get('PYTHONPATH', '')}"
    return env


def topology_info(name: str) -> dict:
    path = ROOT / "lab" / "topologies" / f"{name}.toml"
    spec = tomllib.loads(path.read_text())
    truth = load_plan(name).truth()
    return {"name": name, "description": " ".join((spec.get("description") or "").split()), **truth}


def all_topologies() -> list[dict]:
    names = sorted(p.stem for p in (ROOT / "lab" / "topologies").glob("*.toml"))
    return [topology_info(n) for n in names]


# --------------------------------------------------------------------------- measurements


def trace_command(topo: str, tool: str, queries: int) -> list[str]:
    return [NETLAB, "run", topo, "-n", "src", "--",
            "tracelab", "trace", "-t", tool, "-m", "32", "-q", str(queries), "--json", "dst"]


def trace_result(trace: Trace, truth: dict) -> dict:
    """What the website shows for one trace: the text output plus hops and links by node name."""
    from . import anomalies

    names = truth["addr"]
    nm = lambda a: names.get(a, a)  # noqa: E731
    rep = anomalies.check_truth(trace, truth)
    hops = [{"ttl": ttl, "nodes": [nm(a) for a in trace.addrs(ttl)],
             "stars": sum(p.addr is None for p in trace.hop(ttl))} for ttl in trace.ttls()]
    return {
        "text": "\n".join([trace.render(names), *cli.findings(trace, truth)]),
        "hops": hops,
        "true_links": sorted([a, b] for a, b in rep.true_links),
        "false_links": sorted([a, b] for a, b in rep.false_links),
        "nodes_seen": sorted(rep.nodes_seen),
        "loops": len(anomalies.loops(trace)),
        "diamonds": len(anomalies.diamonds(trace)),
        "probes": trace.meta.get("probes_sent", len(trace.probes)),
        "seconds": round(trace.meta.get("seconds", 0), 2),
        "tool": trace.tool, "algorithm": trace.algorithm,
    }


def run_trace(topo: str, tool: str, queries: int = 1, timeout: float = TRACE_TIMEOUT) -> dict:
    res = subprocess.run(trace_command(topo, tool, queries), capture_output=True, text=True,
                         timeout=timeout, env=tool_env(), cwd=ROOT)
    line = next((l for l in reversed(res.stdout.splitlines()) if l.startswith("{")), None)
    if res.returncode or not line:
        raise RuntimeError((res.stderr or res.stdout or "no output").strip()[-2000:])
    return trace_result(Trace.from_dict(json.loads(line)), load_plan(topo).truth())


# --------------------------------------------------------------------------- jobs


def validate(body: dict) -> dict:
    """A clean job description, or BadRequest. Nothing from the request reaches a command unchecked."""
    if not isinstance(body, dict):
        raise BadRequest("send a JSON object")
    kind = body.get("kind")
    if kind == "trace":
        topo, tool = body.get("topo"), body.get("tool")
        if topo not in LAB_TOPOLOGIES:
            raise BadRequest(f"topo must be one of: {', '.join(LAB_TOPOLOGIES)}")
        if tool not in LAB_TOOLS:
            raise BadRequest(f"tool must be one of: {', '.join(LAB_TOOLS)}")
        q = body.get("queries", 1)
        if q not in (1, 2, 3):
            raise BadRequest("queries must be 1, 2 or 3")
        return {"kind": "trace", "topo": topo, "tool": tool, "queries": q}
    if kind in ("experiment", "evaluate"):
        exp = "07-evaluation" if kind == "evaluate" else body.get("experiment")
        if exp not in EXPERIMENTS:
            raise BadRequest(f"experiment must be one of: {', '.join(EXPERIMENTS)}")
        _, lo, hi, default, _ = EXPERIMENTS[exp]
        runs = body.get("runs", default)
        if not isinstance(runs, int) or isinstance(runs, bool) or not lo <= runs <= hi:
            raise BadRequest(f"runs for {exp} must be a whole number from {lo} to {hi}")
        return {"kind": "experiment", "experiment": exp, "runs": runs}
    raise BadRequest('kind must be "trace", "experiment" or "evaluate"')


class Job:
    def __init__(self, spec: dict, client: str, folder: Path):
        self.id = uuid.uuid4().hex[:12]
        self.spec, self.client, self.dir = spec, client, folder / self.id
        self.state = "queued"  # queued | running | done | failed
        self.created, self.started, self.finished = time.time(), None, None
        self.log = ""
        self.result: dict | None = None
        self.error: str | None = None

    def add_log(self, text: str) -> None:
        self.log = (self.log + text)[-LOG_LIMIT:]

    def public(self, position: int | None = None, log: bool = True) -> dict:
        d = {"id": self.id, "spec": self.spec, "state": self.state, "created": self.created,
             "started": self.started, "finished": self.finished, "error": self.error,
             "result": self.result if log else None, "position": position}
        if log:
            d["log"] = self.log
        return d


class Runner:
    """One worker thread; jobs run strictly one after another."""

    def __init__(self, folder: Path, max_queue: int = 20, per_client: int = 3, keep: int = 100):
        self.folder = folder
        self.max_queue, self.per_client, self.keep = max_queue, per_client, keep
        self.jobs: dict[str, Job] = {}
        self.order: deque[str] = deque()
        self.queue: deque[Job] = deque()
        self.lock = threading.Condition()
        self.current: Job | None = None
        self.execute = self._execute  # replaced in tests

    def submit(self, spec: dict, client: str) -> Job:
        with self.lock:
            if len(self.queue) >= self.max_queue:
                raise BadRequest("the server's queue is full; try again in a few minutes")
            mine = sum(j.client == client for j in self.queue) + (self.current is not None and self.current.client == client)
            if mine >= self.per_client:
                raise BadRequest(f"you already have {mine} runs waiting; wait for them to finish")
            job = Job(spec, client, self.folder)
            self.jobs[job.id] = job
            self.order.append(job.id)
            self.queue.append(job)
            self._prune()
            self.lock.notify()
            return job

    def position(self, job: Job) -> int | None:
        with self.lock:
            return list(self.queue).index(job) + 1 if job in self.queue else None

    def _prune(self) -> None:
        while len(self.order) > self.keep:
            old = self.jobs.get(self.order[0])
            if old and old.state in ("queued", "running"):
                break
            self.order.popleft()
            if old:
                self.jobs.pop(old.id, None)
                shutil.rmtree(old.dir, ignore_errors=True)

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="tracelab-runner").start()

    def _loop(self) -> None:
        while True:
            with self.lock:
                while not self.queue:
                    self.lock.wait()
                job = self.queue.popleft()
                self.current = job
            job.state, job.started = "running", time.time()
            try:
                job.dir.mkdir(parents=True, exist_ok=True)
                job.result = self.execute(job)
                job.state = "done"
            except Exception as exc:  # noqa: BLE001 - reported to the visitor
                job.state, job.error = "failed", str(exc)[-2000:] or exc.__class__.__name__
            job.finished = time.time()
            with self.lock:
                self.current = None

    # ---- the real work
    def _execute(self, job: Job) -> dict:
        spec = job.spec
        if spec["kind"] == "trace":
            job.add_log(f"$ {' '.join(trace_command(spec['topo'], spec['tool'], spec['queries'])[1:])}\n")
            return run_trace(spec["topo"], spec["tool"], spec["queries"])
        exp = spec["experiment"]
        env_name, *_, limit = EXPERIMENTS[exp]
        raw, out = job.dir / "raw", job.dir / "out"
        raw.mkdir(exist_ok=True)
        out.mkdir(exist_ok=True)
        env = tool_env() | {env_name: str(spec["runs"]), "TRACELAB_RAW_DIR": str(raw), "TRACELAB_OUT_DIR": str(out)}
        cmd = [str(ROOT / "experiments" / exp / "run.sh")]
        job.add_log(f"$ {env_name}={spec['runs']} experiments/{exp}/run.sh\n")
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, start_new_session=True)
        timer = threading.Timer(limit, lambda: os.killpg(proc.pid, signal.SIGKILL))
        timer.start()
        try:
            for line in proc.stdout:
                job.add_log(line)
            code = proc.wait()
        finally:
            timer.cancel()
        if code:
            raise RuntimeError(f"the experiment stopped with exit code {code} (time limit {limit // 60} min); see the log")
        tables = [{"name": p.stem, "markdown": p.read_text()}
                  for p in sorted(out.glob("*.md"), key=lambda p: (p.stem in ("line", "nat-control"), p.stem)) if p.name != "report.md"]
        files = sorted(p.name for p in out.iterdir() if p.suffix in SERVABLE)
        result = {"experiment": exp, "runs": spec["runs"], "tables": tables, "files": files}
        if (out / "metrics.json").exists():
            result["metrics"] = json.loads((out / "metrics.json").read_text())
        return result


# --------------------------------------------------------------------------- HTTP


class Api(BaseHTTPRequestHandler):
    server_version = "tracelab"
    runner: Runner
    origins: tuple[str, ...] = ("*",)
    token: str | None = None
    site: Path | None = None
    behind_proxy = False
    health_extra: dict = {}

    def log_message(self, fmt, *args):  # quieter than the default; one line per request
        sys.stderr.write(f"{self.client()} {fmt % args}\n")

    def client(self) -> str:
        if self.behind_proxy:
            for h in ("CF-Connecting-IP", "X-Forwarded-For"):
                if self.headers.get(h):
                    return self.headers[h].split(",")[0].strip()
        return self.client_address[0]

    def cors(self) -> None:
        origin = self.headers.get("Origin")
        if "*" in self.origins:
            self.send_header("Access-Control-Allow-Origin", "*")
        elif origin in self.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def reply(self, status: int, body, ctype: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else (
            json.dumps(body).encode() if ctype == "application/json" else str(body).encode())
        self.send_response(status)
        self.cors()
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/json")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def error(self, status: int, message: str) -> None:
        self.reply(status, {"error": message})

    def do_OPTIONS(self):  # CORS preflight
        self.send_response(HTTPStatus.NO_CONTENT)
        self.cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        parts = [p for p in path.split("/") if p]
        try:
            if parts[:1] != ["api"]:
                return self.static(path)
            if parts == ["api", "health"]:
                with self.runner.lock:
                    busy = self.runner.current is not None
                    queued = len(self.runner.queue)
                return self.reply(200, {"ok": True, "busy": busy, "queued": queued, "auth": bool(self.token),
                                        "topologies": list(LAB_TOPOLOGIES), "tools": list(LAB_TOOLS),
                                        "experiments": {k: {"min": v[1], "max": v[2], "default": v[3]}
                                                        for k, v in EXPERIMENTS.items()}, **self.health_extra})
            if parts == ["api", "topologies"]:
                return self.reply(200, all_topologies())
            if parts == ["api", "jobs"]:
                with self.runner.lock:
                    jobs = [self.runner.jobs[i] for i in reversed(self.runner.order) if i in self.runner.jobs][:30]
                return self.reply(200, [j.public(self.runner.position(j), log=False) for j in jobs])
            if len(parts) >= 3 and parts[:2] == ["api", "jobs"]:
                job = self.runner.jobs.get(parts[2])
                if not job:
                    return self.error(404, "no such job (old jobs are deleted)")
                if len(parts) == 3:
                    return self.reply(200, job.public(self.runner.position(job)))
                if len(parts) == 5 and parts[3] == "files":
                    f = job.dir / "out" / parts[4]
                    if Path(parts[4]).suffix not in SERVABLE or "/" in parts[4] or not f.is_file():
                        return self.error(404, "no such file")
                    return self.reply(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "text/plain")
            return self.error(404, "unknown address")
        except Exception as exc:  # noqa: BLE001
            return self.error(500, f"server error: {exc}")

    do_HEAD = do_GET

    def do_POST(self):
        if urlsplit(self.path).path.rstrip("/") != "/api/jobs":
            return self.error(404, "unknown address")
        if self.token and self.headers.get("Authorization", "") != f"Bearer {self.token}":
            return self.error(401, "this server needs an access token: ask the person running it")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 10_000:
                return self.error(413, "request too large")
            spec = validate(json.loads(self.rfile.read(n) or b"null"))
            job = self.runner.submit(spec, self.client())
        except (BadRequest, json.JSONDecodeError) as exc:
            return self.error(400, str(exc))
        return self.reply(202, job.public(self.runner.position(job)))

    def static(self, path: str):
        if not self.site:
            return self.error(404, "this server only has the API (/api/...)")
        rel = path.lstrip("/") or "index.html"
        f = (self.site / rel).resolve()
        if f.is_dir():
            f = f / "index.html"
        if not f.is_relative_to(self.site) or not f.is_file():
            return self.error(404, "not found")
        return self.reply(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")


def self_check() -> dict:
    """Does the lab work here? (user namespaces, built tools)"""
    try:
        res = subprocess.run([NETLAB, "run", "line", "-n", "src", "--", "true"], capture_output=True, text=True,
                             timeout=60, env=tool_env(), cwd=ROOT)
        lab = res.returncode == 0
        why = None if lab else (res.stderr.strip().splitlines() or ["netlab failed"])[-1]
    except Exception as exc:  # noqa: BLE001
        lab, why = False, str(exc)
    tools = {t: bool(shutil.which(t, path=tool_env()["PATH"]))
             for t in ("paris-traceroute", "dublin-traceroute", "yarrp", "traceroute")}
    return {"lab": lab, "lab_problem": why, "installed": tools}


def make_server(host: str, port: int, runner: Runner, origins=("*",), token=None, site=None,
                behind_proxy=False, health_extra=None) -> ThreadingHTTPServer:
    handler = type("Handler", (Api,), {"runner": runner, "origins": tuple(origins), "token": token,
                                       "site": site.resolve() if site else None, "behind_proxy": behind_proxy,
                                       "health_extra": health_extra or {}})
    return ThreadingHTTPServer((host, port), handler)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tracelab serve", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1; 0.0.0.0 = everyone)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--allow-origin", action="append", default=[],
                    help="website allowed to call the API, e.g. https://NAME.github.io (repeatable; default: any)")
    ap.add_argument("--token", default=os.environ.get("TRACELAB_TOKEN"),
                    help="require 'Authorization: Bearer TOKEN' to start runs (or set TRACELAB_TOKEN)")
    ap.add_argument("--site", type=Path, help="also serve the website from this folder (e.g. web)")
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "server", help="where job files go")
    ap.add_argument("--max-queue", type=int, default=20)
    ap.add_argument("--per-client", type=int, default=3, help="queued runs allowed per visitor")
    ap.add_argument("--behind-proxy", action="store_true",
                    help="trust CF-Connecting-IP / X-Forwarded-For for the visitor's address (Cloudflare Tunnel, Caddy)")
    args = ap.parse_args(argv)

    check = self_check()
    if not check["lab"]:
        print(f"tracelab serve: WARNING: the lab does not work here: {check['lab_problem']}\n"
              "  runs will fail; see 'make doctor' and docs/website.md", file=sys.stderr)
    runner = Runner(args.data / "jobs", max_queue=args.max_queue, per_client=args.per_client)
    runner.start()
    srv = make_server(args.host, args.port, runner, args.allow_origin or ["*"], args.token, args.site,
                      args.behind_proxy, check)
    where = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    print(f"tracelab serve: API on {where}/api/health" + (f", website on {where}/" if args.site else ""), file=sys.stderr)
    if args.token:
        print("tracelab serve: starting runs needs the access token", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
