#!/bin/bash
# What Friday's systemd service starts (setup.sh writes the service): first puts in a version the updater left waiting
# (`pending`, written by the server once it has downloaded, checked and unpacked one into updates/), keeping the one
# before as `previous`; puts `previous` back when a new version didn't come up in two starts (`trying`, cleared by
# the server once it answers: core/linux_app.py); then runs the current version's run.sh. Kept beside the versions,
# not in one, so swapping versions never changes what's running.
#
# Your data goes back with it (24 Dec, the user's answer: a new version had changed it by then): a copy is kept from
# before the new version's first start, and brought back by the one before, whose Python does both (core/data_copy.py).
# Cut short anywhere, by the power or a shutdown, the next start goes on from there; a full disk stops none of it.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
# a whole version, as core/linux_app.py's VERSION takes them: four numbers since 16 Dec, the last saying whose line it is
NUMBER='^[0-9]+\.[0-9]+\.[0-9]+(\.[01])?$'
unset PYTHONPATH PYTHONHOME  # yours, not Friday's Python's (as run.sh)
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
say() { echo "friday: $*" >&2; }  # into the journal: journalctl --user -u friday
repoint() {  # NAME TARGET: $ROOT/NAME points at TARGET, swapped in one step
  ln -sfn "$2" "$ROOT/.$1.new" && mv -Tf "$ROOT/.$1.new" "$ROOT/$1"
}
note() {  # NAME WORD: $ROOT/NAME says WORD, written in one step; on a full disk as what a link points at, which takes no
  # room (24 Dec: the count of a version's starts was written as nothing there, so it was tried for ever)
  { echo "$2" > "$ROOT/.$1.new"; } 2>/dev/null || { rm -f "$ROOT/.$1.new"; ln -s "$2" "$ROOT/.$1.new"; }
  mv -Tf "$ROOT/.$1.new" "$ROOT/$1"
}
noted() { readlink "$ROOT/$1" 2>/dev/null || cat "$ROOT/$1" 2>/dev/null; }
data() {  # copy|back VERSION: your data as it was before VERSION; it says in the journal what it couldn't do
  "$ROOT/previous/friday/python/bin/python3.12" -P -m friday.core.data_copy "$1" "$2"
}

if [ -f "$ROOT/pending" ]; then
  staged="$(cat "$ROOT/pending")"
  rm -f "$ROOT/pending"
  version="$(tr -d '[:space:]' < "$staged/VERSION" 2>/dev/null)"
  case "$staged" in "$ROOT/updates/"*) ;; *) staged="" ;; esac  # only what the updater unpacked
  if [ -n "$staged" ] && [[ "$version" =~ $NUMBER ]] && [ -x "$staged/friday/python/bin/python3.12" ] \
    && [ -x "$staged/run.sh" ]; then
    was="$(readlink "$ROOT/current")"
    rm -rf "${ROOT:?}/versions/$version"
    if mv "$staged" "$ROOT/versions/$version"; then
      [ "$was" != "versions/$version" ] && repoint previous "$was"
      note trying 0  # before it's the current one: cut short in between, it would never be put back
      repoint current "versions/$version"
      say "updated from ${was#versions/} to $version"
    fi
  else
    say "the update waiting in ${staged:-an unknown place} isn't a whole Friday: kept $(readlink "$ROOT/current")"
  fi
fi

if [ -e "$ROOT/trying" ] || [ -L "$ROOT/trying" ]; then
  tries="$(noted trying)"
  [[ "$tries" =~ ^[0-9]+$ ]] || tries=0
  now="$(readlink "$ROOT/current")"
  back="$(readlink "$ROOT/previous" 2>/dev/null)"
  if [ "$back" = "$now" ]; then  # a start cut short had put one back, or hadn't yet put one in
    rm -f "$ROOT/previous" "$ROOT/trying"
  elif [ -z "$back" ] || [ ! -x "$ROOT/$back/run.sh" ]; then  # nothing to go back to
    note trying $((tries + 1))
  elif [ "$tries" -ge 2 ]; then
    data back "${now#versions/}"
    note failed "${now#versions/}"  # Settings → Updates says so, and how your data stands
    repoint current "$back"
    rm -f "$ROOT/previous" "$ROOT/trying"
    say "${now#versions/} didn't start twice: back to ${back#versions/}"
  else
    [ "$tries" -gt 0 ] || data copy "${now#versions/}"
    note trying $((tries + 1))
  fi
fi
exec "$ROOT/current/run.sh"
