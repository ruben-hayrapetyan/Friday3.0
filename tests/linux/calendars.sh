#!/bin/bash
# Friday for Linux with a real desktop's own calendars (Linux/calendars.py; 22 Dec, the user: "why don't the linux ppl
# js sign into google the same way as mac does"): in fresh Ubuntu 24.04 and Fedora 41 containers with what their
# desktops keep calendars in (Evolution Data Server) and a CalDAV server of the container's own standing in for
# Google's or Nextcloud's. The download is installed, started, and its reader held to it (tests/linux/desktop.py):
# repeats, whole days, time zones, edits, deletes and new events both ways, stops and starts, offline and back. No
# network but the container's own, no accounts; containers and images removed afterwards.
#
#   tests/linux/calendars.sh [Friday-X-linux-x86_64.tar.gz] [ubuntu|fedora ...]
#
# Run on debian, from the repo: remote-run -o tests/linux/results -- tests/linux/calendars.sh
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
TAR="${1:-$(ls "$REPO"/Linux/build/Friday-*-linux-x86_64.tar.gz 2>/dev/null | tail -1)}"
[ -f "$TAR" ] || { echo "No Friday for Linux to test: build one (Linux/build.sh) or name it" >&2; exit 2; }
shift || true
SYSTEMS=("$@")
[ ${#SYSTEMS[@]} -gt 0 ] || SYSTEMS=(ubuntu fedora)
OUT="$HERE/results"
mkdir -p "$OUT"

one() {  # SYSTEM
  local image="localhost/friday-test-calendars-$1:${FRIDAY_LINUX_RUN:-$$}" name="friday-calendars-$1-$$"
  local log="$OUT/calendars-$1.txt" status
  {
    case "$1" in
      ubuntu) cat <<'IMAGE' ;;
FROM docker.io/library/ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends evolution-data-server \
      gir1.2-ecal-2.0 python3-gi dbus dbus-x11 radicale curl iproute2 procps tzdata && rm -rf /var/lib/apt/lists/*
IMAGE
      fedora) cat <<'IMAGE' ;;
FROM docker.io/library/fedora:41
RUN dnf install -y --setopt=install_weak_deps=False evolution-data-server python3-gobject-base dbus-daemon radicale \
      curl iproute procps-ng util-linux tar gzip tzdata && dnf clean all
IMAGE
    esac
    echo 'RUN ln -sf /usr/share/zoneinfo/America/New_York /etc/localtime && useradd -m -u 1001 -s /bin/bash person'
  } | podman build -q -t "$image" - >"$log" 2>&1 || { tail -20 "$log"; return 1; }
  podman run -d --label "friday-linux-run=${FRIDAY_LINUX_RUN:-alone}" --name "$name" --network=none \
    --cap-add=NET_ADMIN -v "$TAR:/tmp/friday.tar.gz:ro" -v "$HERE/in-desktop.sh:/tmp/in-desktop.sh:ro" -v "$HERE/desktop.py:/tmp/desktop.py:ro" "$image" sleep 3600 >/dev/null
  podman exec "$name" bash /tmp/in-desktop.sh >>"$log" 2>&1
  status=$?
  podman rm -f "$name" >/dev/null 2>&1
  podman rmi -f "$image" >/dev/null 2>&1
  return $status
}

pids=()
for system in "${SYSTEMS[@]}"; do one "$system" & pids+=($!); done
failed=0
for i in "${!SYSTEMS[@]}"; do
  wait "${pids[$i]}"
  status=$?
  echo "== ${SYSTEMS[$i]}"
  log="$OUT/calendars-${SYSTEMS[$i]}.txt"
  grep -E "^(OK|FAIL)" "$log" | sed 's/^/   /'
  [ $status -eq 0 ] || { failed=1; echo "   FAILED ($status): see $log"; tail -40 "$log" | sed 's/^/   | /'; }
done
exit $failed
