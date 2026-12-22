#!/bin/bash
# Friday's own systemd service (H251–H254): written by setup.sh when Friday is installed, and brought up to date by
# run.sh at every start, so what a new version changes in how Friday runs reaches a Friday installed before it, as
# do the scripts kept beside the versions (start.sh, friday-open, uninstall.sh), which setup.sh alone wrote before.
#
#   service.sh unit ROOT UNIT     prints the service (FRIDAY_PORT, when set, goes in it)
#   service.sh menu ROOT UNIT     writes Friday's entry in the app menu, and its icon
#   service.sh refresh ROOT UNIT  run.sh's: writes the service where it differs and has systemd read it again, and
#                                 puts this version's scripts beside the versions,
#                                 and its app-menu entry in place (22 Dec: the window's; one installed before had
#                                 the browser's)
#
# Started again after a crash, and when Friday's updater asks: it ends with 75 once a new version waits, and start.sh
# puts it in. Stopped any other way (kill, kill -9, Ctrl-C, systemctl --user stop), it stays stopped until the app
# menu's Friday or the next login starts it (7 Dec, the user: "every time a user tries to kill the process it
# regenerates, the server should not be like that, it should be able to be killed and started").
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)"

unit() {  # ROOT UNIT
  printf '%s\n' "[Unit]" "Description=Friday, your week planned" "" "[Service]" "ExecStart=\"$1/start.sh\"" \
    "Environment=FRIDAY_UNIT=$2"
  [ -z "${FRIDAY_PORT:-}" ] || echo "Environment=FRIDAY_PORT=$FRIDAY_PORT"
  cat <<'EOF'
# Started again after a crash, and when Friday's updater ends with 75 (a new version waits: start.sh puts it in).
# Stopped any other way (kill, kill -9, systemctl --user stop), it stays stopped until it's opened or the next login.
Restart=on-failure
RestartForceExitStatus=75
SuccessExitStatus=SIGKILL
RestartSec=2

[Install]
WantedBy=default.target
EOF
}

menu() {  # ROOT UNIT
  local apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  local file="$apps/$2.desktop" want
  # friday:// links come here; StartupWMClass is the window's, so the desktop shows it under this entry's icon
  want="[Desktop Entry]
Type=Application
Name=Friday
Comment=Your week, planned
Exec=\"$1/friday-open\" %u
Icon=$1/friday.png
Terminal=false
Categories=Office;Calendar;
MimeType=x-scheme-handler/friday;
StartupWMClass=$2"
  cmp -s "$HERE/friday.png" "$1/friday.png" || install -m 0644 "$HERE/friday.png" "$1/friday.png"
  [ "$want" != "$(cat "$file" 2>/dev/null)" ] || return 0
  mkdir -p "$apps"
  printf '%s\n' "$want" > "$file.new" && mv -f "$file.new" "$file"
  command -v update-desktop-database >/dev/null && update-desktop-database "$apps" >/dev/null 2>&1
  return 0
}

case "${1:-}" in
  unit)
    [ $# -eq 3 ] || { echo "usage: $0 unit ROOT UNIT" >&2; exit 2; }
    unit "$2" "$3"
    ;;
  menu)
    [ $# -eq 3 ] || { echo "usage: $0 menu ROOT UNIT" >&2; exit 2; }
    menu "$2" "$3"
    ;;
  refresh)
    [ $# -eq 3 ] || { echo "usage: $0 refresh ROOT UNIT" >&2; exit 2; }
    ROOT="$2" UNIT="$3"
    for script in start.sh friday-open uninstall.sh; do  # each swapped in one step: start.sh may be what's running
      if [ -f "$HERE/$script" ] && ! cmp -s "$HERE/$script" "$ROOT/$script"; then
        install -m 0755 "$HERE/$script" "$ROOT/.$script.new" && mv -f "$ROOT/.$script.new" "$ROOT/$script"
      fi
    done
    # only where it is already: one a person took out of their menu stays out
    [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/$UNIT.desktop" ] || menu "$ROOT" "$UNIT"
    FILE="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$UNIT.service"
    [ -f "$FILE" ] || exit 0  # no service (installed without systemd, or taken off): nothing to bring up to date
    WANT="$(unit "$ROOT" "$UNIT")"
    if [ "$WANT" != "$(cat "$FILE")" ]; then
      printf '%s\n' "$WANT" > "$FILE.new" && mv -f "$FILE.new" "$FILE"
      systemctl --user daemon-reload 2>/dev/null || true
      echo "friday: its service brought up to date" >&2
    fi
    ;;
  *)
    echo "usage: $0 unit|menu|refresh ROOT UNIT" >&2
    exit 2
    ;;
esac
