#!/bin/bash
# Inside a fresh Linux (tests/linux/packages.sh), as root: Friday's package put in, used by a person, taken off.
set -uo pipefail
FILE="$1"
fail() {
  echo "FAIL $*"
  echo "--- what the window said"; tail -25 /home/tester/window.txt 2>/dev/null
  echo "--- the desktop"; tail -5 /home/tester/desktop.jsonl 2>/dev/null
  echo "--- the service"; as journalctl --user -u friday --no-pager -n 25 2>/dev/null | grep -v '"GET'
  exit 1
}
ok() { echo "OK $* ($((SECONDS - T))s)"; T=$SECONDS; }
T=$SECONDS
as() {  # as the person at their desktop
  runuser -u tester -- env HOME=/home/tester XDG_RUNTIME_DIR=/run/user/1001 DISPLAY=:9 XDG_SESSION_TYPE=x11 \
    XDG_CURRENT_DESKTOP=XFCE DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus "$@"
}
until_() { local most=$1; shift; for _ in $(seq 1 $((most * 2))); do "$@" && return 0; sleep 0.5; done; return 1; }
APP=/home/tester/.local/share/friday-app
PY="$APP/current/friday/python/bin/python3.12"
get() { as "$PY" -c "import sys, urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8765/api/q/$1', timeout=5).read().decode())" 2>/dev/null; }
window() { as xwininfo -root -tree 2>/dev/null | grep -q '"Friday": ("friday'; }
no_window() { ! { as xprop -root _NET_CLIENT_LIST | grep -q 0x; }; }
mkfifo /home/tester/ask && chown tester /home/tester/ask
desk() {  # what the desktop answers to this, on one line
  local before; before="$(wc -l </home/tester/desktop.jsonl)"
  echo "$1" >&9
  for _ in $(seq 1 50); do
    sleep 0.1
    tail -n +$((before + 1)) /home/tester/desktop.jsonl | grep -E '"(menu|pressed|wrong)"' | head -1 | grep . && return 0
  done
  return 1
}

case "$FILE" in
  *.deb) apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$FILE" >/tmp/put-in.txt 2>&1 ;;
  *.rpm)
    if command -v zypper >/dev/null; then zypper -n install --no-recommends --allow-unsigned-rpm "$FILE" >/tmp/put-in.txt 2>&1
    else dnf -y install --setopt=install_weak_deps=False "$FILE" >/tmp/put-in.txt 2>&1; fi ;;
esac || { tail -20 /tmp/put-in.txt; fail "the package didn't go in"; }
ok "the package goes in, with what it needs"
desktop-file-validate /usr/share/applications/friday.desktop || fail "its app-menu entry isn't right"
[ ! -e /etc/apparmor.d/friday-window ] || [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ] || fail "an AppArmor profile where nothing needs one"

as Xvfb :9 -screen 0 1360x860x24 >/dev/null 2>&1 &
until_ 20 as xprop -root >/dev/null 2>&1 || fail "no X server"
as xfwm4 --compositor=off >/dev/null 2>&1 &
touch /home/tester/desktop.jsonl && chown tester /home/tester/desktop.jsonl
as python3 /tmp/desktop.py /home/tester/desktop.jsonl </home/tester/ask >/home/tester/desktop.txt 2>&1 &
exec 9>/home/tester/ask
until_ 20 grep -q ready /home/tester/desktop.jsonl || { cat /home/tester/desktop.txt; fail "the desktop didn't start"; }

as /opt/friday/open >/home/tester/window.txt 2>&1 &
until_ 180 window || fail "no window after opening it from the app menu"
foot="$(as xwininfo -name Friday 2>/dev/null | awk '/Absolute upper-left Y/ {y = $NF} /^  Height/ {h = $NF} END {print y + h}')"
{ [ "${foot:-0}" -gt 300 ] && [ "$foot" -le 860 ]; } || fail "its window's foot is at $foot, off the 860-tall screen"
ok "opened from the app menu in its own window, all of it on the screen"
# in a notification: what it prints, nobody who clicked an icon sees (22 Dec, the review)
grep -q "Getting Friday ready" /home/tester/desktop.jsonl || fail "the first open didn't say what it's doing"
until_ 60 as "$PY" "$APP/current/ask.py" ready 8765 || fail "Friday isn't set up for its first start"
[ "$(as systemctl --user is-active friday.service)" = active ] || fail "Friday isn't the person's own service"
until_ 30 grep -q '"icon"' /home/tester/desktop.jsonl || fail "no icon in the top bar"
until_ 20 eval 'desk menu | grep -q "Open Friday"' || fail "the icon has no menu"
desk menu | grep -q '"Quit Friday"' || fail "its menu: $(desk menu)"
ok "its icon and menu, with its own service behind them"

as gio open "friday://add?text=Essay%20draft%202h%20due%20in%204%20days" || fail "nothing opens friday:// links"
until_ 30 eval 'get items | grep -q "Essay draft"' || fail "a friday:// link didn't add its to-do"
ok "a friday:// link adds a to-do"
sleep 3
as sh -c 'xwd -root -silent | convert xwd:- /home/tester/friday.png' || echo "NOTE no picture"

desk "press Quit Friday" >/dev/null || fail "Quit Friday wasn't there to press"
until_ 30 no_window || fail "its window stayed after Quit"
until_ 30 eval '[ "$(as systemctl --user is-active friday.service)" = inactive ]' || fail "Quit left its service on"
as gio launch /home/tester/.local/share/applications/friday.desktop >>/home/tester/window.txt 2>&1 &
until_ 90 window || fail "it doesn't open again from the person's own app-menu entry"
until_ 60 eval 'get items | grep -q "Essay draft"' || fail "the to-do is gone after quitting"
ok "Quit stops it; it opens again with everything there"

case "$FILE" in
  *.deb) DEBIAN_FRONTEND=noninteractive apt-get remove -y friday-planner >/tmp/taken-off.txt 2>&1 ;;
  *.rpm) if command -v zypper >/dev/null; then zypper -n remove friday-planner; else dnf -y remove friday-planner; fi \
    >/tmp/taken-off.txt 2>&1 ;;
esac || { tail -20 /tmp/taken-off.txt; fail "the package didn't come off"; }
until_ 20 no_window || fail "its window stayed after the package was taken off"
[ ! -e /opt/friday ] && [ ! -e "$APP" ] && [ ! -e /home/tester/.local/share/applications/friday.desktop ] || fail "files left behind"
as systemctl --user cat friday.service >/dev/null 2>&1 && fail "its service is still there"
[ -f /home/tester/.local/share/friday/friday.db ] || fail "the person's data went with it"
ok "taken off, with everything but the person's data"
