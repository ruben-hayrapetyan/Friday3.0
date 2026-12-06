#!/bin/bash
# Installs this Friday for the person running it, with no sudo (H251–H254): the files in
# ~/.local/share/friday-app (each version in versions/, `current` pointing at the one that runs), Friday as their own
# systemd service started at login, and Friday in the app menu (it opens Friday in the browser). Their data stays in
# ~/.local/share/friday and ~/.config/friday, as fridayd keeps it anywhere. Run from the unpacked download:
#
#   friday-X/setup.sh [--pass PASS] [--no-open]
#
#   --pass PASS   a test user's one-time pass from their page (H251): Friday joins with it once it's running
#   --no-open     don't open Friday in the browser at the end
#
# Installing again (the same or another version) keeps the data and replaces the files. Tests set FRIDAY_APP_ROOT,
# FRIDAY_UNIT and FRIDAY_PORT to install a second Friday beside the first, and FRIDAY_NO_SYSTEMD=1 where there's no
# systemd (a container): the files only.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
VERSION="$(tr -d '[:space:]' < "$HERE/VERSION")"
ROOT="${FRIDAY_APP_ROOT:-$HOME/.local/share/friday-app}"
UNIT="${FRIDAY_UNIT:-friday}"
PORT="${FRIDAY_PORT:-8765}"
PASS="" OPEN=true
while [ $# -gt 0 ]; do
  case "$1" in
    --pass) PASS="${2:-}"; shift 2 ;;
    --no-open) OPEN=false; shift ;;
    *) echo "usage: $0 [--pass PASS] [--no-open]" >&2; exit 2 ;;
  esac
done
die() { echo "Friday wasn't installed: $1" >&2; exit 1; }
[ -z "$PASS" ] || [[ "$PASS" =~ ^[A-Za-z0-9_-]{16,}$ ]] || die "that isn't a pass from your test user's page: copy the whole line again"
at_least() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" = "$2" ]; }  # $1 >= $2, as versions

echo "==> Checking this computer"
[ "$(uname -s)" = Linux ] || die "this is Friday for Linux, and this computer runs $(uname -s)"
[ "$(uname -m)" = x86_64 ] || die "Friday for Linux runs on 64-bit Intel and AMD computers (x86_64); this one is $(uname -m)"
GLIBC="$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')" || true
[ -n "$GLIBC" ] || die "this Linux has no GNU C library (glibc), which Friday needs (Alpine and other musl systems can't run it)"
at_least "$GLIBC" 2.28 || die "this Linux's C library is $GLIBC and Friday needs 2.28 or newer (Ubuntu 20.04, Debian 11, Fedora 29 or later)"
SYSTEMD=true
if [ "${FRIDAY_NO_SYSTEMD:-}" = 1 ]; then
  SYSTEMD=false
elif ! command -v systemctl >/dev/null || ! systemctl --user show-environment >/dev/null 2>&1; then
  die "Friday runs as your own systemd service, and this session has none (systemctl --user doesn't answer)"
fi
[ -x "$HERE/friday/python/bin/python3.12" ] || die "this folder isn't a whole Friday: unpack the download again"

echo "==> Installing Friday $VERSION in $ROOT"
mkdir -p "$ROOT/versions"
repoint() {  # NAME TARGET: $ROOT/NAME points at TARGET, swapped in one step
  ln -sfn "$2" "$ROOT/.$1.new" && mv -Tf "$ROOT/.$1.new" "$ROOT/$1"
}
if [ "$HERE" != "$(cd "$ROOT/versions" && pwd -P)/$VERSION" ]; then
  rm -rf "$ROOT/versions/.$VERSION.new"
  cp -a "$HERE" "$ROOT/versions/.$VERSION.new"
  rm -rf "${ROOT:?}/versions/$VERSION"
  mv "$ROOT/versions/.$VERSION.new" "$ROOT/versions/$VERSION"
fi
OLD="$(readlink "$ROOT/current" 2>/dev/null || true)"
if [ -n "$OLD" ] && [ "$OLD" != "versions/$VERSION" ] && [ -d "$ROOT/$OLD" ]; then repoint previous "$OLD"; fi
repoint current "versions/$VERSION"
rm -f "$ROOT/trying" "$ROOT/pending" "$ROOT/failed"  # installed by hand: nothing to try or put back
for script in start.sh friday-open uninstall.sh; do
  install -m 0755 "$ROOT/current/$script" "$ROOT/.$script.new" && mv -f "$ROOT/.$script.new" "$ROOT/$script"
done
install -m 0644 "$ROOT/current/friday.png" "$ROOT/friday.png"

echo "==> Adding Friday to the app menu"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS"
cat > "$APPS/$UNIT.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Friday
Comment=Your week, planned
Exec="$ROOT/friday-open"
Icon=$ROOT/friday.png
Terminal=false
Categories=Office;Calendar;
EOF
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" >/dev/null 2>&1 || true

if ! $SYSTEMD; then
  echo "Installed (no systemd here: start it with $ROOT/start.sh)."
  exit 0
fi

echo "==> Starting Friday as your own service, at every login"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNITS"
PORT_LINE=""
[ -n "${FRIDAY_PORT:-}" ] && PORT_LINE="Environment=FRIDAY_PORT=$PORT"
cat > "$UNITS/$UNIT.service" <<EOF
[Unit]
Description=Friday, your week planned

[Service]
ExecStart="$ROOT/start.sh"
Environment=FRIDAY_UNIT=$UNIT
$PORT_LINE
# Friday's updater stops the server once a new version waits: start.sh puts it in on the way back up.
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable "$UNIT.service" >/dev/null 2>&1
systemctl --user restart "$UNIT.service"

PY="$ROOT/current/friday/python/bin/python3.12"
answering() { [ -n "$("$PY" "$ROOT/current/ask.py" status "$PORT")" ]; }
echo "==> Waiting for Friday to answer (the first start takes a minute)"
for _ in $(seq 1 360); do answering && break; sleep 0.5; done
answering || die "Friday's service didn't answer on port $PORT. What it said: journalctl --user -u $UNIT"
# Friday's first start, as the Mac app makes it (Mac/Sources/Server.swift setUp): this computer's time zone and sleep
# from 11:30pm to 7:30am, which Setup then asks about; only while Friday isn't set up, never over what you chose.
set_up() {
  if ! "$PY" "$1/current/ask.py" ready "$PORT"; then
    "$PY" -m friday.server.main init --bedtime 23:30 --wake 07:30 >/dev/null 2>&1 \
      || "$PY" -m friday.server.main init --timezone "$(timedatectl show -p Timezone --value 2>/dev/null || echo UTC)" \
        --bedtime 23:30 --wake 07:30 >/dev/null 2>&1
  fi
}
set_up "$ROOT" || true

if [ -n "$PASS" ]; then
  echo "==> Joining as a test user"
  if said="$("$PY" "$ROOT/current/ask.py" join "$PORT" "$PASS")"; then
    echo "    Joined: this computer gets test users' versions."
  else
    echo "    Not joined ($said). Get a new line from your test user's page and run it again." >&2
  fi
fi
echo "Friday $VERSION is installed and running: Friday in your app menu, or http://127.0.0.1:$PORT"
if $OPEN; then "$ROOT/friday-open" settings >/dev/null 2>&1 || true; fi
