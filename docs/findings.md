# Findings log

Experiments 01-04 reproduced in the lab with `make experiments RUNS=100`; 05-06 (Paris vs
Dublin vs Yarrp, NAT) with their defaults of 30 and 20 runs. Exact percentages move a few points
between runs (new ECMP hash seed per lab instance); current tables are in `results/`.

## 01 Loops (unequal-diamond)

Per-flow balancer over a 1-router branch and a 2-router branch.

- Classic (`traceroute`, `tracelab-classic`): a loop in roughly 80% of traces, a false link in 98%.
- Paris (`paris-traceroute`, `tracelab-paris`): 0% loops, 0% false links.
- Control (`line`, no balancer): no anomalies from any tool.

Matches the central claim of Augustin et al. (IMC 2006): the loops are measurement artefacts
of varying the flow identifier.

## 02 False links (diamond)

Per-flow balancer over two equal 2-router branches.

- Classic: diamonds in over 90% of traces, false links (`a1-b2`, `b1-a2`) in 85-95%.
- Paris: none, but each trace sees only 4 of the 6 routers (one branch).

## 03 MDA coverage (wide-diamond, unequal-diamond, diamond)

- Both MDA implementations find every router and link in every run, with zero false links.
- Cost: 55-110 probes per trace versus 12-15 for a single-path trace.
- On the 4-way balancer `tracelab-mda` used 84 probes and upstream MDA 107.
  The difference is expected (hop-level versus per-node stopping rule) but not yet analysed.

## 04 Per-packet balancing (diamond-per-packet)

- Paris no longer helps: about half of Paris traces contain a false link.
- MDA reports false links in every trace, because flow-based link inference assumes per-flow behaviour.
  Neither of our tools classifies the balancer type yet; the full MDA does this by repeating one flow id.

## 05 Three tools: Paris vs Dublin vs Yarrp (all six networks)

30 traces per tool per network, team rules: max TTL 32, one probe per hop (`-m 32 -q 1`).
Tables in `results/05-three-tools/`. Dublin = `--npaths=1` unless "multi" (20 flows).

**Accuracy.** On every per-flow network, Paris, Dublin and Yarrp (UDP, TCP_ACK and ICMP)
had **0% loops and 0% false links**. Classic traceroute, run the same way, implied a false
link in 57% (diamond), 73% (unequal-diamond) and 60% (anonymous) of traces. All three tools
keep the flow identifier constant for a target; Yarrp does so even though it sends TTLs in
random order, so the random order does not cost it accuracy.

**Per-packet balancing** (`diamond-per-packet`) defeats every tool: false links in 33-63% of
single-flow traces and in 100% of MDA and Dublin-multi traces. No flow identifier helps there.

**Coverage per trace.** A single-flow tool sees one branch per trace (it covers every router
only across runs, because campaigns change the flow each run). To see all branches in one
trace you need many flows: Paris MDA (6/6 routers on wide-diamond) or Dublin with 20 flows
(5.87/6). Yarrp ICMP stayed on one branch in every run, but that is the lab: Linux hashes
ICMP on addresses only (see docs/lab.md). It says nothing about Yarrp itself.

**Probe cost per trace:**

| Tool | probes/trace | why |
|---|---|---|
| Paris, classic | 4-5 | one probe per hop, stops at the destination |
| Dublin (1 flow), Yarrp | 32 | every TTL 1-32, always: neither stops at the destination |
| Paris MDA | 32-105 | grows with the number of branches |
| Dublin (20 flows) | 640 | 20 flows x 32 TTLs |

So on short paths Yarrp is *not* cheaper per target. Its speed comes from never waiting
for replies and from interleaving many targets. The lab's seconds per trace do not measure
that: Dublin's ~2 s and yarrp-lab's ~2.2 s are fixed waits. **Speed has to be measured on
many targets, as in the paper.**

## 06 NAT: which tools work from behind a NAT

20 traces per tool, `nat` (source behind a masquerading router, outside has no route back)
vs `nat-control` (same network, no NAT). Tables in `results/06-nat/`.

| Tool | routers/trace behind NAT | without NAT |
|---|---|---|
| **Paris, TCP probes** | **1.0 (only the NAT box)** | 4.0 |
| Paris UDP, Paris ICMP, classic, Dublin, Yarrp UDP/TCP_ACK/ICMP | 3.95-4.0 | 4.0 |

**Why Paris TCP fails:** its TCP probes carry **no TCP flags** (not SYN, not ACK).
Linux connection tracking marks them `invalid`, so the NAT never translates them. They
leave with the private source address, and routers beyond the NAT have no route to it.
Shown with nftables counters on the NAT router: 3 of 3 Paris probes `ct state invalid`,
all arriving at `lb` with source 10.0.1.x; Yarrp's TCP_ACK probes are `ct state new` and
get translated. This explains Ryan's "Paris records about 1 interface per target" (CLAUDE.md)
for TCP. The mechanism is the missing flags, not the checksum being rewritten.

