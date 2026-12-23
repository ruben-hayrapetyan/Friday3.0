#!/bin/bash
# Friday for Linux's real window, on a made-up desktop (22 Dec): Electron with Linux/window in it, on an X server and a
# message bus of its own, against a Friday that answers what the test says (tests/linux/window/run.mjs). It checks what a
# person would see: the window and its place, the icon and its menu, notifications, keys from any app, links, closing,
# quitting, a new version. Nothing of the computer's own Friday, desktop or home folder is touched.
#
#   tests/linux/window.sh
#
# Run on debian, from the repo: remote-run -o tests/linux/results -- tests/linux/window.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
WORK="$(mktemp -d "${TMPDIR:-/var/tmp}/friday-window.XXXXXX")"
trap 'rm -r "$WORK"' EXIT
mkdir -p "$HERE/results"
"$REPO/Linux/window.sh" "$WORK/window" || exit 1
export WAYLAND_DISPLAY='' XDG_SESSION_TYPE=x11 XDG_CURRENT_DESKTOP=XFCE

# Each part on a desktop of its own, side by side, so the whole takes as long as its longest (notifications: a minute)
part() {  # NUMBER NAME
  local work="$WORK/parts/$2" window="$WORK/window"
  mkdir -m 0700 -p "$work" "$work/run"
  WORK="$work" WINDOW="$window" PART="$2" DEBUG_PORT=$((9330 + $1)) XDG_RUNTIME_DIR="$work/run" \
    timeout -k 5 240 xvfb-run -a -e /dev/null -s "-screen 0 1600x1000x24" dbus-run-session -- \
    node "$HERE/window/run.mjs" >"$HERE/results/window-$2.txt" 2>"$work/err.txt"
  local code=$?
  [ $code = 0 ] || grep -v "dbus-daemon" "$work/err.txt" | tail -15 >>"$HERE/results/window-$2.txt"
  [ $code != 124 ] && [ $code != 137 ] || echo "FAIL not over within 4 minutes" >>"$HERE/results/window-$2.txt"
  echo $code >"$work/exit"
}
PARTS="${PARTS:-bar keys telling staying opening}"
n=0
for p in $PARTS; do
  n=$((n + 1))
  part $n "$p" &
  sleep 0.5  # xvfb-run -a picks a free display by looking: two at the same instant pick the same
done
wait
failed=0
for p in $PARTS; do
  echo "== $p"
  cat "$HERE/results/window-$p.txt"
  [ "$(cat "$WORK/parts/$p/exit" 2>/dev/null)" = 0 ] || failed=1
done
[ $failed = 0 ] && echo "The window passed." || echo "The window failed."
exit $failed
