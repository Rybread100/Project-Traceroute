import unittest

from tests.helpers import FIXTURES
from tracelab import anomalies, parsers
from tracelab.model import Probe, Trace
from tracelab.netlab import load_plan


def trace(*hops, dst="9.9.9.9"):
    probes = [Probe(ttl, a) for ttl, addrs in enumerate(hops, start=1) for a in addrs]
    return Trace("t", "classic", dst, probes)


class Signatures(unittest.TestCase):
    def test_clean_path(self):
        t = trace(["A"], ["B"], ["C"])
        self.assertEqual((anomalies.loops(t), anomalies.cycles(t), anomalies.diamonds(t)), ([], [], []))

    def test_loop(self):
        self.assertEqual(anomalies.loops(trace(["A"], ["B"], ["B"], ["C"])), [(2, "B")])

    def test_destination_repeated_is_not_a_loop(self):
        self.assertEqual(anomalies.loops(trace(["A"], ["D"], ["D"], dst="D")), [])

    def test_cycle_needs_a_different_address_in_between(self):
        self.assertEqual(anomalies.cycles(trace(["A"], ["B"], ["A"])), [("A", 1, 3)])
        self.assertEqual(anomalies.cycles(trace(["A"], ["A"], ["A"])), [])

    def test_diamond(self):
        self.assertEqual(anomalies.diamonds(trace(["A"], ["B", "C"], ["D"])), [(2, ["B", "C"])])
        self.assertEqual(anomalies.diamonds(trace(["B", "C"], ["D"])), [])  # no head


class Links(unittest.TestCase):
    def test_index_pairing_without_flows(self):
        t = Trace("t", "classic", "D", [Probe(1, "A"), Probe(1, "B"), Probe(2, "C"), Probe(2, None)])
        self.assertEqual(anomalies.inferred_links(t), {("A", "C")})

    def test_flow_pairing(self):
        t = Trace("t", "mda", "D", [Probe(1, "A", flow=0), Probe(1, "B", flow=1),
                                    Probe(2, "C", flow=1), Probe(2, "D", flow=0)])
        self.assertEqual(anomalies.inferred_links(t), {("A", "D"), ("B", "C")})


class GroundTruth(unittest.TestCase):
    def setUp(self):
        self.truth = load_plan("unequal-diamond").truth()

    def test_classic_fixture_has_loop_and_false_links(self):
        t = parsers.parse_traceroute((FIXTURES / "ud-traceroute-n.txt").read_text())
        self.assertEqual(anomalies.loops(t), [(3, "10.0.4.2")])
        rep = anomalies.check_truth(t, self.truth)
        self.assertIn(("m", "m"), rep.false_links)
        self.assertIn(("b", "m"), rep.false_links)

    def test_paris_and_mda_fixtures_are_clean(self):
        p = parsers.parse_traceroute((FIXTURES / "ud-paris.txt").read_text(), "paris-traceroute", "paris")
        m = parsers.parse_mda((FIXTURES / "ud-mda.txt").read_text())
        for t in (p, m):
            self.assertEqual(anomalies.loops(t), [])
            self.assertEqual(anomalies.check_truth(t, self.truth).false_links, set())
        self.assertEqual(anomalies.check_truth(m, self.truth).nodes_seen,
                         {"lb", "a", "b", "c", "m", "dst"})

    def test_summary_table(self):
        t = parsers.parse_traceroute((FIXTURES / "ud-traceroute-n.txt").read_text())
        rows = anomalies.summarize([t], self.truth)
        self.assertEqual(rows[0]["loops %"], 100.0)
        self.assertEqual(rows[0]["routers (union)"], "4/5")  # this run never hit `a`
        self.assertIn("| traceroute/classic |", anomalies.to_markdown(rows))


if __name__ == "__main__":
    unittest.main()
