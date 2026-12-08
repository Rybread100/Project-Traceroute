"""netlab - a rootless network emulator for traceroute experiments.

A topology (TOML file) is turned into Linux network namespaces joined by veth
pairs, with static routes and optional load balancers. Everything lives inside
an unprivileged user namespace (``unshare -Urnm``), so:

* no sudo is needed, and raw sockets work inside the lab (we are uid 0 there);
* nothing touches the host network;
* the whole lab disappears when the command you ran in it exits.

Only the Python standard library is used so this runs with the system python3.
"""

from __future__ import annotations

import argparse
import json
import random
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOPO_DIR = REPO / "lab" / "topologies"
RUN_DIR = Path("/run/netlab")
BALANCE_MODES = ("per-flow", "per-destination", "per-packet", "per-flow-transport")
# per-flow-transport: hash on addresses, protocol and the first 4 bytes of the transport
# header, as many hardware routers do. For UDP/TCP those bytes are the two ports (same as
# per-flow); for ICMP they are type, code and CHECKSUM, so an ICMP probe whose checksum
# changes takes a new path (Linux's own ECMP hash ignores the ICMP checksum).
MARK_BASE = 100


class TopologyError(ValueError):
    pass


# --------------------------------------------------------------------------
# Plan: a pure description of what to build (no side effects, unit-testable)
# --------------------------------------------------------------------------


@dataclass
class Iface:
    name: str
    addr: str  # dotted quad, /24 implied
    peer: str  # node at the other end
    peer_addr: str
    link: int  # 1-based link index; subnet is 10.0.<link>.0/24
    opts: dict = field(default_factory=dict)

    @property
    def subnet(self) -> str:
        return f"10.0.{self.link}.0/24"


@dataclass
class Route:
    dst: str  # CIDR or "default"
    nexthops: list[str]  # gateway addresses; more than one => load balanced


@dataclass
class Node:
    name: str
    kind: str = "router"  # "router" | "host"
    balance: str | None = None  # one of BALANCE_MODES
    silent: bool = False  # never emit ICMP time-exceeded (anonymous router)
    icmp_ratelimit: int = 0  # ms between ICMP errors; 0 = unlimited
    nat: str | None = None  # masquerade traffic from this inside neighbour (home-router NAT)
    ifaces: list[Iface] = field(default_factory=list)
    routes: list[Route] = field(default_factory=list)


@dataclass
class Plan:
    name: str
    description: str
    nodes: dict[str, Node]
    links: list[tuple[str, str]]

    # -- ground truth helpers ------------------------------------------------
    def addr_map(self) -> dict[str, str]:
        return {i.addr: n.name for n in self.nodes.values() for i in n.ifaces}

    def truth(self) -> dict:
        """Ground truth consumed by ``tracelab analyze --topo``."""
        return {
            "name": self.name,
            "addr": self.addr_map(),
            "edges": [list(l) for l in self.links],
            "nodes": {
                n.name: {"kind": n.kind, "balance": n.balance, "silent": n.silent, "nat": n.nat}
                for n in self.nodes.values()
            },
        }

    def hosts_file(self) -> str:
        lines = ["127.0.0.1 localhost"]
        for n in self.nodes.values():
            for idx, i in enumerate(n.ifaces):
                names = [f"{n.name}.{i.peer}"]
                if idx == 0:
                    # bare node name resolves to the first interface; for
                    # single-homed hosts it is also the reverse-lookup name.
                    names = [n.name, *names] if len(n.ifaces) == 1 else [*names, n.name]
                lines.append(f"{i.addr} {' '.join(names)}")
        return "\n".join(lines) + "\n"


def find_topology(ref: str) -> Path:
    p = Path(ref)
    if p.is_file():
        return p
    cand = TOPO_DIR / f"{ref}.toml"
    if cand.is_file():
        return cand
    raise TopologyError(f"topology not found: {ref} (looked for {p} and {cand})")


def load_plan(ref: str | Path) -> Plan:
    path = find_topology(str(ref))
    with open(path, "rb") as fh:
        spec = tomllib.load(fh)
    spec.setdefault("name", path.stem)
    return build_plan(spec)


