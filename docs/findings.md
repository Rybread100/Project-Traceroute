# Findings log

Reproduced in the lab with `make experiments RUNS=100`. Exact percentages move a few points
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

## Tool quirks found along the way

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
