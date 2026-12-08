#!/usr/bin/env bash
# Experiment 09: the REAL network from this computer (not the lab). Low rate, public targets.
#
#   experiments/09-real-network/run.sh balance        no sudo (Paris/Dublin need cap_net_raw:
#                                                     scripts/grant-raw-sockets.sh)
#       UDP vs ICMP flow stability: classic and Paris traceroute, UDP and ICMP, one trace
#       each with 3 probes per hop. A hop that answers from 2+ addresses inside ONE trace
#       means the probes of that trace were split by a load balancer.
#
#   sudo experiments/09-real-network/run.sh evaluate
#       The 12-metric evaluation: Paris, Dublin, Yarrp, 3 runs, max TTL 32, 20 ms between
#       probes. Needs sudo because Yarrp refuses to run as anyone but root.
#
# Raw data: data/raw/09-real-network/ (not committed). Tables: results/09-real-network/
# (also not committed: they contain this network's addresses; see .gitignore).
set -euo pipefail
source "$(dirname "$0")/../common.sh"
TARGETS="$ROOT/experiments/09-real-network/targets.txt"
owner() { [ -n "${SUDO_USER:-}" ] && chown -R "$SUDO_USER:" "$RAW" "$OUT" || true; }

case "${1:-}" in
balance)
  rm -f "$RAW/balance.jsonl"
  grep -v '^\s*#' "$TARGETS" | awk '{print $1}' | grep . | while read -r target; do
    for tool in traceroute traceroute-icmp paris-traceroute paris-traceroute-icmp; do
      echo "balance: $tool -> $target"
      tracelab campaign --tools "$tool" --runs 1 -q 3 -m 32 --gap 20 --quiet --append \
        --out "$RAW/balance.jsonl" "$target" || echo "  ($tool failed on $target)"
    done
  done
  tracelab analyze "$RAW/balance.jsonl" --md "$OUT/balance.md"
  ;;
evaluate)
  [ "$(id -u)" = 0 ] || { echo "run with: sudo $0 evaluate" >&2; exit 1; }
  rm -f "$RAW"/eval/*-run*.json "$RAW"/eval/*-run*.jsonl
  tracelab evaluate run "$TARGETS" --out "$RAW/eval" --runs 3 --gap 20
  tracelab evaluate report "$RAW/eval" --out "$OUT/eval"
  owner
  ;;
*)
  echo "Say which part to run, for example:" >&2
  echo "  $0 balance                (no sudo)" >&2
  echo "  sudo $0 evaluate          (Yarrp needs root)" >&2
  exit 1 ;;
esac
