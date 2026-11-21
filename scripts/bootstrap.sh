#!/usr/bin/env bash
# One-time setup of a fresh clone. Safe to re-run.
#   scripts/bootstrap.sh          check tools, build Paris, Dublin and Yarrp, run tests
#   scripts/bootstrap.sh --apt    also install missing system packages (uses sudo)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# command -> Debian/Ubuntu package
REQUIRED="git:git gcc:build-essential make:build-essential autoreconf:autoconf automake:automake
libtoolize:libtool python3:python3 unshare:util-linux ip:iproute2 nft:nftables
traceroute:traceroute tcpdump:tcpdump g++:g++ cmake:cmake pkg-config:pkg-config"
OPTIONAL="dot:graphviz tshark:tshark mtr:mtr-tiny gh:gh iperf3:iperf3"
# analysis extras (plots, notebooks, scapy) are optional; the core needs only the stdlib
PY_EXTRAS="python3-venv python3-pip python3-numpy python3-pandas python3-matplotlib python3-scapy python3-pytest"

missing=()
for pair in $REQUIRED; do
  command -v "${pair%%:*}" >/dev/null || missing+=("${pair##*:}")
done
# Dublin's libtins dependency needs the libpcap headers
[ -f /usr/include/pcap.h ] || [ -f /usr/include/pcap/pcap.h ] || missing+=(libpcap-dev)
optional=()
for pair in $OPTIONAL; do
  command -v "${pair%%:*}" >/dev/null || optional+=("${pair##*:}")
done

if [ "${1:-}" = "--apt" ]; then
  sudo apt-get update
  sudo apt-get install -y "${missing[@]}" "${optional[@]}" $PY_EXTRAS
elif [ ${#missing[@]} -gt 0 ]; then
  echo "Missing required packages: ${missing[*]}"
  echo "Install with:  sudo apt-get install ${missing[*]}    (or re-run with --apt)"
  exit 1
fi
[ ${#optional[@]} -eq 0 ] || echo "Optional, not installed: ${optional[*]}"

if ! unshare -Urnm true 2>/dev/null; then
  echo "WARNING: unprivileged user namespaces are unavailable; the rootless lab will not work."
  echo "         Check: sysctl kernel.unprivileged_userns_clone (must be 1)."
fi

git submodule update --init
scripts/build-libparistraceroute.sh
scripts/build-tools.sh          # Dublin traceroute (+ libtins, jsoncpp) and Yarrp (+ zlib)
python3 -m unittest discover -s tests -t . 2>&1 | tail -3
echo "Ready. Try:  bin/netlab run unequal-diamond -n src -- traceroute dst"
