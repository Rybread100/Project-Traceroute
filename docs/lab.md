# The lab (netlab)

`netlab` builds a virtual network out of Linux network namespaces and veth pairs,
inside an unprivileged user namespace (`unshare -Urnm`). You are uid 0 *inside* the
lab, so raw sockets, `tcpdump`, `ip` and `nft` all work, while the host is untouched.
The lab exists only as long as the command you started in it; there is nothing to clean up.

## Using it

```bash
bin/netlab list
bin/netlab show diamond                 # what would be built (add --json for ground truth, --commands for the ip/nft commands)
bin/netlab run diamond -n src -- traceroute dst     # run one command on node `src`
bin/netlab shell diamond                # interactive; you are in the lab root, not on a node
```

Inside a lab:

- `ns NODE CMD...` runs a command on a node, e.g. `ns src paris-traceroute -a mda dst`,
  `ns lb ip route`, `ns m tcpdump -ni any icmp`.
- Node names resolve: `dst`, `lb`, and per-interface names such as `m.a` (the interface of `m` facing `a`).
- `bin/` and `.prefix/bin/` are on `PATH`; `$NETLAB_MAP` points at the ground-truth JSON,
  which `tracelab trace` picks up automatically to label addresses and flag false links.
- Files written inside the lab belong to your normal user outside it.

Capturing packets while a tool runs:

```bash
bin/netlab run unequal-diamond -- sh -c '
  ns src tcpdump -ni any -w data/raw/capture.pcap udp or icmp & sleep 1
  ns src paris-traceroute -n dst; sleep 1; kill %1'
```

## Writing a topology

Topologies are TOML files in `lab/topologies/`:

```toml
name = "my-topo"
description = "one line shown by `netlab list`"

links = [
  ["src", "lb"],
  ["lb", "a"], ["lb", "b"],
  ["a", "dst"], ["b", "dst", { delay = "5ms", loss = "1%" }],   # optional netem settings
]

[nodes]
src = { kind = "host" }
lb  = { balance = "per-flow" }       # routers are the default kind
a   = {}
b   = { silent = true }              # never sends ICMP time-exceeded: shows up as "*"
dst = { kind = "host" }

# optional: force specific next hops (needed for paths of unequal length)
[[routes]]
node = "lb"
to = "dst"
via = ["a", "b"]
```

Rules the emulator follows:

- Link *i* (1-based, in file order) is the subnet `10.0.i.0/24`; the first node gets `.1`, the second `.2`.
- Routing is static shortest-path. Hosts never forward. A router with `balance` installs
  every equal-cost next hop; other routers use the first one, so paths are deterministic.
- `balance` modes:
  - `per-flow`: Linux ECMP hashing on the 5-tuple (`fib_multipath_hash_policy=1`).
  - `per-destination`: hashing on source and destination address only.
  - `per-packet`: each packet gets a random mark (nftables `numgen random`) and is policy-routed on it.
- Node options: `kind`, `balance`, `silent`, `icmp_ratelimit` (ms between ICMP errors; default 0 = unlimited),
  `nat` (see below).
- `nat = "NEIGHBOUR"` on a router makes it a home-router style NAT: NEIGHBOUR and everything
  behind it is the inside. Traffic from the inside leaving through another interface is
  masqueraded (nftables, Linux conntrack), and routers outside get **no route** to the inside
  subnets, as on the Internet. So a probe the NAT does not translate gets no answer.
  See `lab/topologies/nat.toml` and its control `nat-control.toml`.

## Fidelity limits (read before trusting a result)

- **ICMP probes and per-flow balancing.** Linux hashes ICMP on addresses only. Real routers
  often hash the first transport bytes, which for ICMP include the checksum; that is what
  breaks classic ICMP traceroute in the paper. In this lab ICMP probes always take one path,
  so `traceroute -I` looks better here than it would in the wild. Use UDP probing to study flow effects.
- **Hash seed.** Each lab instance gets a new ECMP hash seed, so which flow goes where
  changes between `netlab run` invocations. A campaign runs inside one instance.
- **Timing.** RTTs are microseconds on veth; use `delay`/`loss` on links if timing matters
  (needs the `sch_netem` kernel module to be loadable).
- **Scale.** At most 254 links; IPv4 only.
- **NAT.** The lab's NAT is Linux conntrack, which translates replies correctly, including
  the probe quoted inside ICMP errors, and leaves the IP ID alone. Real home routers vary
  (Dublin flags them by the IP ID they rewrite); a failure seen only on a real router may be
  that router's NAT, not the tool.
- **Yarrp timing.** Inside the lab tracelab runs `yarrp-lab`: 2 s final wait instead of 60 s,
  and a 200 ms pause so its listener is ready before the first probe (with ~50 µs RTTs the
  first replies otherwise arrive before the socket exists). Plain `yarrp` is unchanged.
