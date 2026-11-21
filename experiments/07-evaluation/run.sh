#!/usr/bin/env bash
# The team's evaluation framework (12 metrics in 4 categories) for Paris, Dublin and
# Yarrp over many targets: lab network internet-sim, targets.txt (36 hosts, 5 dead,
# 2 unroutable), EVAL_RUNS runs per tool (default 3, the team's rule) in one lab instance.
# (It ignores RUNS, so `make experiments RUNS=100` does not turn this into 100 sweeps.)
# Writes results/07-evaluation/report.md, metrics.json and SVG graphs.
source "$(dirname "$0")/../common.sh"
RUNS="${EVAL_RUNS:-3}"
rm -f "$RAW"/*-run*.json "$RAW"/*-run*.jsonl
netlab run internet-sim -n src -- \
  tracelab evaluate run "$ROOT/experiments/07-evaluation/targets.txt" --out "$RAW" --runs "$RUNS"
tracelab evaluate report "$RAW" --out "$OUT" --topo internet-sim
