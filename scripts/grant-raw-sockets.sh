#!/usr/bin/env bash
# Only needed for measurements on the REAL network (the lab needs no privileges).
# Gives the locally built paris-traceroute/paris-ping the CAP_NET_RAW capability
# so they can be run without sudo. Re-run after every `make build`.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for bin in paris-traceroute paris-ping; do
  sudo setcap cap_net_raw+ep "$ROOT/.prefix/bin/$bin"
  getcap "$ROOT/.prefix/bin/$bin"
done
echo "The tracelab-* probers are Python; on the real network run them with sudo:"
echo "  sudo $ROOT/bin/tracelab trace -t tracelab-mda example.org"
