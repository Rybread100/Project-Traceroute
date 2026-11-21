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
not Paris alone. Dublin flagged no NAT in 0/20 traces here: Linux NAT leaves the IP ID alone,
and Dublin's detection relies on the NAT changing it.

Even without NAT, Paris TCP and ICMP never record the destination (0/20 each): the
destination ignores flagless TCP, and Paris does not match its ICMP echo replies. Do not
use "reached the destination" to compare Paris TCP/ICMP with other tools.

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

## Open questions / next steps

- Topologies with several balancers at one hop, nested and meshed diamonds: where does hop-level MDA miss links that full MDA finds?
- Empirical failure rate of the stopping rule versus the α bound (lower α, many lab instances).
- Balancer classification (per-flow / per-packet / per-destination) in `tracelab-mda`.
- ICMP and TCP probing; a per-flow balancer model that hashes the ICMP checksum.
- Real-Internet campaigns and comparison of anomaly rates with the published ones.
