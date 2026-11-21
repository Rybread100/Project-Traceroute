#!/usr/bin/env bash
# Open an evaluation dashboard in the browser (default: experiment 07's).
# Usage: scripts/open-dashboard.sh [results/DIR]
set -euo pipefail
cd "$(dirname "$0")/.."
f="${1:-results/07-evaluation}/dashboard.html"
if [ ! -f "$f" ]; then
  echo "No dashboard at $f yet. Run the Evaluate button (or the Report button if raw runs exist)." >&2
  exit 1
fi
path="$(realpath "$f")"
if command -v wslview >/dev/null; then wslview "$path"                       # WSL with wslu
elif command -v explorer.exe >/dev/null; then explorer.exe "$(wslpath -w "$path")" || true  # WSL
elif command -v xdg-open >/dev/null; then xdg-open "$path" >/dev/null 2>&1 &  # Linux desktop
elif command -v open >/dev/null; then open "$path"                            # macOS
fi
echo "Dashboard: $path"
echo "(If no browser opened, copy that path into your browser's address bar.)"
