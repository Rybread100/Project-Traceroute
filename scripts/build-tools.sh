#!/usr/bin/env bash
# Build Dublin traceroute (with its libtins and jsoncpp dependencies) and Yarrp
# from the submodules in third_party/ and install them into .prefix/.
# Nothing is installed system-wide and no sudo is needed.
#   usage: scripts/build-tools.sh [dublin|yarrp|all]     (default: all)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX="$ROOT/.prefix"
BUILD="$ROOT/build"
JOBS="$(nproc)"
WHAT="${1:-all}"

for tool in cmake make g++ autoreconf pkg-config; do
  command -v "$tool" >/dev/null || { echo "missing: $tool (see scripts/bootstrap.sh)"; exit 1; }
done
[ -f /usr/include/pcap.h ] || [ -f /usr/include/pcap/pcap.h ] || {
  echo "missing: libpcap headers (sudo apt install libpcap-dev)"; exit 1; }

submodule() { [ -n "$(ls -A "$ROOT/third_party/$1" 2>/dev/null)" ] || git -C "$ROOT" submodule update --init "third_party/$1"; }

# cmake_build NAME [cmake args...]: configure, build and install one CMake project.
cmake_build() {
  local name="$1"; shift
  submodule "$name"
  echo "== building $name"
  cmake -S "$ROOT/third_party/$name" -B "$BUILD/$name" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_PREFIX_PATH="$PREFIX" \
    -DCMAKE_INSTALL_RPATH="$PREFIX/lib" -DCMAKE_INSTALL_LIBDIR=lib \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -Wno-dev "$@" >/dev/null
  cmake --build "$BUILD/$name" -j"$JOBS" >/dev/null
  cmake --install "$BUILD/$name" >/dev/null 2>&1 || cmake --install "$BUILD/$name"
}

build_dublin() {
  cmake_build jsoncpp -DJSONCPP_WITH_TESTS=OFF -DJSONCPP_WITH_POST_BUILD_UNITTEST=OFF \
    -DBUILD_SHARED_LIBS=ON -DBUILD_STATIC_LIBS=OFF -DBUILD_OBJECT_LIBS=OFF
  cmake_build libtins -DLIBTINS_ENABLE_CXX11=1 -DLIBTINS_ENABLE_WPA2=0 \
    -DLIBTINS_BUILD_TESTS=OFF -DLIBTINS_BUILD_EXAMPLES=OFF
  # Dublin 0.4.2 (2017) predates newer compilers: it needs <cstdint> spelled out
  # and C++11; the install step tries setcap, which fails without root (harmless).
  PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig" cmake_build dublin-traceroute \
    -DCMAKE_CXX_FLAGS="-include cstdint -Wno-deprecated-declarations" \
    -DCMAKE_SHARED_LINKER_FLAGS="-L$PREFIX/lib" -DCMAKE_EXE_LINKER_FLAGS="-L$PREFIX/lib"
  echo "installed: $PREFIX/bin/dublin-traceroute"
}

build_yarrp() {
  # Yarrp includes <zlib.h> unconditionally (for gzipped target lists).
  # zlib's CMake renames zconf.h inside its source tree, so build it from a copy.
  if [ ! -f "$PREFIX/include/zlib.h" ]; then
    submodule zlib
    echo "== building zlib"
    rm -rf "$BUILD/zlib-src" && mkdir -p "$BUILD" && cp -a "$ROOT/third_party/zlib" "$BUILD/zlib-src"
    cmake -S "$BUILD/zlib-src" -B "$BUILD/zlib" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" \
      -DZLIB_BUILD_EXAMPLES=OFF -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -Wno-dev >/dev/null
    cmake --build "$BUILD/zlib" -j"$JOBS" >/dev/null && cmake --install "$BUILD/zlib" >/dev/null
  fi
  submodule yarrp
  echo "== building yarrp"
  local src="$ROOT/third_party/yarrp" out="$BUILD/yarrp"
  local rev; rev="$(git -C "$src" describe --always)"
  # Yarrp does not build out of tree; build in a copy so the submodule stays clean.
  rm -rf "$out" && mkdir -p "$out" && cp -a "$src/." "$out/" && rm -rf "$out/.git"
  # configure.ac stamps `git describe`, which inside our build dir would name
  # *this* repo's commit; stamp yarrp's own revision instead.
  sed -i "s/m4_esyscmd_s(\[git describe --always\])/$rev/g" "$out/configure.ac"
  (cd "$out" && ./bootstrap >/dev/null 2>&1 \
     && ./configure --prefix="$PREFIX" --with-zlib="$PREFIX" \
          LDFLAGS="-L$PREFIX/lib -Wl,-rpath,$PREFIX/lib" CPPFLAGS="-I$PREFIX/include" >/dev/null \
     && make -j"$JOBS" CXXFLAGS="-g -O2 -include cstdint" >/dev/null && make install >/dev/null)
  echo "installed: $PREFIX/bin/yarrp"

  # yarrp-lab: two lab-only changes; use plain `yarrp` on the Internet.
  # 1. Wait 2 s instead of 60 s for late replies after the last probe
  #    (SHUTDOWN_WAIT). Lab RTTs are under 10 ms and campaigns run it hundreds of times.
  # 2. Startup race: main() releases the listener thread and starts probing at
  #    once, but the listener only opens its raw ICMP socket after that
  #    (listener.cpp). With the lab's ~50 us RTTs, replies to the first one or two
  #    probes arrive before the socket exists and are lost. Give it 200 ms.
  sed -i 's/^#define SHUTDOWN_WAIT 60$/#define SHUTDOWN_WAIT 2/' "$out/yarrp.h"
  sed -i 's|^        trace->unlock();$|        trace->unlock();\n        usleep(200000); /* yarrp-lab: let the listener open its socket */|' "$out/yarrp.cpp"
  grep -q '^#define SHUTDOWN_WAIT 2$' "$out/yarrp.h" || { echo "yarrp.h: SHUTDOWN_WAIT not found"; exit 1; }
  grep -q 'yarrp-lab: let the listener' "$out/yarrp.cpp" || { echo "yarrp.cpp: unlock() not found"; exit 1; }
  (cd "$out" && make -j"$JOBS" CXXFLAGS="-g -O2 -include cstdint" >/dev/null \
     && install -m 755 yarrp "$PREFIX/bin/yarrp-lab")
  echo "installed: $PREFIX/bin/yarrp-lab (2 s shutdown wait, for the lab)"
}

case "$WHAT" in
  dublin) build_dublin ;;
  yarrp) build_yarrp ;;
  all) build_dublin; build_yarrp ;;
  *) echo "usage: $0 [dublin|yarrp|all]"; exit 2 ;;
esac
