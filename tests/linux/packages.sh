#!/bin/bash
# Friday's .deb and .rpm (Linux/packages.sh) as a person uses them: each installed on a fresh Linux with systemd and a
# small desktop, Friday opened from the app menu's entry in its own window with its own real server, a to-do added by a
# friday:// link, the icon's menu read, Friday quit and opened again, and the package taken off, which leaves the
# person's data. Containers and images made for it are removed afterwards.
#
#   tests/linux/packages.sh [ubuntu|debian|fedora|opensuse ...]     all four, side by side, unless named
#
# On debian, from the repo, after Linux/build.sh and Linux/packages.sh.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
OUT="$HERE/results"
mkdir -p "$OUT"
DEB="$(ls "$REPO"/Linux/build/friday_*_amd64.deb 2>/dev/null | tail -1)"
RPM="$(ls "$REPO"/Linux/build/friday-*.x86_64.rpm 2>/dev/null | tail -1)"
[ -f "$DEB" ] && [ -f "$RPM" ] || { echo "No packages to test: Linux/packages.sh makes them" >&2; exit 2; }

APT="systemd systemd-sysv dbus dbus-user-session libpam-systemd xdg-utils desktop-file-utils libglib2.0-bin \
  xvfb xfwm4 x11-utils x11-apps imagemagick python3-gi procps"
DNF="systemd dbus-daemon xdg-utils desktop-file-utils glib2 xorg-x11-server-Xvfb xfwm4 xprop xwininfo xwd ImageMagick \
  python3-gobject procps-ng util-linux which"
ZYPPER="systemd dbus-1 dbus-1-daemon xdg-utils desktop-file-utils glib2-tools xorg-x11-server-Xvfb xfwm4 xprop xwininfo xwd \
  ImageMagick python3-gobject procps util-linux which shadow tar gzip"
try() {  # NAME IMAGE SETUP PACKAGE
  local image="localhost/friday-test-$1:${FRIDAY_LINUX_RUN:-$$}" name="friday-package-$1-$$" file code
  podman build -q -t "$image" -f - "$HERE" >"$OUT/package-$1.txt" 2>&1 <<EOF || { echo "the image wasn't made"; tail -15 "$OUT/package-$1.txt"; return 1; }
FROM $2
RUN $3
RUN useradd -m -u 1001 -s /bin/bash tester && mkdir -p /var/lib/systemd/linger && touch /var/lib/systemd/linger/tester
CMD ["/sbin/init"]
EOF
  file="/tmp/$(basename "$4")"
  # seccomp and the masked parts of /proc are podman's; without them Chrome's sandbox works in here as on a real desktop
  podman run -d --label "friday-linux-run=${FRIDAY_LINUX_RUN:-alone}" --name "$name" --systemd=always \
    --shm-size=512m --security-opt seccomp=unconfined --security-opt unmask=ALL \
    -v "$4:$file:ro" -v "$HERE/window/desktop.py:/tmp/desktop.py:ro" -v "$HERE/in-package.sh:/tmp/in-package.sh:ro" "$image" >/dev/null
  for _ in $(seq 1 60); do podman exec "$name" test -S /run/user/1001/bus 2>/dev/null && break; sleep 1; done
  timeout 420 podman exec "$name" bash /tmp/in-package.sh "$file" >"$OUT/package-$1.txt" 2>&1
  code=$?
  podman cp "$name:/home/tester/friday.png" "$OUT/package-$1.png" 2>/dev/null
  podman rm -f "$name" >/dev/null 2>&1
  podman rmi -f "$image" >/dev/null 2>&1
  return $code
}
one() {
  case "$1" in
    ubuntu) try ubuntu docker.io/library/ubuntu:24.04 "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $APT" "$DEB" ;;
    debian) try debian docker.io/library/debian:12 "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $APT" "$DEB" ;;
    fedora) try fedora docker.io/library/fedora:41 "dnf -q -y install $DNF" "$RPM" ;;
    opensuse) try opensuse docker.io/opensuse/tumbleweed:latest "zypper -n -q install $ZYPPER" "$RPM" ;;
    *) echo "not one of ubuntu, debian, fedora, opensuse: $1" >&2; return 2 ;;
  esac
  echo $? >"$OUT/package-$1.exit"
}
[ $# -gt 0 ] || set -- ubuntu debian fedora opensuse
for system in "$@"; do one "$system" & done
wait
failed=0
for system in "$@"; do
  code="$(cat "$OUT/package-$system.exit")"; rm "$OUT/package-$system.exit"
  echo "== $system: exit $code"
  if [ "$code" = 0 ]; then grep "^OK" "$OUT/package-$system.txt"; else failed=1; tail -40 "$OUT/package-$system.txt"; fi
done
exit $failed
