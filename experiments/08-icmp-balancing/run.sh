#!/usr/bin/env bash
# Is load balancing only a problem for UDP traceroute? No: many routers hash the first
# 4 bytes of the transport header, which for ICMP are type, code and CHECKSUM. A probe
# whose ICMP checksum changes then changes flow, like a UDP probe whose port changes.
#   diamond            Linux ECMP: hashes UDP/TCP ports, but ICMP on addresses only (control)
#   diamond-transport  hashes the first 4 transport bytes, like many hardware routers
# Classic ICMP (sequence number changes -> checksum changes), Paris ICMP (libparistraceroute
# stores its probe tag in the ICMP checksum) and Yarrp ICMP (keeps the checksum constant
# per target) behave differently only on diamond-transport. Default 30 runs per tool.
RUNS="${RUNS:-30}"
source "$(dirname "$0")/../common.sh"
TOOLS=traceroute,traceroute-icmp,paris-traceroute,paris-traceroute-icmp,dublin,yarrp-udp,yarrp-icmp
TOPOS="diamond diamond-transport"
for topo in $TOPOS; do
  campaign "$topo" "$TOOLS" -m 32 -q 1 --quiet &
done
wait
for topo in $TOPOS; do report "$topo"; done
