#!/usr/bin/env bash
# Which tools and probe protocols still work from behind a NAT (home router, WSL2)?
# `nat` and `nat-control` are the same network; only `nat` translates addresses.
RUNS="${RUNS:-20}"
source "$(dirname "$0")/../common.sh"
TOOLS=traceroute,paris-traceroute,paris-traceroute-tcp,paris-traceroute-icmp,dublin,yarrp-udp,yarrp-tcp,yarrp-icmp
for topo in nat nat-control; do
  campaign "$topo" "$TOOLS" -m 32 -q 1 --quiet &
done
wait
for topo in nat nat-control; do report "$topo"; done
