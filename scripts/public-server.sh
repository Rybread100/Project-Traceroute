#!/usr/bin/env bash
# Run the public lab server on this computer and print its public HTTPS address.
#
#   scripts/public-server.sh               start (or reuse) the server on port 8787 + the tunnel
#   scripts/public-server.sh --set-config  also write the address into web/config.js
#
# The server must run from a VS Code terminal (or another program allowed to create user
# namespaces): on Ubuntu 24.04+ a background service is refused the lab (see docs/website.md).
# The tunnel runs as the user service traceroute-lab-tunnel (Cloudflare quick tunnel); its
# address changes whenever the tunnel restarts.
set -euo pipefail
cd "$(dirname "$0")/.."
ORIGIN="${ORIGIN:-https://rybread100.github.io}"
started_here=0
if ! ss -ltn | grep -q ':8787 '; then
  bin/tracelab serve --port 8787 --allow-origin "$ORIGIN" --behind-proxy &
  started_here=1
  sleep 3
fi
since="$(date '+%Y-%m-%d %H:%M:%S' -d '-10 min')"
systemctl --user start traceroute-lab-tunnel.service
url=""
for _ in $(seq 1 30); do
  url="$(journalctl --user -u traceroute-lab-tunnel.service --no-pager --since "$since" 2>/dev/null \
         | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -1)"
  [ -n "$url" ] && curl -s -m 10 -o /dev/null "$url/api/health" && break
  sleep 3
done
if [ -z "$url" ]; then
  echo "No tunnel address yet. Check: journalctl --user -u traceroute-lab-tunnel -n 20" >&2
  echo "(Error 429 means Cloudflare is rate-limiting new addresses: wait a few minutes.)" >&2
else
  echo "Public lab server: $url"
  if [ "${1:-}" = "--set-config" ] && ! grep -q "server: \"$url\"" web/config.js; then
    sed -i "s#^  server: \".*\",#  server: \"$url\",#" web/config.js
    echo "Wrote it into web/config.js. Commit and push to update the public site."
  fi
fi
if [ "$started_here" = 1 ]; then
  echo "Server running in this terminal; Ctrl+C stops it (the site then shows saved results)."
  wait
fi
