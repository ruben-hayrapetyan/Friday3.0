#!/bin/bash
# Whether a Friday.app starts on this Mac (25 Dec, the user: "there shouldn't be a version that doesn't start on a mac"):
# asked before a version is sent to the hub (scripts/prepare-release.sh) and before yours is replaced (Mac/build.sh
# --install). The app's own program tries it (Sources/Tryout.swift), with no window: as someone new gets it, then on a
# copy of the data the Friday on this Mac has, if there is any. That data is only read, and the copy is gone afterwards.
#
#   Mac/try.sh PATH/Friday.app       0 when it starts; else 1, and why
set -euo pipefail
APP="${1:?the Friday.app to try}"
# one that doesn't know --try would open its window instead
[ -f "$APP/Contents/Resources/friday/python/lib/python3.12/site-packages/friday/server/tryout.py" ] \
  || { echo "This Friday has nothing to try it with: friday/server/tryout.py isn't in it" >&2; exit 1; }
WORK="$(mktemp -d)"
trap 'rm -r "$WORK"' EXIT

starts() {  # what it's tried on, then what is set for it
  local on="$1" code=0
  shift
  # a server that hangs is given up on by the trial itself, in a minute and a half; this is for a program that does
  env -u FRIDAY_DATA_DIR -u FRIDAY_CONFIG "$@" /usr/bin/perl -e 'alarm 300; exec @ARGV or die "$!\n"' \
    "$APP/Contents/MacOS/Friday" --try || code=$?
  if [ "$code" = 0 ]; then echo "    It starts on $on"; return; fi
  if [ "$code" = 3 ]; then echo "It couldn't be tried on $on (above)" >&2; else echo "It doesn't start on $on (above)" >&2; fi
  exit 1
}

mkdir "$WORK/new"
starts "a new user's data" FRIDAY_DATA_DIR="$WORK/new" FRIDAY_CONFIG="$WORK/new/friday.toml"
if [ -f "$HOME/.local/share/friday/friday.db" ] || [ -f "$HOME/Library/Application Support/Friday/friday.db" ]; then
  starts "a copy of this Mac's data"  # the app finds which, as it does when it opens
fi
