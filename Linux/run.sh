#!/bin/bash
# Friday's server, this version, as start.sh runs it: the settings the Mac app gives its own (Mac/Sources/Server.swift
# bundledLauncher), with FRIDAY_APP_HOST=linux so the server and the page know there's no Mac app around them.
HERE="$(cd "$(dirname "$0")" && pwd -P)"
ROOT="$(cd "$HERE/../.." && pwd -P)"
set -a
# shellcheck disable=SC1091  # written by Linux/build.sh: FRIDAY_APP_VERSION, FRIDAY_APP_BUILD, FRIDAY_UPDATE_FEED
. "$HERE/app.env"
set +a
export FRIDAY_APP_HOST=linux FRIDAY_APP_PATH="$ROOT" FRIDAY_UPDATE_DIR="$ROOT/updates"
export NUMBA_CPU_NAME=generic PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export NUMBA_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/friday/planner"
exec "$HERE/friday/python/bin/python3.12" -m friday.server.main serve ${FRIDAY_PORT:+--port "$FRIDAY_PORT"}
