#!/usr/bin/env bash
# The limit of Paris traceroute: per-packet load balancing ignores the flow id.
source "$(dirname "$0")/../common.sh"
campaign diamond-per-packet traceroute,paris-traceroute,tracelab-paris,tracelab-mda
report diamond-per-packet
