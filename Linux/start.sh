#!/bin/bash
# What Friday's systemd service starts (setup.sh writes the service): first puts in a version the updater left waiting
# (`pending`, written by the server once it has downloaded, checked and unpacked one into updates/), keeping the one
# before as `previous`; puts `previous` back when a new version didn't come up in two starts (`trying`, cleared by
# the server once it answers: core/linux_app.py); then runs the current version's run.sh. Kept beside the versions,
# not in one, so swapping versions never changes what's running.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
# a whole version, as core/linux_app.py's VERSION takes them: four numbers since 16 Dec, the last saying whose line it is
NUMBER='^[0-9]+\.[0-9]+\.[0-9]+(\.[01])?$'
say() { echo "friday: $*" >&2; }  # into the journal: journalctl --user -u friday
repoint() {  # NAME TARGET: $ROOT/NAME points at TARGET, swapped in one step
  ln -sfn "$2" "$ROOT/.$1.new" && mv -Tf "$ROOT/.$1.new" "$ROOT/$1"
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
      repoint current "versions/$version"
      echo 0 > "$ROOT/trying"
      say "updated from ${was#versions/} to $version"
    fi
  else
    say "the update waiting in ${staged:-an unknown place} isn't a whole Friday: kept $(readlink "$ROOT/current")"
  fi
fi

if [ -f "$ROOT/trying" ]; then
  tries="$(cat "$ROOT/trying" 2>/dev/null)"
  [[ "$tries" =~ ^[0-9]+$ ]] || tries=0
  back="$(readlink "$ROOT/previous" 2>/dev/null)"
  if [ "$tries" -ge 2 ] && [ -n "$back" ] && [ -x "$ROOT/$back/run.sh" ]; then
    bad="$(readlink "$ROOT/current")"
    repoint current "$back"
    rm -f "$ROOT/previous" "$ROOT/trying"
    echo "${bad#versions/}" > "$ROOT/failed"  # Settings → Updates says so
    say "${bad#versions/} didn't start twice: back to ${back#versions/}"
  else
    echo $((tries + 1)) > "$ROOT/trying"
  fi
fi
exec "$ROOT/current/run.sh"
