#!/usr/bin/env bash
# Only needed for measurements on the REAL network (the lab needs no privileges).
# Gives the locally built paris-traceroute, paris-ping, dublin-traceroute and yarrp
# the CAP_NET_RAW capability so they can be run without sudo. Re-run after every
# `make build`. (yarrp-lab is for the lab only and is left alone.)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for bin in paris-traceroute paris-ping dublin-traceroute yarrp; do
  [ -x "$ROOT/.prefix/bin/$bin" ] || { echo "skip $bin (not built)"; continue; }
  sudo setcap cap_net_raw+ep "$ROOT/.prefix/bin/$bin"
  getcap "$ROOT/.prefix/bin/$bin"
done
echo "The tracelab-* probers are Python; on the real network run them with sudo:"
echo "  sudo $ROOT/bin/tracelab trace -t tracelab-mda example.org"
