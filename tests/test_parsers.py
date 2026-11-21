import unittest

from tests.helpers import FIXTURES
from tracelab import parsers


class ParseTraceroute(unittest.TestCase):
    def test_numeric_output(self):
        t = parsers.parse_traceroute((FIXTURES / "ud-traceroute-n.txt").read_text())
        self.assertEqual(t.dst, "10.0.7.2")
        self.assertEqual(t.ttls(), [1, 2, 3, 4])
        self.assertEqual([len(t.hop(i)) for i in t.ttls()], [3, 3, 3, 3])
        self.assertEqual(t.addrs(3), ["10.0.4.2", "10.0.5.2"])
        self.assertEqual([p.addr for p in t.hop(4)], ["10.0.4.2", "10.0.7.2", "10.0.4.2"])
        self.assertAlmostEqual(t.hop(1)[0].rtt_ms, 0.056)

    def test_named_output_uses_parenthesised_address(self):
        t = parsers.parse_traceroute((FIXTURES / "ud-traceroute-names.txt").read_text())
        self.assertEqual(t.addrs(3), ["10.0.4.2", "10.0.5.2"])
        self.assertEqual(len(t.hop(4)), 3)

    def test_paris_output_and_stars(self):
        t = parsers.parse_traceroute((FIXTURES / "ud-paris.txt").read_text(), "paris-traceroute", "paris")
        self.assertEqual([t.addrs(i) for i in t.ttls()],
                         [["10.0.1.2"], ["10.0.2.2"], ["10.0.4.2"], ["10.0.7.2"]])
        t = parsers.parse_traceroute(" 1  10.0.0.1  0.1ms\n 2  * * *\n 3  10.0.0.3  1.5 ms *  2 ms\n")
        self.assertEqual([p.addr for p in t.hop(2)], [None, None, None])
        self.assertEqual([p.addr for p in t.hop(3)], ["10.0.0.3", None, "10.0.0.3"])


class ParseMda(unittest.TestCase):
    def test_lattice_links(self):
        t = parsers.parse_mda((FIXTURES / "ud-mda.txt").read_text())
        self.assertEqual(t.algorithm, "mda")
        self.assertEqual(
            set(t.links),
            {("10.0.1.2", "10.0.3.2"), ("10.0.1.2", "10.0.2.2"), ("10.0.3.2", "10.0.5.2"),
             ("10.0.5.2", "10.0.4.2"), ("10.0.4.2", "10.0.7.2"), ("10.0.2.2", "10.0.4.2")},
        )
        self.assertEqual(sorted(t.addrs(2)), ["10.0.2.2", "10.0.3.2"])

    def test_probe_count_comes_from_flow_tables(self):
        t = parsers.parse_mda((FIXTURES / "ud-mda.txt").read_text())
        # ttl1: flows 1-15, ttl2: 1-18, ttl3: 16 flows, ttl4: 16 flows
        self.assertEqual(t.meta["probes_sent"], 15 + 18 + 16 + 16)


if __name__ == "__main__":
    unittest.main()
