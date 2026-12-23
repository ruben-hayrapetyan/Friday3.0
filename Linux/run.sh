#!/bin/bash
# Friday's server, this version, as start.sh runs it: the settings the Mac app gives its own (Mac/Sources/Server.swift
# bundledLauncher), with FRIDAY_APP_HOST=linux so the server and the page know there's no Mac app around them.
HERE="$(cd "$(dirname "$0")" && pwd -P)"
ROOT="$(cd "$HERE/../.." && pwd -P)"
# what this version changes in how Friday runs reaches a Friday installed before it: its service, and the scripts
# beside the versions (service.sh)
[ -x "$HERE/service.sh" ] && "$HERE/service.sh" refresh "$ROOT" "${FRIDAY_UNIT:-friday}"
set -a
# shellcheck disable=SC1091  # written by Linux/build.sh: FRIDAY_APP_VERSION, FRIDAY_APP_BUILD, FRIDAY_UPDATE_FEED
. "$HERE/app.env"
set +a
export FRIDAY_APP_HOST=linux FRIDAY_APP_PATH="$ROOT" FRIDAY_UPDATE_DIR="$ROOT/updates"
# your own Python settings and packages aren't Friday's: a PYTHONPATH in ~/.profile reaches the service too (23 Dec)
unset PYTHONPATH PYTHONHOME
export NUMBA_CPU_NAME=generic PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export NUMBA_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/friday/planner"
# yours, wherever it is: 8765, or the port it moved to beside another person's Friday or another program (ask.py)
PORT="${FRIDAY_PORT:-$("$HERE/friday/python/bin/python3.12" "$HERE/ask.py" port "$ROOT")}"
# -P: systemd starts this in your home folder, whose random.py or calendar.py would be taken for Python's (23 Dec)
exec "$HERE/friday/python/bin/python3.12" -P -m friday.server.main serve ${PORT:+--port "$PORT"}
