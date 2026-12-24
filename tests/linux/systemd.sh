#!/bin/bash
# Friday for Linux as a person's own systemd service, the way a test user has it (H251–H254), in a fresh
# Ubuntu 24.04 container with systemd running as its init, removed afterwards with the image made for it: setup.sh
# installs and starts the service; Friday updates itself from a feed served in the container (right away, and at the
# next start), puts back a version that doesn't start, keeps the person's data throughout; friday-open starts a
# stopped Friday; uninstall.sh takes it off and leaves the data (tests/linux/in-systemd.sh; the same download under
# test numbers stands in for each version); then two people on it each have their own (tests/linux/two-people.sh).
#
#   tests/linux/systemd.sh [Friday-X-linux-x86_64.tar.gz]
#
# Run on debian, from the repo: remote-run -o tests/linux/results -- tests/linux/systemd.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
TAR="${1:-$(ls "$REPO"/Linux/build/Friday-*-linux-x86_64.tar.gz 2>/dev/null | tail -1)}"
[ -f "$TAR" ] || { echo "No Friday for Linux to test: build one (Linux/build.sh) or name it" >&2; exit 2; }
OUT="$HERE/results"
mkdir -p "$OUT"
IMAGE="localhost/friday-test-systemd:${FRIDAY_LINUX_RUN:-$$}"
NAME="friday-systemd-$$"
cleanup() {
  podman rm -f "$NAME" >/dev/null 2>&1
  podman rmi -f "$IMAGE" >/dev/null 2>&1
}
trap cleanup EXIT

echo "== making a Ubuntu 24.04 with systemd and two people on it"
podman build -q -t "$IMAGE" -f - "$HERE" >"$OUT/systemd-image.txt" 2>&1 <<'EOF' || { cat "$OUT/systemd-image.txt"; exit 1; }
FROM docker.io/library/ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd systemd-sysv \
      dbus dbus-user-session libpam-systemd xdg-utils ca-certificates && rm -rf /var/lib/apt/lists/*
# two people, whose own systemd starts with the computer (as at their login)
RUN useradd -m -u 1001 -s /bin/bash tester && useradd -m -u 1002 -s /bin/bash other && mkdir -p /var/lib/systemd/linger \
      && touch /var/lib/systemd/linger/tester /var/lib/systemd/linger/other
CMD ["/sbin/init"]
EOF
podman run -d --label "friday-linux-run=${FRIDAY_LINUX_RUN:-alone}" --name "$NAME" --systemd=always --network=none -v "$TAR:/tmp/friday.tar.gz:ro" \
  -v "$HERE/in-systemd.sh:/tmp/in-systemd.sh:ro" -v "$HERE/two-people.sh:/tmp/two-people.sh:ro" "$IMAGE" >/dev/null
for _ in $(seq 1 60); do
  podman exec "$NAME" test -S /run/user/1001/bus 2>/dev/null && break
  sleep 1
done
podman exec "$NAME" test -S /run/user/1001/bus || { echo "the person's systemd didn't start"; exit 1; }
podman exec --user tester -e HOME=/home/tester -e XDG_RUNTIME_DIR=/run/user/1001 \
  -e DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus "$NAME" bash /tmp/in-systemd.sh 2>&1 | tee "$OUT/systemd.txt"
status=${PIPESTATUS[0]}
if [ "$status" -eq 0 ]; then
  echo "== two people on one computer"
  podman exec "$NAME" bash /tmp/two-people.sh 2>&1 | tee -a "$OUT/systemd.txt"
  status=${PIPESTATUS[0]}
fi
if [ "$status" -ne 0 ]; then
  echo "== the service's journal"
  podman exec --user tester -e XDG_RUNTIME_DIR=/run/user/1001 "$NAME" journalctl --user -u friday --no-pager -n 3000 \
    2>&1 | grep -v '"GET /api/' | tail -80 | tee -a "$OUT/systemd.txt"  # the test's own asking, each half second, hid the rest
fi
# what went wrong inside Friday without a check here failing for it (22 Dec)
podman exec --user tester -e XDG_RUNTIME_DIR=/run/user/1001 "$NAME" journalctl --user -u friday --no-pager 2>/dev/null \
  | grep -A25 "Traceback" | head -60 | tee -a "$OUT/systemd.txt"
exit "$status"
