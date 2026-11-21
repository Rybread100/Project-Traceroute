#!/usr/bin/env bash
# Show, probe by probe, which UDP ports classic and Paris probing use and which
# router answered, so the effect of the flow identifier is visible.
# Uses our own probers (src/tracelab/probing.py): destination port = 33457 + flow id.
# usage: scripts/show-probes.sh [TOPOLOGY]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOPO="${1:-unequal-diamond}"
export PATH="$ROOT/bin:$ROOT/.prefix/bin:$PATH"

exec netlab run "$TOPO" -n src -- python3 -c '
import json, os, subprocess

names = json.load(open(os.environ["NETLAB_MAP"]))["addr"]
SPORT, BASE_DPORT = 33456, 33457          # Prober defaults in probing.py

def show(tool, title):
    out = subprocess.run(["tracelab", "trace", "-t", tool, "--json", "dst"],
                         capture_output=True, text=True, check=True).stdout
    print(f"== {title} ==")
    print("  hop  probe  src port > dst port   answered by")
    count = {}
    for p in json.loads(out)["probes"]:
        ttl, flow = p["ttl"], p["flow"]
        n = count[ttl] = count.get(ttl, 0) + 1
        addr = p.get("addr")
        who = f"{names.get(addr, addr)} ({addr})" if addr else "* (no reply)"
        print(f"  {ttl:>3}  {n:>5}  {SPORT:>8} > {BASE_DPORT + flow:<8}   {who}")
    print()

print("Each line is one probe. The ports are what a per-flow load balancer hashes.\n")
show("tracelab-classic", "classic: a new destination port for every probe")
show("tracelab-paris", "Paris: the same ports for the whole trace")
print("Classic: the port changes, so the load balancer may switch branch between probes,")
print("and one hop can be answered by routers from different paths.")
print("Paris: the ports never change, so every probe follows one path.")
'
