#!/bin/bash
# Installs this Friday for the person running it (H251–H254), with no sudo but for the window on Ubuntu: the files in
# ~/.local/share/friday-app (each version in versions/, `current` pointing at the one that runs), Friday as their own
# systemd service started at login, and Friday in the app menu (friday-open: its own window, or the browser where a
# Linux can't show one). Their data stays in
# ~/.local/share/friday and ~/.config/friday, as fridayd keeps it anywhere. Run from the unpacked download:
#
#   friday-X/setup.sh [--pass PASS] [--no-open]
#
#   --pass PASS   a test user's one-time pass from their page (H251): Friday joins with it once it's running
#   --no-open     don't open Friday at the end
#
# Installing again (the same or another version) keeps the data and replaces the files. Tests set FRIDAY_APP_ROOT,
# FRIDAY_UNIT and FRIDAY_PORT to install a second Friday beside the first, and FRIDAY_NO_SYSTEMD=1 where there's no
# systemd (a container): the files only.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
VERSION="$(tr -d '[:space:]' < "$HERE/VERSION")"
case "$VERSION" in  # as Friday says it everywhere (sync/updates.py shown): never its last number, whose line it is
  *.*.*.0) SHOWN="${VERSION%.0}" ;;
  *.*.*.1) SHOWN="${VERSION%.1} (test)" ;;
  *) SHOWN="$VERSION" ;;
esac
ROOT="${FRIDAY_APP_ROOT:-$HOME/.local/share/friday-app}"
UNIT="${FRIDAY_UNIT:-friday}"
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

echo "==> Installing Friday $SHOWN in $ROOT"
mkdir -p "$ROOT/versions"
# one at a time: two at once (a second click, the terminal's line beside the package) left half of each (22 Dec)
exec 8>"$ROOT/.setup.lock"
flock 8
repoint() {  # NAME TARGET: $ROOT/NAME points at TARGET, swapped in one step
  ln -sfn "$2" "$ROOT/.$1.new" && mv -Tf "$ROOT/.$1.new" "$ROOT/$1"
}
if [ "$HERE" != "$(cd "$ROOT/versions" && pwd -P)/$VERSION" ]; then
  rm -rf "$ROOT/versions/.$VERSION.new"
  # linked, not copied, where it was unpacked on the same disk: it's a gigabyte
  cp -al "$HERE" "$ROOT/versions/.$VERSION.new" 2>/dev/null \
    || { rm -rf "$ROOT/versions/.$VERSION.new" && cp -a "$HERE" "$ROOT/versions/.$VERSION.new"; }
  rm -rf "${ROOT:?}/versions/$VERSION"
  mv "$ROOT/versions/.$VERSION.new" "$ROOT/versions/$VERSION"
fi
OLD="$(readlink "$ROOT/current" 2>/dev/null || true)"
if [ -n "$OLD" ] && [ "$OLD" != "versions/$VERSION" ] && [ -d "$ROOT/$OLD" ]; then repoint previous "$OLD"; fi
repoint current "versions/$VERSION"
rm -f "$ROOT/trying" "$ROOT/pending" "$ROOT/failed" "$ROOT/from-package"  # package/open says so again when it's its
# put back if it doesn't come up, as an update is (start.sh)
if [ -n "$OLD" ] && [ "$OLD" != "versions/$VERSION" ] && [ -x "$ROOT/$OLD/run.sh" ]; then echo 0 > "$ROOT/trying"; fi
for script in start.sh friday-open uninstall.sh; do
  install -m 0755 "$ROOT/current/$script" "$ROOT/.$script.new" && mv -f "$ROOT/.$script.new" "$ROOT/$script"
done

echo "==> Adding Friday to the app menu"
"$ROOT/current/service.sh" menu "$ROOT" "$UNIT"
# Ubuntu 23.10 and newer let only the programs named to them use what Chrome's sandbox is made of, so Friday's window
# asks once, with sudo; without it, Friday opens in the browser (friday-open)
if ! "$ROOT/current/allow-window.sh" --allowed; then "$ROOT/current/allow-window.sh" || true; fi

if ! $SYSTEMD; then
  echo "Installed (no systemd here: start it with $ROOT/start.sh)."
  exit 0
fi

echo "==> Starting Friday as your own service, at every login"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNITS"
"$ROOT/current/service.sh" unit "$ROOT" "$UNIT" > "$UNITS/$UNIT.service"  # stops only when it's stopped
systemctl --user daemon-reload
systemctl --user enable "$UNIT.service" >/dev/null 2>&1
systemctl --user restart "$UNIT.service"

unset PYTHONPATH PYTHONHOME  # yours, not Friday's Python's (as run.sh)
export PYTHONNOUSERSITE=1
PY="$ROOT/current/friday/python/bin/python3.12"
port() {  # yours: run.sh picks it as Friday starts (ask.py port)
  local kept="${FRIDAY_PORT:-$(cat "$ROOT/port" 2>/dev/null)}"
  [[ "$kept" =~ ^[0-9]+$ ]] && echo "$kept" || echo 8765
}
answering() { [ -n "$("$PY" "$ROOT/current/ask.py" status "$(port)")" ]; }
echo "==> Waiting for Friday to answer (the first start takes a minute)"
until=$((SECONDS + 180))
while ! answering && [ $SECONDS -lt $until ]; do sleep 0.5; done
answering || die "Friday's service didn't answer on port $(port). What it said: journalctl --user -u $UNIT"
if [ "$(readlink "$ROOT/failed" || cat "$ROOT/failed" 2>/dev/null)" = "$VERSION" ]; then  # a link on a full disk
  die "$SHOWN didn't start on this computer, so the Friday you had is back (Settings → Updates says how your data stands). What it said: journalctl --user -u $UNIT"
fi
PORT="$(port)"
# Friday's first start, as the Mac app makes it (Mac/Sources/Server.swift setUp): this computer's time zone and sleep
# from 11:30pm to 7:30am, which Setup then asks about; only once Friday says it isn't set up (ask.py's 4), never over
# what you chose (init writes only what isn't there). Cut off before this, opening Friday does the same (friday-open).
set_up() {
  local said=0
  "$PY" "$1/current/ask.py" ready "$PORT" || said=$?
  if [ $said -eq 4 ]; then
    "$PY" -P -m friday.server.main init --bedtime 23:30 --wake 07:30 >/dev/null 2>&1 \
      || "$PY" -P -m friday.server.main init --bedtime 23:30 --wake 07:30 \
        --timezone "$(timedatectl show -p Timezone --value 2>/dev/null || echo UTC)" >/dev/null 2>&1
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
echo "Friday $SHOWN is installed and running: Friday in your app menu, or http://127.0.0.1:$PORT"
exec 8>&-  # done: the window opened next would hold the lock for as long as it's open
if $OPEN; then (setsid "$ROOT/friday-open" settings >/dev/null 2>&1 &); fi  # the window outlives this line