def build_plan(spec: dict) -> Plan:
    nodes: dict[str, Node] = {}
    for name, attrs in (spec.get("nodes") or {}).items():
        attrs = dict(attrs or {})
        node = Node(name=name, **attrs)
        if node.kind not in ("router", "host"):
            raise TopologyError(f"{name}: kind must be 'router' or 'host'")
        if node.balance is not None and node.balance not in BALANCE_MODES:
            raise TopologyError(f"{name}: balance must be one of {BALANCE_MODES}")
        if len(name) > 10 or not name.replace("-", "").replace("_", "").isalnum():
            raise TopologyError(f"{name}: node names must be <=10 alphanumeric chars")
        nodes[name] = node
    if not nodes:
        raise TopologyError("topology has no [nodes]")

    links: list[tuple[str, str]] = []
    raw_links = spec.get("links") or []
    if len(raw_links) > 254:
        raise TopologyError("at most 254 links are supported")
    for idx, raw in enumerate(raw_links, start=1):
        a, b, *rest = raw
        opts = rest[0] if rest else {}
        for n in (a, b):
            if n not in nodes:
                raise TopologyError(f"link {idx}: unknown node {n!r}")
        links.append((a, b))
        a_addr, b_addr = f"10.0.{idx}.1", f"10.0.{idx}.2"
        nodes[a].ifaces.append(Iface(f"{b}-{idx}", a_addr, b, b_addr, idx, opts))
        nodes[b].ifaces.append(Iface(f"{a}-{idx}", b_addr, a, a_addr, idx, opts))

    for n in nodes.values():
        if not n.ifaces:
            raise TopologyError(f"{n.name}: node has no links")
        if n.kind == "host" and n.balance:
            raise TopologyError(f"{n.name}: hosts cannot load-balance")

    hidden = _nat_hidden_subnets(nodes, links)

    overrides: dict[tuple[str, str], list[str]] = {}
    for r in spec.get("routes") or []:
        node, to, via = r["node"], r["to"], list(r["via"])
        if node not in nodes or to not in nodes:
            raise TopologyError(f"route override: unknown node in {r}")
        neigh = {i.peer for i in nodes[node].ifaces}
        for v in via:
            if v not in neigh:
                raise TopologyError(f"route override: {v} is not a neighbour of {node}")
        for i in nodes[to].ifaces:
            overrides[(node, i.subnet)] = via

    _compute_routes(nodes, links, overrides, hidden)
    return Plan(spec["name"], spec.get("description", "").strip(), nodes, links)


def _nat_hidden_subnets(nodes, links) -> dict[str, set[str]]:
    """Subnets behind a NAT router -> the nodes allowed to route to them.

    ``nat = "x"`` on router R makes neighbour x the inside: every node reachable
    from x without crossing R is inside, and so is every link between inside
    nodes (or between R and x). Outside nodes get no route to those subnets,
    like the Internet has no route to 192.168.0.0/16; R masquerades instead.
    """
    adj: dict[str, list[str]] = {n: [] for n in nodes}
    for a, b in links:
        adj[a].append(b)
        adj[b].append(a)
    hidden: dict[str, set[str]] = {}
    for r in nodes.values():
        if not r.nat:
            continue
        if r.kind != "router":
            raise TopologyError(f"{r.name}: only routers can do NAT")
        if r.nat not in adj[r.name]:
            raise TopologyError(f"{r.name}: nat = {r.nat!r} is not a neighbour")
        inside, todo = {r.nat}, [r.nat]
        while todo:
            x = todo.pop()
            for y in adj[x]:
                if y != r.name and y not in inside:
                    inside.add(y)
                    todo.append(y)
        for idx, (a, b) in enumerate(links, start=1):
            if {a, b} <= inside | {r.name} and {a, b} & inside:
                hidden[f"10.0.{idx}.0/24"] = inside | {r.name}
    return hidden


