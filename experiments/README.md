# Experiments

Each directory holds one `run.sh` that runs a measurement campaign in the lab and writes

- raw traces to `data/raw/<experiment>/<topology>.jsonl` (one JSON trace per line),
- a summary table to `results/<experiment>/<topology>.md`,
- a Graphviz graph of all inferred links to `results/<experiment>/<topology>.dot`
  (false links dashed red; rendered to SVG when `dot` is installed).

```bash
make exp-01                 # or: RUNS=500 experiments/01-loops/run.sh
make experiments RUNS=200
```

| # | Question | Topologies |
|---|---|---|
| 01-loops | Do loops come from the flow identifier changing? | unequal-diamond, line (control) |
| 02-false-links | False links and diamonds with equal-length branches | diamond |
| 03-mda-coverage | How much does each algorithm discover, at what probe cost? | wide-diamond, unequal-diamond, diamond |
| 04-per-packet | Where Paris traceroute stops helping | diamond-per-packet |
| 05-three-tools | Paris vs Dublin vs Yarrp: accuracy, coverage, probe cost (max TTL 32, 1 probe/hop) | all six above, in parallel |
| 06-nat | Which tools and protocols work from behind a NAT? | nat, nat-control |

| 07-evaluation | The team's evaluation framework: 12 metrics in 4 categories, plus accuracy, with graphs | internet-sim (43 targets) |
| 08-icmp-balancing | Is load balancing only a UDP problem? ICMP through a balancer that hashes the ICMP checksum | diamond, diamond-transport |
| 09-real-network | The real network from this computer: UDP vs ICMP splits, and the 12 metrics (needs raw sockets / sudo) | real targets (targets.txt) |

05 and 06 default to 30 and 20 runs per tool (Dublin and Yarrp take about 2 s per trace).
07 ignores `RUNS` and does `EVAL_RUNS` runs (default 3, the team's rule) over the whole target
list; its report is `results/07-evaluation/report.md`. The same evaluator works on a real host
(`sudo bin/tracelab evaluate run targets.txt --out DIR`, then `tracelab evaluate report DIR --out ...`).

New experiment: copy `_template/` to `NN-name/`, edit `run.sh`. `common.sh` provides
`campaign TOPOLOGY TOOLS [options]` and `report TOPOLOGY`; extra options go to
`tracelab campaign` (`--seed`, `-q`, `--alpha`, `--no-vary-flow`, ...).
Record what you learn in `docs/findings.md`.
