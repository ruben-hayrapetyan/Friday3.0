#!/bin/bash
# Friday's own systemd service (H251–H254): written by setup.sh when Friday is installed, and brought up to date by
# run.sh at every start, so what a new version changes in how Friday runs reaches a Friday installed before it, as
# do the scripts kept beside the versions (start.sh, friday-open, uninstall.sh), which setup.sh alone wrote before.
#
#   service.sh unit ROOT UNIT     prints the service (FRIDAY_PORT, when set, goes in it)
#   service.sh refresh ROOT UNIT  run.sh's: writes the service where it differs and has systemd read it again, and
#                                 puts this version's scripts beside the versions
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

case "${1:-}" in
  unit)
    [ $# -eq 3 ] || { echo "usage: $0 unit ROOT UNIT" >&2; exit 2; }
    unit "$2" "$3"
    ;;
  refresh)
    [ $# -eq 3 ] || { echo "usage: $0 refresh ROOT UNIT" >&2; exit 2; }
    ROOT="$2" UNIT="$3"
    for script in start.sh friday-open uninstall.sh; do  # each swapped in one step: start.sh may be what's running
      if [ -f "$HERE/$script" ] && ! cmp -s "$HERE/$script" "$ROOT/$script"; then
        install -m 0755 "$HERE/$script" "$ROOT/.$script.new" && mv -f "$ROOT/.$script.new" "$ROOT/$script"
      fi
    done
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
    echo "usage: $0 unit|refresh ROOT UNIT" >&2
    exit 2
    ;;
esac
