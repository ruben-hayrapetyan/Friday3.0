#!/bin/bash
# Friday for Linux as test users download it (H251–H254): one file, Linux/build/Friday-VERSION-linux-x86_64.tar.gz,
# holding Friday's server with its own Python (Linux/bundle.sh) and the scripts that install it for one person
# (setup.sh), start it from systemd (start.sh, run.sh) and open it (friday-open) in its own window (Linux/window.sh).
# Built on Linux x86_64; from the Mac, on debian:
#
#   remote-run -o Linux/build -- Linux/build.sh       scripts/prepare-release.sh does this for a release
#
#   Linux/build.sh [--feed URL]   the update feed: the site's (https://friday-scheduler.com/updates.json) unless given
#
# The web app is built here unless FRIDAY_WEB_BUILT=1 says web/dist is this commit's already.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
FEED="https://friday-scheduler.com/updates.json"
while [ $# -gt 0 ]; do
  case "$1" in
    --feed) FEED="$2"; shift 2 ;;
    *) echo "usage: $0 [--feed URL]" >&2; exit 2 ;;
  esac
done
VERSION="$(tr -d '[:space:]' < "$REPO/VERSION")"
# the whole number (16 Dec: four, the last saying whose line it is; three from before the lines)
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(\.[01])?$ ]] || { echo "VERSION isn't a version: $VERSION" >&2; exit 1; }
BUILD="$(date -u +%Y%m%dT%H%M%SZ)-$$"
OUT="$REPO/Linux/build"
NAME="friday-$VERSION"
STAGE="$OUT/$NAME"
FILE="Friday-$VERSION-linux-x86_64.tar.gz"
rm -rf "$STAGE" "${OUT:?}/$FILE" "$OUT/$FILE.sha256"
mkdir -p "$STAGE"

if [ "${FRIDAY_WEB_BUILT:-}" != 1 ]; then
  echo "==> Building the web app"
  (cd "$REPO/web" && npx --yes pnpm@10.12.1 install --frozen-lockfile --silent && npx --yes pnpm@10.12.1 build >/dev/null)
fi

export FRIDAY_GOOGLE_CLIENT="${FRIDAY_GOOGLE_CLIENT:-1}"  # H253: Linux test users sign in with Google
"$REPO/Linux/bundle.sh" "$STAGE"

"$REPO/Linux/window.sh" "$STAGE/window"

echo "==> Adding the scripts that install and run it"
for script in setup.sh start.sh run.sh service.sh friday-open allow-window.sh uninstall.sh; do
  install -m 0755 "$REPO/Linux/$script" "$STAGE/$script"
done
install -m 0644 "$REPO/Linux/ask.py" "$REPO/Linux/calendars.py" "$STAGE/"
install -m 0644 "$REPO/site/images/icon.png" "$STAGE/friday.png"
printf '%s\n' "$VERSION" > "$STAGE/VERSION"
# what run.sh gives the server: its version and build, and where it looks for updates (commands/updates.py)
cat > "$STAGE/app.env" <<EOF
FRIDAY_APP_VERSION=$VERSION
FRIDAY_APP_BUILD=$BUILD
FRIDAY_UPDATE_FEED=$FEED
EOF

echo "==> Packing $FILE"
tar --sort=name --owner=0 --group=0 --numeric-owner -C "$OUT" -czf "$OUT/$FILE" "$NAME"
(cd "$OUT" && sha256sum "$FILE" > "$FILE.sha256")
rm -rf "$STAGE"
echo "    $(du -h "$OUT/$FILE" | cut -f1) $OUT/$FILE"