Not reproduced: Ryan also saw Paris **ICMP** fail on his laptop. Through the lab's Linux NAT,
Paris ICMP finds every router. So that failure is probably his home router's or WSL2's NAT,
not Paris alone. Dublin flagged no NAT in 0/20 traces here: its `nat_id` is the quoted UDP
checksum minus the sent one (`hop.cc`), and Linux conntrack translates the packet quoted inside
ICMP errors back to its original form, checksum included, so the difference is zero.

Even without NAT, Paris TCP and ICMP never record the destination (0/20 each): the
destination ignores flagless TCP, and Paris does not match its ICMP echo replies. Do not
use "reached the destination" to compare Paris TCP/ICMP with other tools.

## 07 Evaluation framework: 12 metrics over 43 targets

The team's framework (topology discovery, efficiency, coverage and depth, repeatability) on
lab network `internet-sim` (generated by `scripts/gen-internet-sim.py`). It has 21 routers,
RTTs of 20-60 ms, per-flow and per-packet balancers and a silent router. The 43 targets are
36 live hosts, 5 dead addresses and 2 unroutable ones. Each tool did 3 runs, UDP, max TTL 32.
Full tables and graphs: `results/07-evaluation/report.md`.

| Metric | Paris | Dublin | Yarrp |
|---|---|---|---|
| Unique interfaces / edges | 22 / 26 | 22 / 25.7 | 22 / 25 |
| Runtime (s) | 57.9 | 45.6 | 4.9 (stock Yarrp: ~63) |
| Probes sent | 370 | 1,376 | 1,376 |
| Interfaces per 1,000 probes | 59.5 | 16.0 | 16.0 |
| Target coverage / destination reached | 100% / 83.7% | 100% / 83.7% | 100% / 83.7% |
| Edge repeatability (Jaccard) | 0.89 | 0.96 | 1.00 |
| False edges (lab truth) | 0.7 per run | 0 | 0 |

What it shows:

- **All three find the same topology.** Each found 22 interfaces on 20 of 21 routers; the
  21st is built to stay silent. They differ in cost and time, not in what they find.
- **Paris is the most probe-efficient** (3.7x fewer probes), because it stops at each
  destination; Dublin and Yarrp always send all 32 TTLs.
- **Yarrp is the fastest, but only because the lab build waits 2 s at the end.** Probing
  took 2.75 s; stock Yarrp adds a fixed 60 s, which makes it the slowest on 43 targets. The
  speed advantage the paper reports needs thousands of targets to show.
- **Paris's runtime is half spent on 2 unroutable targets** (14.6 s each). It does not stop on
  "network unreachable", keeps probing to TTL 32, and waits out the replies the router
  rate-limits. Live hosts took 0.34 s each, dead addresses 3.3 s each. Real target lists
  contain unroutable addresses, so this matters on the Internet too.
- **Dublin's runtime is its fixed ~2 s wait per target** (43 targets / 2 workers).
- **Paths changed between runs for about 10% of targets in every tool.** Those are the targets
  behind the per-packet balancer, so the change is real, not tool noise. Yarrp's edge set was
  identical across runs; Paris's was not, partly because of the false edges below.
- **Paris produced 2 false edges in 1 of 3 runs**, both on the dead address behind agg2
  (it showed agg1 at hop 7, where d3 belongs). agg1 is the router that answers *late* for
  the previous target, a dead address behind it, so a stray late reply is a likely
  explanation. It did not happen again in 3 direct retries, so the cause is **not confirmed**.

### Running Paris in parallel corrupts its traces

Two `paris-traceroute` processes running at the same time on one host take each other's
replies. Each trace then contains the other target's routers, and one even listed the other
target as a hop. Different `-s` source ports do not prevent it (tested 3 times each way).
Dublin with a unique `--sport` per target was clean in parallel. **If run_paris.py uses more
than one worker, its Paris data is likely contaminated: run Paris one target at a time.**
The evaluator does this; that is part of why Paris is slower here.

## Yarrp issues that also affect real-Internet runs

1. **Max TTL must be a power of two** (8, 16, 32). Yarrp v0.8 decodes its probe permutation
   with floor(log2(maxttl)) bits (`iplist.cpp`), so with `-m 30` it never probes TTLs 16-30
   and sends about half its probes to whatever lies past the end of the target list (seen as
   `0.0.0.0`). Measured: `-m 30` put 42 of 90 probes on `0.0.0.0`; 8/16/32 put none. The team
   uses `-m 32`, which is safe. tracelab rounds up automatically.
2. **Startup race:** probing starts before the listener thread opens its socket
   (`listener.cpp`), so replies to the first probe or two can be lost. Negligible on the
   Internet (ms RTTs); in the lab it lost about 1 hop per trace until `yarrp-lab` added a
   200 ms pause.
