#!/bin/bash
# Takes Friday off this computer: its window, service, app-menu entry and files in ~/.local/share/friday-app. Your
# data (~/.local/share/friday, ~/.config/friday) stays, so installing again picks up where you were.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
UNIT="${FRIDAY_UNIT:-friday}"
case "$ROOT" in
  */friday-app | */friday-app-*) ;;
  *) echo "Not uninstalling from $ROOT: it isn't Friday's folder" >&2; exit 1 ;;
esac
# its window first, so it doesn't start the service again; only this Friday's
windows() { pgrep -u "$(id -u)" -f "^$ROOT/(current|versions/[^/]+)/window/friday-window"; }
# the window itself: its helpers, of the same name, end with it (they went first and it fell over, 22 Dec)
for pid in $(windows); do
  case "$(ps -ww -o args= -p "$pid")" in *" --type="*) ;; *) kill "$pid" 2>/dev/null ;; esac
done
for _ in $(seq $((${FRIDAY_PATIENCE:-10} * 5))); do windows >/dev/null || break; sleep 0.2; done
for pid in $(windows); do kill -9 "$pid" 2>/dev/null; done
if command -v systemctl >/dev/null; then
  systemctl --user disable --now "$UNIT.service" >/dev/null 2>&1
  rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$UNIT.service"
  systemctl --user daemon-reload >/dev/null 2>&1
fi
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/$UNIT.desktop"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
rm -f "$CONFIG/autostart/$UNIT-window.desktop"
[ -d "$CONFIG/$UNIT-window" ] && rm -r -- "${CONFIG:?}/$UNIT-window"  # the window's place and its browser's cache
rm -r -- "$ROOT"
echo "Friday is uninstalled. Your data is still in ${FRIDAY_DATA_DIR:-$HOME/.local/share/friday}."
