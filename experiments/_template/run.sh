#!/usr/bin/env bash
# One line: what question does this experiment answer?
source "$(dirname "$0")/../common.sh"
campaign line traceroute,paris-traceroute      # campaign TOPOLOGY TOOLS [tracelab campaign options]
report line
