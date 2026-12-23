#!/bin/bash
# Your Friday as everyone gets it: the packaged Mac app, with Friday's
# server, its own Python, the website and the compiled planner inside (Mac/build.sh, Mac/bundle.sh), installed in
# /Applications and opened. Your data stays in ~/.local/share/friday. The app reads nothing in this repo, which lives
# in ~/Downloads, where macOS asks about every read (29 Oct: "“Friday Test.app” would like to access files in your
# Downloads folder... they keep coming").
#
#   scripts/deploy.sh               build the app and install it, restarting Friday
#   scripts/deploy.sh --no-restart  build the app into Mac/build only; Friday keeps running what it has
#
# The `friday` command (the CLI assistants use) and fridayd are installed too, as a copy in ~/.local/bin, with the
# website beside fridayd.
set -euo pipefail
export FRIDAY_GOOGLE_CLIENT=1  # your Friday keeps Google's own connection; downloads don't carry it (C77)

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RESTART=true
for arg in "$@"; do
  case "$arg" in
    --no-restart) RESTART=false ;;
    *) echo "usage: $0 [--no-restart]" >&2; exit 2 ;;
  esac
done

# The friday command, and fridayd with the website beside it (<prefix>/share/friday/web, where the server looks):
# Friday Test builds older than the packaged app still run ~/.local/bin/fridayd (6 Nov: without the website there,
# Friday Test showed nothing). $1: what has happened to the app by now, said when this fails (23 Dec, the audit: uv's
# words were thrown away, so a deploy could end here without a word about why, or that the app itself was in).
install_command() {
  echo "==> Installing the friday command and fridayd as a copy"
  local said prefix
  said="$(uv tool install --force --reinstall "$REPO" 2>&1)" || {
    printf '%s\n' "$said" | tail -20 >&2
    echo "The app is $1, but the friday command isn't: uv couldn't install it (above)." >&2
    exit 1
  }
  prefix="$(uv tool dir)/friday"
  mkdir -p "$prefix/share/friday"
  ditto "$REPO/web/dist" "$prefix/share/friday/web"
}

if ! $RESTART; then
  "$REPO/Mac/build.sh"
  install_command built
  echo "Built Mac/build/Friday.app; Friday keeps running what it has."
  exit 0
fi
"$REPO/Mac/build.sh" --install  # builds the website first
install_command installed
up=false
for _ in $(seq 1 240); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' 127.0.0.1:8765/api/q/status)" = "200" ] && up=true && break
  sleep 0.5
done
if ! $up; then
  echo "Friday didn't answer within two minutes; open it again." >&2
  exit 1
fi
echo "Done."
