import json
import shutil
import subprocess
import unittest

from tests.helpers import ROOT
from tracelab import netlab


def routes(plan, node):
    owner = plan.addr_map()
    return {r.dst: [owner[nh] for nh in r.nexthops] for r in plan.nodes[node].routes}


class Planning(unittest.TestCase):
    def test_every_bundled_topology_plans(self):
        topos = sorted(netlab.TOPO_DIR.glob("*.toml"))
        self.assertGreaterEqual(len(topos), 5)
        for path in topos:
            plan = netlab.load_plan(path)
            self.assertTrue(netlab.commands(plan), path.name)

    def test_addressing(self):
        plan = netlab.load_plan("line")
        self.assertEqual(plan.addr_map()["10.0.1.1"], "src")
        self.assertEqual(plan.addr_map()["10.0.4.2"], "dst")
        self.assertEqual(routes(plan, "src"), {"default": ["r1"]})

    def test_override_forces_unequal_balancing(self):
        plan = netlab.load_plan("unequal-diamond")
        self.assertEqual(routes(plan, "lb")["10.0.7.0/24"], ["a", "b"])
        # return path and non-balancing routers stay single-path
        self.assertEqual(routes(plan, "m")["10.0.1.0/24"], ["a"])
        self.assertTrue(all(len(v) == 1 for v in routes(plan, "b").values()))

    def test_equal_cost_multipath_only_on_balancers(self):
        plan = netlab.load_plan("wide-diamond")
        self.assertEqual(routes(plan, "lb")["10.0.10.0/24"], ["w1", "w2", "w3", "w4"])
        self.assertEqual(routes(plan, "m")["10.0.1.0/24"], ["w1"])

    def test_hosts_do_not_transit(self):
        plan = netlab.build_plan({
            "name": "x", "links": [["r1", "h"], ["h", "r2"], ["r1", "r2"], ["r2", "r3"]],
            "nodes": {"r1": {}, "h": {"kind": "host"}, "r2": {}, "r3": {}},
        })
        self.assertEqual(routes(plan, "r1")["10.0.4.0/24"], ["r2"])

    def test_per_packet_uses_marks(self):
        cmds = [" ".join(c) for c in netlab.commands(netlab.load_plan("diamond-per-packet"))]
        self.assertTrue(any("numgen random mod 2 offset 100" in c for c in cmds))
        self.assertTrue(any("rule add fwmark 101 lookup 101" in c for c in cmds))

    def test_per_flow_transport_hashes_first_4_transport_bytes(self):
        # like hardware routers: for ICMP the hashed bytes are type, code and checksum
        cmds = [" ".join(c) for c in netlab.commands(netlab.load_plan("diamond-transport"))]
        rule = next(c for c in cmds if "jhash" in c)
        self.assertIn("jhash ip saddr . ip daddr . ip protocol . @th,0,32 mod 2 seed 0x", rule)
        self.assertTrue(rule.endswith("offset 100"))
        self.assertFalse(any("numgen" in c for c in cmds))

    def test_bad_specs_are_rejected(self):
        for spec in (
            {"name": "x", "nodes": {}},
            {"name": "x", "nodes": {"a": {}}, "links": [["a", "zz"]]},
            {"name": "x", "nodes": {"a": {"balance": "magic"}, "b": {}}, "links": [["a", "b"]]},
            {"name": "x", "nodes": {"a": {}, "b": {}}, "links": []},
        ):
            with self.assertRaises(netlab.TopologyError):
                netlab.build_plan(spec)


def lab_available() -> bool:
    if not shutil.which("unshare"):
        return False
    return subprocess.run(["unshare", "-Urnm", "true"], capture_output=True).returncode == 0


@unittest.skipUnless(lab_available(), "unprivileged user namespaces are not available")
class LiveLab(unittest.TestCase):
    """End to end: build real namespaces and run our probers in them."""

    def lab(self, topo, *cmd):
        res = subprocess.run([str(ROOT / "bin" / "netlab"), "run", topo, "-n", "src", "--", *cmd],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def trace(self, topo, tool):
        from tracelab.model import Trace
        out = self.lab(topo, "tracelab", "trace", "--json", "-t", tool, "dst")
        return Trace.from_dict(json.loads(out))

    def test_paris_follows_one_real_path(self):
        from tracelab import anomalies
        truth = netlab.load_plan("unequal-diamond").truth()
        t = self.trace("unequal-diamond", "tracelab-paris")
        self.assertTrue(all(len(t.addrs(ttl)) == 1 for ttl in t.ttls()))
        self.assertEqual(anomalies.loops(t), [])
        self.assertEqual(anomalies.check_truth(t, truth).false_links, set())
        self.assertEqual(t.addrs(max(t.ttls())), ["10.0.7.2"])

    def test_mda_finds_every_router_and_only_true_links(self):
        from tracelab import anomalies
        for topo in ("unequal-diamond", "wide-diamond"):
            plan = netlab.load_plan(topo)
            rep = anomalies.check_truth(self.trace(topo, "tracelab-mda"), plan.truth())
            self.assertEqual(rep.false_links, set(), topo)
            self.assertEqual(rep.nodes_seen, set(plan.nodes) - {"src"}, topo)

    def test_line_is_identical_for_all_algorithms(self):
        paths = {tool: [self.trace("line", tool).addrs(t) for t in range(1, 5)]
                 for tool in ("tracelab-classic", "tracelab-paris", "tracelab-mda")}
        expect = [["10.0.1.2"], ["10.0.2.2"], ["10.0.3.2"], ["10.0.4.2"]]
        self.assertEqual(paths, dict.fromkeys(paths, expect))


if __name__ == "__main__":
    unittest.main()
