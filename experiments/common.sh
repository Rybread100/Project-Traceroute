# Sourced by every experiment's run.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$ROOT/bin:$ROOT/.prefix/bin:$PATH"
EXP="$(basename "$(cd "$(dirname "${BASH_SOURCE[1]}")" && pwd)")"
# TRACELAB_RAW_DIR / TRACELAB_OUT_DIR redirect the output (the web server gives each run its own folder)
RAW="${TRACELAB_RAW_DIR:-$ROOT/data/raw/$EXP}"
OUT="${TRACELAB_OUT_DIR:-$ROOT/results/$EXP}"
RUNS="${RUNS:-100}"
mkdir -p "$RAW" "$OUT"

# campaign TOPOLOGY TOOLS [extra tracelab-campaign args...]
# Runs $RUNS rounds of every tool from host `src` to host `dst` in the lab.
campaign() {
  local topo="$1" tools="$2"; shift 2
  netlab run "$topo" -n src -- \
    tracelab campaign --tools "$tools" --runs "$RUNS" --out "$RAW/$topo.jsonl" "$@" dst
}

# report TOPOLOGY : anomaly table (stdout + results/<exp>/<topo>.md) and DOT graphs
report() {
  local topo="$1"
  echo; echo "## $EXP / $topo ($RUNS runs per tool)"; echo
  tracelab analyze "$RAW/$topo.jsonl" --topo "$topo" --md "$OUT/$topo.md"
  tracelab graph "$RAW/$topo.jsonl" --topo "$topo" > "$OUT/$topo.dot"
  if command -v dot >/dev/null; then dot -Tsvg "$OUT/$topo.dot" -o "$OUT/$topo.svg"; fi
}
