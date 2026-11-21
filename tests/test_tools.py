"""Dublin traceroute and Yarrp support, and NAT in the lab.

Fixtures were recorded in the lab on unequal-diamond (lb, then a | b-c, then m, dst):
10.0.1.2 lb, 10.0.2.2 a, 10.0.3.2 b, 10.0.5.2 c, 10.0.4.2 m, 10.0.7.2 dst.
"""

import json
import shutil
import subprocess
import unittest

from tests.helpers import FIXTURES, ROOT
from tests.test_netlab import lab_available, routes
from tracelab import anomalies, netlab, parsers

LB, A, B, C, M, DST = "10.0.1.2", "10.0.2.2", "10.0.3.2", "10.0.5.2", "10.0.4.2", "10.0.7.2"
TOP, BOTTOM = [LB, A, M, DST], [LB, B, C, M, DST]


class ParseDublin(unittest.TestCase):
    def test_four_flows_cover_both_branches(self):
        t = parsers.parse_dublin((FIXTURES / "ud-dublin-4paths.json").read_text(), ttls_per_flow=7)
        self.assertEqual(t.label, "dublin-traceroute/multipath")
        self.assertEqual(t.dst, DST)
        self.assertEqual(set(t.links), {(LB, B), (B, C), (C, M), (M, DST), (LB, A), (A, M)})
        self.assertEqual(t.meta["probes_sent"], 4 * 7)  # every flow probes TTL 1..7 (-T 7)
        self.assertEqual(t.meta["paths"], 4)
        # replies past the destination are dropped; one path per flow remains
        for flow in (33434, 33435, 33436, 33437):
            path = [p.addr for p in sorted(t.probes, key=lambda p: p.ttl) if p.flow == flow]
            self.assertIn(path, (TOP, BOTTOM))
        self.assertEqual(t.hop(5)[0].kind, "dest-unreach")
        self.assertEqual(t.hop(1)[0].kind, "time-exceeded")

    def test_multipath_branches_are_not_loops(self):
        t = parsers.parse_dublin((FIXTURES / "ud-dublin-4paths.json").read_text())
        self.assertEqual(anomalies.loops(t), [])  # m at hop 3 (top) and 4 (bottom)
        truth = netlab.load_plan("unequal-diamond").truth()
        self.assertEqual(anomalies.check_truth(t, truth).false_links, set())

    def test_single_flow_is_a_paris_trace(self):
        t = parsers.parse_dublin((FIXTURES / "anon-dublin.json").read_text())
        self.assertEqual(t.label, "dublin-traceroute/paris")
        self.assertEqual(t.links, [])
        self.assertEqual(t.meta["probes_sent"], 5)  # without ttls_per_flow: listed probes only
        t = parsers.parse_dublin((FIXTURES / "anon-dublin.json").read_text(), ttls_per_flow=6)
        self.assertEqual(t.meta["probes_sent"], 6)
        self.assertFalse(t.meta["nat_detected"])


class ParseYarrp(unittest.TestCase):
    def test_udp_trace_in_ttl_order(self):
        [t] = parsers.parse_yarrp((FIXTURES / "ud-yarrp-udp.yrp").read_text())
        self.assertEqual(t.label, "yarrp/udp")
        self.assertEqual([p.addr for p in t.probes], BOTTOM)  # replies arrive in random TTL order
        self.assertEqual(t.meta["probes_sent"], 8)
        self.assertEqual(t.meta["max_ttl"], 8)
        self.assertEqual(t.probes[-1].kind, "dest-unreach")

    def test_icmp_never_records_the_destination(self):
        [t] = parsers.parse_yarrp((FIXTURES / "ud-yarrp-icmp.yrp").read_text())
        self.assertEqual(t.label, "yarrp/icmp")
        self.assertEqual([p.addr for p in t.probes], TOP[:-1])

    def test_non_power_of_two_max_ttl_bug_is_filtered(self):
        # -m 7: three probes went to "0.0.0.0" (past the end of the target list)
        text = (FIXTURES / "ud-yarrp-udp-m7-bug.yrp").read_text()
        [t] = parsers.parse_yarrp(text)
        self.assertEqual(t.dst, DST)
        self.assertEqual(t.meta["bogus_replies"], 3)
        self.assertEqual([p.addr for p in t.probes], BOTTOM[:-1])  # dst never probed

    def test_missing_ttls_become_stars(self):
        text = "# Trace_Type: UDP\n# Max_TTL: 4\n1.2.3.4 1 2 11 0 3 9.9.9.3 10 1 2 3 4 5 0 1\n# Pkts: 4\n"
        [t] = parsers.parse_yarrp(text)
        self.assertEqual([(p.ttl, p.addr) for p in t.probes], [(1, None), (2, None), (3, "9.9.9.3")])


class NatPlanning(unittest.TestCase):
    def test_outside_has_no_route_to_the_inside(self):
        plan = netlab.load_plan("nat")  # src -1- gw -2- lb ...
        for node in ("lb", "a", "b", "m"):
            self.assertNotIn("10.0.1.0/24", routes(plan, node), node)  # inside: unreachable
        for node in ("a", "b", "m"):
            self.assertIn("10.0.2.0/24", routes(plan, node), node)  # the NAT's public side

    def test_masquerade_rule(self):
        cmds = [" ".join(c) for c in netlab.commands(netlab.load_plan("nat"))]
        self.assertTrue(any('oifname != src-1 ip saddr 10.0.1.0/24 masquerade' in c for c in cmds))

    def test_nat_must_name_a_neighbour(self):
        spec = {"name": "x", "nodes": {"h": {"kind": "host"}, "r": {"nat": "zz"}, "s": {}},
                "links": [["h", "r"], ["r", "s"]]}
        with self.assertRaises(netlab.TopologyError):
            netlab.build_plan(spec)


def tools_built() -> bool:
    return all(shutil.which(t, path=str(ROOT / ".prefix" / "bin"))
               for t in ("dublin-traceroute", "yarrp-lab", "paris-traceroute"))


@unittest.skipUnless(lab_available() and tools_built(),
                     "needs user namespaces and 'make build' (dublin, yarrp, paris)")
class LiveTools(unittest.TestCase):
    def trace(self, topo, tool, *extra):
        from tracelab.model import Trace
        res = subprocess.run([str(ROOT / "bin" / "netlab"), "run", topo, "-n", "src", "--",
                              "tracelab", "trace", "--json", "-t", tool, "-m", "32", *extra, "dst"],
                             capture_output=True, text=True, timeout=180)
        self.assertEqual(res.returncode, 0, res.stderr)
        return Trace.from_dict(json.loads(res.stdout))

    def test_dublin_and_yarrp_follow_one_real_path(self):
        truth = netlab.load_plan("unequal-diamond").truth()
        for tool in ("dublin", "yarrp-udp"):
            t = self.trace("unequal-diamond", tool)
            self.assertEqual(anomalies.loops(t), [], tool)
            self.assertEqual(anomalies.check_truth(t, truth).false_links, set(), tool)
            self.assertIn([p.addr for p in t.probes], (TOP, BOTTOM), tool)

    def test_paris_tcp_dies_behind_nat_but_yarrp_tcp_does_not(self):
        paris = self.trace("nat", "paris-traceroute-tcp", "-q", "1")
        self.assertEqual({p.addr for p in paris.probes if p.addr}, {"10.0.1.2"})  # only the NAT box
        yarrp = self.trace("nat", "yarrp-tcp")
        self.assertGreaterEqual(len({p.addr for p in yarrp.probes if p.addr}), 4)


if __name__ == "__main__":
    unittest.main()
