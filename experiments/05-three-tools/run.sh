#!/usr/bin/env bash
# Paris vs Dublin vs Yarrp on every lab network, under the team's comparison rules
# (max TTL 32, one probe per hop). Classic traceroute is the baseline that shows
# the anomalies; Paris MDA is the "find every path" reference.
# Networks run in parallel (each lab is its own namespace). Default 30 runs per tool.
RUNS="${RUNS:-30}"
source "$(dirname "$0")/../common.sh"
TOOLS=traceroute,paris-traceroute,paris-traceroute-mda,dublin,dublin-multi,yarrp-udp,yarrp-tcp,yarrp-icmp
TOPOS="line diamond unequal-diamond wide-diamond diamond-per-packet anonymous"
for topo in $TOPOS; do
  campaign "$topo" "$TOOLS" -m 32 -q 1 --quiet &
done
wait
for topo in $TOPOS; do report "$topo"; done
