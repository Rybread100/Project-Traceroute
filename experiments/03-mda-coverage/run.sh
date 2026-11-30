#!/usr/bin/env bash
# How much of a multipath topology does each algorithm discover, and at what probe cost?
source "$(dirname "$0")/../common.sh"
TOOLS=tracelab-classic,tracelab-paris,tracelab-mda,paris-traceroute-mda
for topo in wide-diamond unequal-diamond diamond; do
  campaign "$topo" "$TOOLS"
  report "$topo"
done