3. **60 s final wait** after the last probe (`SHUTDOWN_WAIT`): every run takes at least a
   minute, whatever its size. Remember this when timing small runs.
4. **One instance per user**: a lock in `~/.yarrp/lock.<instance>`. Parallel runs need
   different `-E` instances (or different HOME).
5. ICMP and TCP modes **never record the destination** (echo replies and RSTs are not
   written); only UDP records it.

## Tool quirks found along the way

- **Upstream Paris MDA invents a link next to a silent router.** On `anonymous` (router `a`
  never answers) its own `Lattice:` output says `b -> m`, a link that does not exist, in
  30/30 traces: the router after the star is attached to the wrong predecessor.
- **Dublin traceroute 0.4.2**: its `trace.json` stops listing a flow at the destination, but
  it sends every TTL up to `--max-ttl` on every flow, so probe counts must come from the
  settings (tracelab does this). It missed the TTL-1 reply in 2 of 90 single-flow traces
  (not investigated; possibly a startup race like Yarrp's). Its reported RTTs grow with each
  flow sent, so do not use them as latency.

- **`paris-traceroute` text output prints one address per hop**: the address of the first reply,
  even when the other probes of that hop were answered by a different router (`traceroute.c`,
  `TRACEROUTE_PROBE_REPLY` handler). In experiment 04 it therefore shows 0% diamonds where
  `tracelab-paris`, sending equivalent probes, shows 96%. Use `tracelab-paris` or a packet
  capture when per-probe addresses matter.
- **Upstream does not compile with GCC 15** because of `-Werror`; `scripts/build-libparistraceroute.sh`
  builds with `-Wno-error`.
- **Upstream MDA progress lines can omit a sibling link** that the final `Lattice:` section contains;
  `parsers.parse_mda` takes links from the lattice.

## 08 ICMP and load balancing (diamond vs diamond-transport)

Question: is load balancing only a problem for UDP traceroute? No. Many routers hash the first
4 bytes of the transport header; for ICMP those are type, code and checksum. netlab's new balance
mode `per-flow-transport` does that (nftables `jhash ... . @th,0,32`); Linux's own ECMP hash
ignores the ICMP checksum, which made ICMP look safe in experiments 01-06. 30 traces per tool:

| Tool | false links, diamond (Linux hash) | false links, diamond-transport |
|---|---|---|
| classic UDP / classic ICMP | 53% / 0% | 43% / 40% |
| Paris UDP / Paris ICMP | 0% / 0% | 0% / **100%** |
| Dublin, Yarrp UDP, Yarrp ICMP | 0% | 0% |

- libparistraceroute stores its probe tag IN the transport checksum (`network_tag_probe`,
  network.c) for every protocol. Fine for UDP/TCP (ports are hashed, not the checksum); for ICMP
  every probe is a new flow. Its tags count 1, 2, 3..., so the same false link appears in every trace.
  The original 2006 Paris traceroute kept the ICMP checksum constant instead.
- Yarrp sets the ICMP checksum to cksum(target address) and crafts the payload (trace4.cpp), so ICMP
  Yarrp stays on one path. Use Paris in UDP mode.

## 09 Real network (this computer: public address, no NAT)

Targets: gateway, 5 public DNS resolvers, 2 websites; 20 ms between probes.
- UDP vs ICMP (one trace each, 3 probes per hop): classic UDP traceroute had hops answering from
  2+ addresses inside one trace on 7 of 8 targets (17 hops; 12 of them inside the local network, at
  hops 2 and 4: the campus routers balance per flow). Classic ICMP, Paris UDP and Paris ICMP: 0.
  So these routers hash UDP ports but not the ICMP checksum; ICMP being safe here is luck, not design.
- 12-metric evaluation (3 runs): Dublin 22.7 and Yarrp 22.0 interfaces, Paris 14.7. Paris gives up
  after 3 consecutive silent hops (`-M`, default 3, traceroute.c) and hops 7-9 here ignore UDP probes;
  Dublin and Yarrp send every TTL and get past them. Run Paris with `-M 32` for a fair comparison.
  Yarrp needs root (checkRoot() in util.cpp), not just cap_net_raw; its runtime (65 s) is its 60 s wait.
- Results are in results/09-real-network/ (not committed: they contain this network's addresses).

## Open questions / next steps

- Topologies with several balancers at one hop, nested and meshed diamonds: where does hop-level MDA miss links that full MDA finds?
- Empirical failure rate of the stopping rule versus the α bound (lower α, many lab instances).
- Balancer classification (per-flow / per-packet / per-destination) in `tracelab-mda`.
- ICMP and TCP probing; a per-flow balancer model that hashes the ICMP checksum.
- Real-Internet campaigns and comparison of anomaly rates with the published ones.
