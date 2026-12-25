#!/bin/bash
# Friday's server for Linux test users (H251–H254), made as Mac/bundle.sh makes the Mac app's: a standalone
# Python (the python-build-standalone build uv installs) with Friday and its packages as uv.lock pins them, the
# website beside it, and the planner already compiled, so it runs on a Linux computer without anything installed.
# tests/test_linux_bundle.py holds the two scripts to the same steps.
#
#   Linux/bundle.sh FOLDER     fills FOLDER/friday (Linux/build.sh calls it; web/dist must be built)
#
# Run on Linux x86_64 (debian, through remote-run). Nothing is written into it once installed: bytecode is compiled
# here, and the planner is compiled for any x86-64 chip (NUMBA_CPU_NAME=generic, which run.sh sets too); what a
# computer compiles more goes to its ~/.cache/friday/planner (server/planner_cache.py).
set -euo pipefail

OUT="$1"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="$OUT/friday"
PYTHON_VERSION="3.12"
[ "$(uname -s)" = Linux ] && [ "$(uname -m)" = x86_64 ] || { echo "Build Friday for Linux on Linux x86_64" >&2; exit 1; }
[ -f "$REPO/web/dist/index.html" ] || { echo "No web/dist: build the web app first" >&2; exit 1; }
# a key file: the copy scripts/prepare-release.sh sent along, else this checkout's own
kept() { if [ -f "$REPO/Linux/$1" ]; then echo "$REPO/Linux/$1"; else echo "$REPO/Mac/$1"; fi; }
KEYS="$(kept app_keys.json)"
if [ "${FRIDAY_RELEASE:-}" = 1 ] && [ ! -f "$KEYS" ]; then  # said at once, not after everything is built and tried
  echo "No app keys here for a release: Trello, Microsoft, TickTick and Slack couldn't be signed in to" >&2
  exit 1
fi

echo "==> Bundling Python $PYTHON_VERSION"
uv python install --managed-python "$PYTHON_VERSION" >/dev/null 2>&1
# looked for outside any project: inside one, uv finds the project's .venv first (Mac/bundle.sh, 6 Nov)
FOUND="$(cd / && uv python find --managed-python --no-project "$PYTHON_VERSION")"
HOME_DIR="$(cd "$(dirname "$FOUND")/.." && pwd -P)"
if [ -f "$HOME_DIR/pyvenv.cfg" ] || [ ! -f "$HOME_DIR/lib/python$PYTHON_VERSION/os.py" ]; then
  echo "Not a standalone Python: $HOME_DIR" >&2
  exit 1
fi
[ -d "$RUNTIME" ] && rm -r "$RUNTIME"
mkdir -p "$RUNTIME"
cp -a "$HOME_DIR" "$RUNTIME/python"
PY="$RUNTIME/python/bin/python$PYTHON_VERSION"

echo "==> Installing Friday and its packages into it"
WORK="$(mktemp -d)"
trap 'rm -r "$WORK"' EXIT
(cd "$REPO" && uv export --frozen --no-dev --no-emit-project --no-hashes --quiet -o "$WORK/packages.txt")
# wheels that load on the GNU C library 2.28 and newer (AlmaLinux 8, Ubuntu 20.04, Debian 11), not only on this
# machine's: on its own, uv picked cryptography's wheel for 2.34, which didn't load on AlmaLinux 8 (6 Dec)
uv pip install --quiet --python "$PY" --python-platform x86_64-manylinux_2_28 --break-system-packages -r "$WORK/packages.txt"
# built afresh every time (Mac/bundle.sh, 10 Nov: uv kept a built Friday until pyproject.toml changed)
uv pip install --quiet --python "$PY" --break-system-packages --no-deps --reinstall-package friday \
  --refresh-package friday --no-cache "$REPO"
# what's installed must not point back at the code it was built from
if grep -rqs "$REPO" "$RUNTIME"/python/lib/python*/site-packages/*.pth; then
  echo "Friday was installed as a link to $REPO, not a copy" >&2
  exit 1
fi
echo "==> Leaving out what Friday never uses"
SITE="$(echo "$RUNTIME"/python/lib/python*/site-packages)"
# Google's descriptions of every API (108 MB): Friday reads only Calendar and Gmail (sync/google_auth.py)
find "$SITE/googleapiclient/discovery_cache/documents" -type f \
  ! -name "calendar.v3.json" ! -name "gmail.v1.json" ! -name "oauth2.v2.json" -delete
