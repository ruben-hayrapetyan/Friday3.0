#!/bin/bash
# Friday for Linux installed and run on fresh systems (H254): each in its own podman container, removed
# afterwards, as someone with no sudo. In each: the download unpacked, setup.sh (the files: a container has no
# systemd; tests/linux/systemd.sh is the service's), every library the bundle loads found, Friday started as
# systemd would (start.sh), and asked what a person would: it's Friday for Linux, it plans a to-do it's given, its
# page is served, and started again it plans at once, with the planner compiled in the build. No network: a
# test user's Friday may well start offline, and an update check that can't reach the site must not stop it.
#
#   tests/linux/fresh-systems.sh [Friday-X-linux-x86_64.tar.gz] [image ...]
#
# Run on debian, from the repo: remote-run -o tests/linux/results -- tests/linux/fresh-systems.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
TAR="${1:-$(ls "$REPO"/Linux/build/Friday-*-linux-x86_64.tar.gz 2>/dev/null | tail -1)}"
[ -f "$TAR" ] || { echo "No Friday for Linux to test: build one (Linux/build.sh) or name it" >&2; exit 2; }
shift || true
# the oldest C library Friday says it needs (2.28, AlmaLinux 8) and the systems test users are likeliest to have
IMAGES=("$@")
[ ${#IMAGES[@]} -gt 0 ] || IMAGES=(docker.io/library/ubuntu:24.04 docker.io/library/ubuntu:22.04
  docker.io/library/debian:12 docker.io/library/fedora:41 docker.io/library/almalinux:8)
OUT="$HERE/results"
mkdir -p "$OUT"
failed=0
for image in "${IMAGES[@]}"; do
  name="friday-fresh-$$-$RANDOM"
  log="$OUT/$(echo "$image" | sed 's|.*/||; s|:|-|').txt"
  echo "== $image"
  podman pull -q "$image" >/dev/null || { echo "   couldn't get $image"; failed=1; continue; }
  podman run -d --label "friday-linux-run=${FRIDAY_LINUX_RUN:-alone}" --name "$name" --network=none \
    -v "$TAR:/tmp/friday.tar.gz:ro" -v "$HERE/in-container.sh:/tmp/in-container.sh:ro" "$image" sleep 3600 >/dev/null
  # a desktop always has these; a container image sometimes doesn't (said, so it's never mistaken for Friday's)
  podman exec "$name" sh -c 'for t in tar gzip ldd; do command -v $t >/dev/null || echo "image lacks $t"; done' | tee "$log"
  podman exec --user 1000:1000 -e HOME=/tmp/home "$name" bash /tmp/in-container.sh >>"$log" 2>&1
  status=$?
  podman rm -f "$name" >/dev/null 2>&1
  grep -E "^(OK|FAIL)" "$log" | sed 's/^/   /'
  [ $status -eq 0 ] || { failed=1; echo "   FAILED ($status): see $log"; tail -15 "$log" | sed 's/^/   | /'; }
done
exit $failed
