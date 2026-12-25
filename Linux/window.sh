#!/bin/bash
# Friday for Linux's window (22 Dec, approved: UI/linux-app): Electron, as its makers publish it, with Friday's own few
# files (Linux/window) in it.
#
#   Linux/window.sh FOLDER     makes FOLDER, its program friday-window (Linux/build.sh calls it)
#
# Electron's download is kept in ~/.cache/electron, where its own tools keep theirs, and checked every time against the
# checksum below, from the release's SHASUMS256.txt. To move to a newer one: change both lines and run
# tests/linux/window.sh. Newer ones carry Chrome's security fixes, so keep it current with each release of Friday.
set -euo pipefail

ELECTRON=45.8.2
SHA256=fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3

OUT="$1"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
FILE="electron-v$ELECTRON-linux-x64.zip"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/electron"
right() { echo "$SHA256  $CACHE/$FILE" | sha256sum -c --status 2>/dev/null; }
if ! right; then
  echo "==> Fetching Electron $ELECTRON"
  mkdir -p "$CACHE"
  curl -fsSL --retry 3 -o "$CACHE/$FILE.part" \
    "https://github.com/electron/electron/releases/download/v$ELECTRON/$FILE"
  mv "$CACHE/$FILE.part" "$CACHE/$FILE"
  right || { echo "Electron's download isn't the one expected: its checksum differs" >&2; exit 1; }
fi

echo "==> Making the window"
[ -e "$OUT" ] && rm -r "$OUT"
mkdir -p "$OUT"
python3 -I - "$CACHE/$FILE" "$OUT" <<'EOF'
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as electron:
    for part in electron.infolist():
        # Friday speaks English only, and brings its own app in place of Electron's sample
        if part.filename.startswith("locales/") and part.filename != "locales/en-US.pak":
            continue
        if part.filename != "resources/default_app.asar":
            electron.extract(part, sys.argv[2])
EOF
mv "$OUT/electron" "$OUT/friday-window"
# chrome-sandbox isn't Friday's way to a sandbox (it needs root's own bit set, which one person's install can't): Chrome
# uses the kernel's user namespaces, and where a Linux forbids those Friday opens in the browser (friday-open)
rm "$OUT/chrome-sandbox"
chmod 0755 "$OUT/friday-window" "$OUT/chrome_crashpad_handler"
APP="$OUT/resources/app"
mkdir -p "$APP"
install -m 0644 "$REPO"/Linux/window/*.js "$REPO"/Linux/window/*.cjs "$REPO"/Linux/window/*.html \
  "$REPO"/Linux/window/package.json "$APP/"
install -m 0644 "$REPO/site/images/icon.png" "$APP/friday.png"
echo "    $(du -sh "$OUT" | cut -f1) $OUT"