def _compute_routes(nodes, links, overrides, hidden=None) -> None:
    """Static shortest-path routing; hosts never forward.

    A router with ``balance`` set installs every equal-cost next hop; other
    routers pick the first one (in link order) so the topology is deterministic.
    Explicit ``[[routes]]`` overrides allow unequal-length load balancing.
    Subnets in ``hidden`` (behind a NAT) are routed only by the nodes listed.
    """
    hidden = hidden or {}
    adj: dict[str, list[str]] = {n: [] for n in nodes}
    for a, b in links:
        adj[a].append(b)
        adj[b].append(a)

    def gw(node: Node, peer: str) -> str:
        return next(i.peer_addr for i in node.ifaces if i.peer == peer)

    for idx, (u, v) in enumerate(links, start=1):
        subnet = f"10.0.{idx}.0/24"
        # BFS outward from the subnet; only routers relay.
        dist = {u: 0, v: 0}
        queue = deque(x for x in (u, v) if nodes[x].kind == "router")
        while queue:
            x = queue.popleft()
            for y in adj[x]:
                if y not in dist:
                    dist[y] = dist[x] + 1
                    if nodes[y].kind == "router":
                        queue.append(y)
        for name, node in nodes.items():
            if node.kind == "host" or name in (u, v):
                continue
            if subnet in hidden and name not in hidden[subnet]:
                continue
            if (name, subnet) in overrides:
                via = overrides[(name, subnet)]
            elif name in dist:
                via = [
                    p
                    for p in dict.fromkeys(adj[name])
                    if nodes[p].kind == "router" and dist.get(p, 1 << 30) == dist[name] - 1
                ]
                if not node.balance:
                    via = via[:1]
            else:
                via = []
            if via:
                node.routes.append(Route(subnet, [gw(node, p) for p in via]))

    for node in nodes.values():
        if node.kind == "host":
            node.routes.append(Route("default", [node.ifaces[0].peer_addr]))


# --------------------------------------------------------------------------
# Turning a plan into commands
# --------------------------------------------------------------------------


