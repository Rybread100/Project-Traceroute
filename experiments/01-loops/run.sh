#!/usr/bin/env bash
# Loops caused by per-flow load balancing over paths of unequal length.
source "$(dirname "$0")/../common.sh"
ALL=traceroute,paris-traceroute,tracelab-classic,tracelab-paris
campaign unequal-diamond "$ALL"
report unequal-diamond
campaign line "$ALL"        # control: no load balancer, nobody should see anomalies
report line
