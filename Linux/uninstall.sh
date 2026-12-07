#!/bin/bash
# Takes Friday off this computer: its service, its app-menu entry and its files in ~/.local/share/friday-app. Your
# data (~/.local/share/friday, ~/.config/friday) stays, so installing again picks up where you were.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
UNIT="${FRIDAY_UNIT:-friday}"
case "$ROOT" in
  */friday-app | */friday-app-*) ;;
  *) echo "Not uninstalling from $ROOT: it isn't Friday's folder" >&2; exit 1 ;;
esac
if command -v systemctl >/dev/null; then
  systemctl --user disable --now "$UNIT.service" >/dev/null 2>&1
  rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$UNIT.service"
  systemctl --user daemon-reload >/dev/null 2>&1
fi
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/$UNIT.desktop"
rm -r -- "$ROOT"
echo "Friday is uninstalled. Your data is still in ${FRIDAY_DATA_DIR:-$HOME/.local/share/friday}."