def commands(plan: Plan) -> list[list[str]]:
    """Every command needed to build the lab, in order."""
    cmds: list[list[str]] = []

    def ns(node: str, *argv: str) -> list[str]:
        return ["ip", "netns", "exec", node, *argv]

    for n in plan.nodes.values():
        cmds.append(["ip", "netns", "add", n.name])
        cmds.append(["ip", "-n", n.name, "link", "set", "lo", "up"])
        sysctls = [
            "net.ipv4.conf.all.rp_filter=0",
            "net.ipv4.conf.default.rp_filter=0",
            f"net.ipv4.icmp_ratelimit={n.icmp_ratelimit}",
            "net.ipv4.icmp_msgs_per_sec=100000",
            "net.ipv4.icmp_msgs_burst=100000",
            f"net.ipv4.ip_forward={1 if n.kind == 'router' else 0}",
        ]
        if n.balance:
            # 0 = hash on (src, dst); 1 = hash on the 5-tuple
            policy = 0 if n.balance == "per-destination" else 1
            sysctls.append(f"net.ipv4.fib_multipath_hash_policy={policy}")
        # -e: tolerate sysctls that this kernel does not expose per-namespace
        cmds.append(ns(n.name, "sysctl", "-qe", "-w", *sysctls))

    for idx, (a, b) in enumerate(plan.links, start=1):
        ia = next(i for i in plan.nodes[a].ifaces if i.link == idx)
        ib = next(i for i in plan.nodes[b].ifaces if i.link == idx)
        cmds.append(
            ["ip", "link", "add", ia.name, "netns", a, "type", "veth",
             "peer", "name", ib.name, "netns", b]
        )
        for node, i in ((a, ia), (b, ib)):
            cmds.append(["ip", "-n", node, "addr", "add", f"{i.addr}/24", "dev", i.name])
            cmds.append(["ip", "-n", node, "link", "set", i.name, "up"])
            cmds.append(ns(node, "sysctl", "-qe", "-w", f"net.ipv4.conf.{i.name}.rp_filter=0"))
            netem = [x for k in ("delay", "loss") if k in i.opts for x in (k, str(i.opts[k]))]
            if netem:
                cmds.append(["tc", "-n", node, "qdisc", "add", "dev", i.name,
                             "root", "netem", *netem])

    for n in plan.nodes.values():
        marked = n.balance in ("per-packet", "per-flow-transport")
        per_packet = [r for r in n.routes if len(r.nexthops) > 1] if marked else []
        for r in n.routes:
            argv = ["ip", "-n", n.name, "route", "add", r.dst]
            if len(r.nexthops) == 1:
                argv += ["via", r.nexthops[0]]
            else:
                for nh in r.nexthops:
                    argv += ["nexthop", "via", nh, "weight", "1"]
            cmds.append(argv)
        if per_packet:
            # Per-packet balancing: mark each forwarded packet with a random
            # number and policy-route on the mark, one table per next hop.
            cmds.append(ns(n.name, "nft", "add", "table", "ip", "netlab"))
            cmds.append(ns(n.name, "nft", "add", "chain", "ip", "netlab", "pre",
                           "{ type filter hook prerouting priority mangle ; }"))
            marks: dict[str, int] = {}
            for r in per_packet:
                for nh in r.nexthops:
                    marks.setdefault(nh, MARK_BASE + len(marks))
            for nh, mark in marks.items():
                cmds.append(["ip", "-n", n.name, "rule", "add", "fwmark", str(mark),
                             "lookup", str(mark)])
            for r in per_packet:
                ordered = sorted(r.nexthops, key=marks.__getitem__)
                first = marks[ordered[0]]
                contiguous = [marks[nh] for nh in ordered] == list(range(first, first + len(ordered)))
                if not contiguous:
                    raise TopologyError(
                        f"{n.name}: {n.balance} routes must share one next-hop set"
                    )
                if n.balance == "per-packet":
                    choose = ["numgen", "random", "mod", str(len(ordered))]
                else:  # a new hash seed per lab instance, like Linux's ECMP seed
                    choose = ["jhash", "ip", "saddr", ".", "ip", "daddr", ".", "ip", "protocol",
                              ".", "@th,0,32", "mod", str(len(ordered)), "seed", hex(random.getrandbits(32))]
                cmds.append(ns(n.name, "nft", "add", "rule", "ip", "netlab", "pre",
                               "ip", "daddr", r.dst, "meta", "mark", "set", *choose,
                               "offset", str(first)))
                for nh in ordered:
                    cmds.append(["ip", "-n", n.name, "route", "add", r.dst, "via", nh,
                                 "table", str(marks[nh])])
        if n.nat:
            # Source NAT like a home router: rewrite the source of everything
            # from the inside that leaves through another interface. conntrack
            # translates replies, including the packet quoted in ICMP errors.
            inside = next(i for i in n.ifaces if i.peer == n.nat)
            cmds.append(ns(n.name, "nft", "add", "table", "ip", "netlab_nat"))
            cmds.append(ns(n.name, "nft", "add", "chain", "ip", "netlab_nat", "post",
                           "{ type nat hook postrouting priority srcnat ; }"))
            cmds.append(ns(n.name, "nft", "add", "rule", "ip", "netlab_nat", "post",
                           "oifname", "!=", inside.name, "ip", "saddr", inside.subnet, "masquerade"))
        if n.silent:
            cmds.append(ns(n.name, "nft", "add", "table", "ip", "silent"))
            cmds.append(ns(n.name, "nft", "add", "chain", "ip", "silent", "out",
                           "{ type filter hook output priority 0 ; }"))
            cmds.append(ns(n.name, "nft", "add", "rule", "ip", "silent", "out",
                           "icmp", "type", "time-exceeded", "drop"))
    return cmds


# --------------------------------------------------------------------------
# Runtime
# --------------------------------------------------------------------------


