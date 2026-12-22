#!/bin/bash
# Friday for Linux built, packed as a .deb and an .rpm, then tried every way: its window on a desktop (window.sh) while
# the packages are made, then side by side on fresh systems (fresh-systems.sh), as a person's own service with its updates
# (systemd.sh), the packages installed and used (packages.sh), and a real desktop's own calendars (calendars.sh). The
# window is timed, so it doesn't share the computer with five systems unpacking (22 Dec: beside them it hadn't opened in 12 s; alone it takes 1). It ends 0 only
# when every one of them passed; the last line says which didn't. Each one's words are in tests/linux/results/all-NAME.txt.
#
#   tests/linux/all.sh [--keep-packages]     the .deb and .rpm stay in Linux/build for a release that has them
#
# Run on debian, from the repo (scripts/prepare-release.sh does):
#   remote-run -o Linux/build -o tests/linux/results -- bash -lc 'taskset -c 0-5 tests/linux/all.sh'
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
OUT="$HERE/results"
mkdir -p "$OUT"
rm -rf "$OUT"/all-*

# Where remote-run puts the project is debian's /tmp: memory, shared with everything else there, and it filled during a
# run (22 Dec), which read as Friday failing. So it's built and tried in a copy on the real disk, and only what it made
# and said comes back.
if [ "$(stat -f -c %T "$REPO" 2>/dev/null)" = tmpfs ] && [ -z "${FRIDAY_ON_REAL_DISK:-}" ]; then
  COPY="$(mktemp -d "${FRIDAY_REAL_DISK:-/var/tmp}/friday-linux-all.XXXXXX")" || exit 1
  trap 'rm -rf "$COPY"' EXIT
  (cd "$REPO" && tar -cf - .) | tar -xf - -C "$COPY" || { echo "Friday for Linux failed: no room for a copy in $COPY"; exit 1; }
  FRIDAY_ON_REAL_DISK=1 bash "$COPY/tests/linux/all.sh" "$@"
  CODE=$?
  cp -R "$COPY/tests/linux/results/." "$OUT/" || { echo "Friday for Linux failed: its results couldn't be brought back (is $REPO full?)"; exit 1; }
  if [ $CODE = 0 ]; then
    mkdir -p "$REPO/Linux/build" 2>/dev/null && cp -R "$COPY/Linux/build/." "$REPO/Linux/build/" \
      || { echo "Friday for Linux failed: what it built couldn't be brought back (is $REPO full?)"; exit 1; }
  fi
  exit $CODE
fi

build() {
  "$@" >"$OUT/all-build.txt" 2>&1 && return 0
  tail -25 "$OUT/all-build.txt"
  echo "Friday for Linux failed: ${1#"$REPO"/}"
  exit 1
}
try() {
  "$HERE/$1.sh" ${2:+"$2"} >"$OUT/all-$1.txt" 2>&1
  echo $? >"$OUT/all-$1.exit"
}
build "$REPO/Linux/build.sh"
TAR="$(ls "$REPO"/Linux/build/Friday-*-linux-x86_64.tar.gz | tail -1)"
try window &
WINDOW=$!
build "$REPO/Linux/packages.sh" "$TAR"
wait $WINDOW
try fresh-systems "$TAR" &
try systemd "$TAR" &
try packages &
try calendars "$TAR" &
wait
FAILED=""
for part in fresh-systems systemd window packages calendars; do
  code="$(cat "$OUT/all-$part.exit" 2>/dev/null)"
  echo "== $part: exit ${code:-none}"
  [ -n "$code" ] || { echo "$part: its result couldn't be written (is the disk full?)"; df -h "$OUT"; }
  if [ "$code" = 0 ]; then grep "OK" "$OUT/all-$part.txt"; else FAILED="$FAILED $part"; tail -60 "$OUT/all-$part.txt"; fi
done
[ "${1:-}" = --keep-packages ] || rm -f "$REPO"/Linux/build/*.deb* "$REPO"/Linux/build/*.rpm*
if [ -n "$FAILED" ]; then echo "Friday for Linux failed:$FAILED"; exit 1; fi
echo "Friday for Linux passed everything."
