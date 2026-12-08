"""The website's lab server (tracelab serve): input checks, queue limits, HTTP API."""

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tests.helpers import ROOT  # noqa: F401  (puts src/ on sys.path)
from tracelab import server
from tracelab.model import Probe, Trace


class Validate(unittest.TestCase):
    def test_accepts_known_choices(self):
        self.assertEqual(server.validate({"kind": "trace", "topo": "diamond", "tool": "traceroute"}),
                         {"kind": "trace", "topo": "diamond", "tool": "traceroute", "queries": 1})
        self.assertEqual(server.validate({"kind": "evaluate"})["experiment"], "07-evaluation")
        self.assertEqual(server.validate({"kind": "experiment", "experiment": "01-loops", "runs": 5})["runs"], 5)

    def test_rejects_anything_else(self):
        bad = [
            None, [], {"kind": "shell", "cmd": "id"},
            {"kind": "trace", "topo": "diamond; rm -rf /", "tool": "traceroute"},
            {"kind": "trace", "topo": "internet-sim", "tool": "traceroute"},
            {"kind": "trace", "topo": "diamond", "tool": "nc"},
            {"kind": "trace", "topo": "diamond", "tool": "traceroute", "queries": 50},
            {"kind": "experiment", "experiment": "../../bin", "runs": 5},
            {"kind": "experiment", "experiment": "05-three-tools", "runs": 1000},
            {"kind": "experiment", "experiment": "05-three-tools", "runs": "5"},
            {"kind": "experiment", "experiment": "05-three-tools", "runs": True},
        ]
        for body in bad:
            with self.assertRaises(server.BadRequest, msg=body):
                server.validate(body)

    def test_trace_result_marks_false_links(self):
        truth = {"addr": {"1": "lb", "2": "a", "3": "c", "9": "dst"}, "edges": [["lb", "a"], ["lb", "b"], ["b", "c"]],
                 "nodes": {n: {"kind": "router"} for n in ("lb", "a", "b", "c")} | {"dst": {"kind": "host"}}}
        t = Trace("traceroute", "classic", "9", [Probe(1, "1"), Probe(2, "2"), Probe(3, "3")])
        r = server.trace_result(t, truth)
        self.assertEqual(r["false_links"], [["a", "c"]])
        self.assertEqual(r["true_links"], [["lb", "a"]])
        self.assertIn("FALSE LINK", r["text"])
        self.assertEqual(r["hops"][1], {"ttl": 2, "nodes": ["a"], "stars": 0})


def drain(r, timeout=5.0):
    """Wait until the runner's worker has finished every job (before its folder is deleted)."""
    end = time.time() + timeout
    while time.time() < end:
        with r.lock:
            if not r.queue and r.current is None:
                return
        time.sleep(0.01)


def fake_runner(folder, **kw):
    """A Runner whose jobs finish instantly (or wait for a release, to test the queue)."""
    r = server.Runner(Path(folder), **kw)
    r.gate = threading.Event()
    r.gate.set()

    def execute(job):
        r.gate.wait(5)
        return {"echo": job.spec}
    r.execute = execute
    r.start()
    return r


class Queue(unittest.TestCase):
    def test_per_client_and_queue_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = fake_runner(tmp, max_queue=3, per_client=2)
            r.gate.clear()  # hold the first job so the others stay queued
            spec = {"kind": "trace", "topo": "line", "tool": "traceroute", "queries": 1}
            r.submit(spec, "a")
            for _ in range(100):  # wait until the worker holds it (running, not queued)
                if r.current:
                    break
                time.sleep(0.01)
            r.submit(spec, "a")
            with self.assertRaises(server.BadRequest):
                r.submit(spec, "a")  # a third run for the same visitor
            r.submit(spec, "b")
            r.submit(spec, "c")
            with self.assertRaises(server.BadRequest):
                r.submit(spec, "d")  # queue full
            r.gate.set()
            drain(r)

    def test_old_jobs_are_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = fake_runner(tmp, keep=3)
            spec = {"kind": "trace", "topo": "line", "tool": "traceroute", "queries": 1}
            first = r.submit(spec, "a")
            for _ in range(5):
                time.sleep(0.05)
                r.submit(spec, f"x{_}")
            drain(r)
            self.assertNotIn(first.id, r.jobs)
            self.assertLessEqual(len(r.jobs), 4)


class Http(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        site = Path(self.tmp.name) / "site"
        site.mkdir()
        (site / "index.html").write_text("<h1>site</h1>")
        self.runner = fake_runner(Path(self.tmp.name) / "jobs")
        self.srv = server.make_server("127.0.0.1", 0, self.runner, origins=["https://team.github.io"],
                                      token="s3cret", site=site)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        drain(self.runner)
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def call(self, path, body=None, headers=None, method=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Origin": "https://team.github.io", **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, dict(res.headers), res.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_health_and_cors(self):
        status, headers, body = self.call("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Access-Control-Allow-Origin"], "https://team.github.io")
        self.assertTrue(json.loads(body)["auth"])
        status, headers, _ = self.call("/api/health", headers={"Origin": "https://evil.example"})
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_preflight(self):
        status, headers, _ = self.call("/api/jobs", method="OPTIONS")
        self.assertEqual(status, 204)
        self.assertIn("Authorization", headers["Access-Control-Allow-Headers"])

    def test_token_required_then_job_runs(self):
        spec = {"kind": "trace", "topo": "line", "tool": "traceroute"}
        self.assertEqual(self.call("/api/jobs", spec)[0], 401)
        status, _, body = self.call("/api/jobs", spec, {"Authorization": "Bearer s3cret"})
        self.assertEqual(status, 202)
        job = json.loads(body)
        for _ in range(50):
            got = json.loads(self.call(f"/api/jobs/{job['id']}")[2])
            if got["state"] == "done":
                break
            time.sleep(0.05)
        self.assertEqual(got["state"], "done")
        self.assertEqual(got["result"]["echo"]["topo"], "line")
        listing = json.loads(self.call("/api/jobs")[2])
        self.assertEqual(listing[0]["id"], job["id"])
        self.assertNotIn("log", listing[0])

    def test_bad_request_and_static_files(self):
        status, _, body = self.call("/api/jobs", {"kind": "trace", "topo": "x", "tool": "y"}, {"Authorization": "Bearer s3cret"})
        self.assertEqual(status, 400)
        self.assertIn("topo must be", json.loads(body)["error"])
        self.assertEqual(self.call("/")[2], b"<h1>site</h1>")
        self.assertEqual(self.call("/../../etc/passwd")[0], 404)
        self.assertEqual(self.call("/api/jobs/nope/files/x.md")[0], 404)


if __name__ == "__main__":
    unittest.main()