def _sh(argv: list[str]) -> None:
    res = subprocess.run(argv, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(
            f"netlab: command failed ({res.returncode}): {shlex.join(argv)}\n"
            f"{res.stderr.strip()}"
        )


def _build(plan: Plan) -> None:
    """Runs as uid 0 inside the user+net+mount namespace."""
    _sh(["mount", "-t", "tmpfs", "tmpfs", "/run"])
    (RUN_DIR / "bin").mkdir(parents=True)
    for argv in commands(plan):
        _sh(argv)
    (RUN_DIR / "map.json").write_text(json.dumps(plan.truth(), indent=1))
    (RUN_DIR / "hosts").write_text(plan.hosts_file())
    _sh(["mount", "--bind", str(RUN_DIR / "hosts"), "/etc/hosts"])
    helper = RUN_DIR / "bin" / "ns"
    helper.write_text('#!/bin/sh\n# usage: ns NODE CMD...\nn="$1"; shift\nexec ip netns exec "$n" "$@"\n')
    helper.chmod(0o755)


def _inside(args) -> int:
    plan = load_plan(args.topology)
    if args.node and args.node not in plan.nodes:
        raise SystemExit(f"netlab: no node {args.node!r} in {plan.name}")
    _build(plan)
    env = dict(os.environ)
    extra = [str(RUN_DIR / "bin"), str(REPO / "bin"), str(REPO / ".prefix" / "bin")]
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    env["NETLAB_TOPO"] = plan.name
    env["NETLAB_MAP"] = str(RUN_DIR / "map.json")
    env["NETLAB_NODE"] = args.node or ""
    cmd = list(args.cmd)
    if not cmd:
        where = args.node or "lab root"
        print(f"netlab: {plan.name} is up ({len(plan.nodes)} nodes). You are in: {where}.")
        print("netlab: 'ns NODE CMD...' runs a command on a node; exit to tear down.")
        env["PS1"] = f"[netlab:{plan.name}{':' + args.node if args.node else ''}] \\w # "
        cmd = [os.environ.get("SHELL", "/bin/bash"), "--norc", "--noprofile"]
    if args.node:
        cmd = ["ip", "netns", "exec", args.node, *cmd]
    return subprocess.run(cmd, env=env).returncode


def _enter(args) -> int:
    if not shutil.which("unshare"):
        raise SystemExit("netlab: 'unshare' (util-linux) is required")
    load_plan(args.topology)  # fail early, outside the namespace, on bad specs
    inner = [sys.executable, "-m", "tracelab.netlab", "--inside", args.command, args.topology]
    if args.node:
        inner += ["--node", args.node]
    inner += ["--", *args.cmd]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO / "src")] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    os.execvpe("unshare", ["unshare", "-Urnm", "--kill-child", *inner], env)


def _show(args) -> int:
    plan = load_plan(args.topology)
    if args.json:
        print(json.dumps(plan.truth(), indent=1))
        return 0
    if args.commands:
        for argv in commands(plan):
            print(shlex.join(argv))
        return 0
    print(f"{plan.name}: {plan.description}")
    for n in plan.nodes.values():
        tags = [n.kind] + ([f"balance={n.balance}"] if n.balance else [])
        tags += ["silent"] if n.silent else []
        tags += [f"NAT for {n.nat}"] if n.nat else []
        print(f"\n{n.name}  ({', '.join(tags)})")
        for i in n.ifaces:
            print(f"    {i.addr:<12} -> {i.peer} ({i.peer_addr})")
        rev = plan.addr_map()
        for r in n.routes:
            if len(r.nexthops) > 1 or r.dst == "default":
                via = ", ".join(f"{rev[nh]}" for nh in r.nexthops)
                print(f"    route {r.dst:<14} via {via}")
    return 0


def _list(_args) -> int:
    for path in sorted(TOPO_DIR.glob("*.toml")):
        plan = load_plan(path)
        first = plan.description.splitlines()[0] if plan.description else ""
        print(f"{plan.name:<22} {len(plan.nodes):>2} nodes  {first}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="netlab", description=__doc__.split("\n\n")[0])
    ap.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="list bundled topologies").set_defaults(fn=_list)

    p = sub.add_parser("show", help="describe a topology without building it")
    p.add_argument("topology")
    p.add_argument("--json", action="store_true", help="ground-truth JSON")
    p.add_argument("--commands", action="store_true", help="print the build commands")
    p.set_defaults(fn=_show)

    for name, hlp in (("run", "build the lab, run CMD in it, tear down"),
                      ("shell", "build the lab and open an interactive shell")):
        p = sub.add_parser(name, help=hlp)
        p.add_argument("topology", help="name in lab/topologies or path to a .toml")
        p.add_argument("-n", "--node", help="run on this node instead of the lab root")
        p.epilog = "Everything after '--' is the command to run."
        p.set_defaults(fn=None)

    # Split at the first "--" ourselves: argparse.REMAINDER would also swallow
    # options such as --node that come after the topology name.
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, cmd = argv[:cut], argv[cut + 1:]
    args = ap.parse_args(argv)
    args.cmd = cmd
    try:
        if args.fn is not None:
            return args.fn(args)
        if args.command == "run" and not args.cmd:
            ap.error("run needs a command: netlab run TOPO [-n NODE] -- CMD...")
        if args.command == "shell":
            args.cmd = []
        return _inside(args) if args.inside else _enter(args)
    except TopologyError as exc:
        raise SystemExit(f"netlab: {exc}")


if __name__ == "__main__":
    sys.exit(main())