# the packages' own test suites, and the installers nobody runs inside Friday
find "$SITE" -type d -name tests -prune -exec rm -r {} +
rm -rf "$SITE"/pip "$SITE"/pip-*.dist-info
# numba's OpenMP and TBB threading layers (the planner runs no parallel loops, and numba uses its own then) and Python's
# old crypt module: they need libgomp, libtbb and libcrypt.so.1, which a fresh Linux may not have (6 Dec:
# tests/linux/fresh-systems.sh found them missing on Ubuntu, Debian, Fedora and AlmaLinux)
rm -f "$SITE"/numba/np/ufunc/omppool.*.so "$SITE"/numba/np/ufunc/tbbpool.*.so "$RUNTIME"/python/lib/python3.*/lib-dynload/_crypt.*.so
find "$RUNTIME/python/lib" -maxdepth 2 -type d \( -name idlelib -o -name turtledemo -o -name ensurepip \) -prune -exec rm -r {} +

mkdir -p "$RUNTIME/python/share/friday"
cp -a "$REPO/web/dist" "$RUNTIME/python/share/friday/web"  # where the server looks beside its Python (web_dist)
# Your Google client goes into Linux test users' Friday (H253: they sign in with Google, there being no Mac's
# calendars to bring theirs in); Linux/build.sh sets FRIDAY_GOOGLE_CLIENT=1 unless told otherwise. Never read here,
# only copied.
CLIENT="$(kept google_client.json)"
if [ "${FRIDAY_GOOGLE_CLIENT:-}" = 1 ] && [ -f "$CLIENT" ]; then
  install -m 0644 "$CLIENT" "$RUNTIME/python/share/friday/google_client.json"
else
  echo "    No Google client in this build: Google needs a Google Cloud key of their own" >&2
fi

# Friday's own app ids and secrets at Trello, Microsoft, TickTick and Slack (integrations/keys.py), as in the Mac
# download. Never read here, only copied.
if [ "${FRIDAY_NO_APP_KEYS:-}" != 1 ] && [ -f "$KEYS" ]; then
  install -m 0644 "$KEYS" "$RUNTIME/python/share/friday/app_keys.json"
else
  echo "    No app keys in this build: Trello, Microsoft, TickTick and Slack say they aren't ready" >&2
fi

echo "==> Compiling bytecode"
"$PY" -m compileall -q -j 0 "$RUNTIME/python/lib" >/dev/null || true  # a few test files of packages don't compile

echo "==> Compiling the planner (sample weeks planned once each)"
# The same weeks as Mac/bundle.sh: from light to overloaded, fresh and three weeks in.
WARM_WEEKS=("maya" "riley" "chloe --ready" "omar --ready" "uma --ready" "gus --ready" "hana" "kai --ready")
warm() {
  local port pid
  port="$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
  # shellcheck disable=SC2086  # the week's name and its flag
  NUMBA_CPU_NAME=generic FRIDAY_CONFIG="$WORK/friday.toml" "$PY" -P -m friday.server.main --data-dir "$WORK/demo-$port" \
    demo --port "$port" --case $1 >"$WORK/warm.txt" 2>&1 &
  pid=$!
  for _ in $(seq 1 480); do
    curl -s --max-time 2 "127.0.0.1:$port/api/q/status" | grep -q '"plan_id":[0-9]' && break
    kill -0 "$pid" 2>/dev/null || { tail -20 "$WORK/warm.txt" >&2; exit 1; }
    sleep 0.5
  done
  sleep 3  # the plans that follow the first (other ways, the provisional plan) compile too
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
for week in "${WARM_WEEKS[@]}"; do
  echo "    $week"
  warm "$week"
done
ls "$RUNTIME"/python/lib/python*/site-packages/friday/engine/__pycache__/*.nbi >/dev/null 2>&1 \
  || { echo "The planner wasn't compiled into Friday" >&2; exit 1; }
echo "    $(du -sh "$RUNTIME" | cut -f1) in $RUNTIME"
