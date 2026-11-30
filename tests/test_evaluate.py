"""Metrics of the evaluation framework (experiment 07) and the SVG charts."""

import unittest
import xml.etree.ElementTree as ET

from tests.helpers import ROOT  # noqa: F401  (puts src/ on sys.path)
from tracelab import evaluate as ev
from tracelab import svgplot
from tracelab.model import Probe, Trace


def trace(dst, hops, kinds=None, t0=100.0):
    """hops: addresses by TTL from 1 (None = no reply)."""
    kinds = kinds or {}
    probes = [Probe(i + 1, a, kind=kinds.get(i + 1, "time-exceeded" if a else None)) for i, a in enumerate(hops)]
    return Trace("x", "paris", dst, probes, meta={"times": [t0 + i if a else None for i, a in enumerate(hops)],
                                                  "probes_sent": len(hops)})


class CleanPath(unittest.TestCase):
    def test_stops_at_destination(self):
        hops, reached, _, _ = ev.clean_path(trace("9.9.9.9", ["r1", "r2", "9.9.9.9", "9.9.9.9"]))
        self.assertEqual(hops, ["r1", "r2", "DST"])
        self.assertTrue(reached)

    def test_unreachable_is_an_interface_not_a_hop(self):
        t = trace("9.9.9.9", ["r1", None, None, "r1"], kinds={4: "dest-unreach"})
        hops, reached, _, unreach = ev.clean_path(t)
        self.assertEqual(hops, ["r1"])
        self.assertFalse(reached)
        self.assertEqual([a for a, _ in unreach], ["r1"])

    def test_repeated_router_ends_the_path(self):
        # Paris prints no reply kinds: an unroutable target shows the same router at every TTL
        hops, _, _, _ = ev.clean_path(trace("9.9.9.9", ["gw", "gw", None, "gw"], kinds={2: None, 4: None}))
        self.assertEqual(hops, ["gw"])

    def test_trailing_stars_are_dropped_inner_stars_kept(self):
        hops, _, _, _ = ev.clean_path(trace("9.9.9.9", ["r1", None, "r3", None, None]))
        self.assertEqual(hops, ["r1", None, "r3"])


class Measures(unittest.TestCase):
    def test_jaccard(self):
        self.assertEqual(ev.jaccard({1, 2}, {2, 3}), 1 / 3)
        self.assertEqual(ev.jaccard(set(), set()), 1.0)

    def test_edit_distance(self):
        self.assertEqual(ev.edit_distance(list("abc"), list("abc")), 0)
        self.assertEqual(ev.edit_distance(list("abc"), list("axc")), 1)
        self.assertEqual(ev.edit_distance(list("abc"), list("ab")), 1)
        self.assertEqual(ev.edit_distance([], list("ab")), 2)

    def test_edges_skip_stars_and_destination(self):
        self.assertEqual(ev.edges_of(["r1", "r2", None, "r4", "DST"]), {("r1", "r2")})

    def test_run_metrics(self):
        traces = [trace("9.9.9.1", ["r1", "r2", "9.9.9.1"]),
                  trace("9.9.9.2", ["r1", "r3", "r4"]),
                  trace("9.9.9.3", [None, None])]
        summary = {"started": 100.0, "finished": 110.0, "probes_sent": 200}
        truth = {"addr": {"r1": "R1", "r2": "R2", "r3": "R3", "r4": "R4"},
                 "edges": [["R1", "R2"], ["R1", "R3"]],  # r3-r4 is not a real link
                 "nodes": {n: {"kind": "router"} for n in ("R1", "R2", "R3", "R4")}}
        m = ev.run_metrics(traces, summary, truth)
        self.assertEqual(m["interfaces"], 4)
        self.assertEqual(m["edges"], 3)
        self.assertEqual(m["iface_rate"], 0.4)
        self.assertEqual(m["ifaces_per_1k_probes"], 20.0)
        self.assertAlmostEqual(m["coverage_pct"], 200 / 3)
        self.assertAlmostEqual(m["reached_pct"], 100 / 3)
        self.assertEqual(m["max_ttl_max"], 3)
        self.assertEqual(m["false_edges"], 1)
        self.assertEqual(m["routers_found"], 4)
        self.assertEqual(m["_curve_i"][-1], (2.0, 4))  # r4 first answered at t0 + 2


class Charts(unittest.TestCase):
    def test_charts_are_well_formed_svg(self):
        docs = [
            svgplot.bar_panels("t", "s", ["Paris", "Dublin", "Yarrp"],
                               [{"title": "a", "unit": "u", "values": [1, 2.5, 0], "better": "higher"}]),
            svgplot.step_lines("t", "s", {"Paris": [(0.5, 1), (2, 3)], "Yarrp": [(0.1, 2)]}, "x", "y"),
            svgplot.dot_rows("t", "s", {"Paris": [(3, "a"), (3, "b")], "Yarrp": [(0, "c")]}, "x"),
        ]
        for doc in docs:
            root = ET.fromstring(doc)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertTrue(root.iter("{http://www.w3.org/2000/svg}title"))  # tooltips present


class Dashboard(unittest.TestCase):
    def test_page_embeds_data_and_records_changed_paths(self):
        import json
        import re
        import tempfile
        from pathlib import Path
        from tracelab import dashboard
        from tracelab.model import dump_jsonl
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            paths = (["r1", "r2", "9.9.9.1"], ["r1", "r3", "9.9.9.1"])  # r2 -> r3 between runs
            for k, hops in enumerate(paths, 1):
                with open(run_dir / f"paris-run{k}.jsonl", "w") as fh:
                    dump_jsonl([trace("9.9.9.1", hops)], fh)
                (run_dir / f"paris-run{k}.json").write_text(json.dumps(
                    {"started": 100.0, "finished": 110.0, "probes_sent": 3, "targets": 1, "max_ttl": 32}))
            res = ev.evaluate(run_dir, None)
            changed = res["paris"]["_changed"]
            self.assertEqual([(c["target"], c["runs"], c["distance"]) for c in changed], [("9.9.9.1", [1, 2], 1)])
            first = json.loads((run_dir / "paris-run1.json").read_text())
            html = dashboard.page(ev.dashboard_data(res, ["paris"], first, run_dir, None))
            blob = re.search(r'id="data">(.*?)</script>', html, re.S).group(1)
            data = json.loads(blob)
            self.assertEqual(data["tools"]["paris"]["runs"][0]["interfaces"], 2)
            self.assertNotIn("</script", blob)
            self.assertTrue(html.startswith("<!doctype html>"))


if __name__ == "__main__":
    unittest.main()
