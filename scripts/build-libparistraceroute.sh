#!/usr/bin/env bash
# Build third_party/libparistraceroute out of tree and install it into .prefix/
# (nothing is installed system-wide, no sudo).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/third_party/libparistraceroute"
BUILD="$ROOT/build/libparistraceroute"
PREFIX="$ROOT/.prefix"

[ -f "$SRC/configure.ac" ] || git -C "$ROOT" submodule update --init third_party/libparistraceroute
for tool in autoreconf libtoolize make gcc; do
  command -v "$tool" >/dev/null || { echo "missing: $tool (see scripts/bootstrap.sh)"; exit 1; }
done

[ -x "$SRC/configure" ] || (cd "$SRC" && ./autogen.sh)
mkdir -p "$BUILD" && cd "$BUILD"
[ -f Makefile ] || "$SRC/configure" --prefix="$PREFIX"
# Upstream compiles with -Werror, which newer GCC versions (15+) trip over on
# const-qualifier warnings. Keep the warnings, drop the -Werror.
CFLAGS="${CFLAGS:--g -O2 -Wall -Wno-error}"
make -j"$(nproc)" CFLAGS="$CFLAGS"
make install CFLAGS="$CFLAGS" >/dev/null
echo "installed: $PREFIX/bin/paris-traceroute, $PREFIX/bin/paris-ping, $PREFIX/lib/libparistraceroute*"
