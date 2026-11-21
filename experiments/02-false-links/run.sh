#!/usr/bin/env bash
# False links and diamonds caused by per-flow load balancing over equal-length paths.
source "$(dirname "$0")/../common.sh"
campaign diamond traceroute,paris-traceroute,tracelab-classic,tracelab-paris
report diamond
