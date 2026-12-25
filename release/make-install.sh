#!/bin/bash
# The site's install scripts for a version: release/install-template.sh with the version, the disk
# image's checksum and the site's address filled in, written to site/install.sh; and release/linux-template.sh, with
# the Linux download's, to site/linux.sh (22 Dec), which says there's none for a version without one.
#
#   release/make-install.sh VERSION [SITE]     SITE defaults to the domain (H156)
set -euo pipefail
VERSION="$1"
SITE="${2:-https://friday-scheduler.com}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
DMG="$HERE/site/downloads/Friday-$VERSION.dmg"
[ -f "$DMG" ] || { echo "No $DMG: make the disk image first (release/make-dmg.sh)" >&2; exit 1; }
SHA="$(sha256sum "$DMG" 2>/dev/null || shasum -a 256 "$DMG")"
SHA="${SHA%% *}"
sed -e "s|@VERSION@|$VERSION|g" -e "s|@SHA256@|$SHA|g" -e "s|@SITE@|${SITE%/}|g" \
  "$HERE/release/install-template.sh" > "$HERE/site/install.sh"
echo "$HERE/site/install.sh"
TAR="$HERE/site/downloads/Friday-$VERSION-linux-x86_64.tar.gz" LINUX_SHA="" LINUX_SIZE=0
if [ -f "$TAR" ]; then
  LINUX_SHA="$(sha256sum "$TAR" 2>/dev/null || shasum -a 256 "$TAR")"
  LINUX_SHA="${LINUX_SHA%% *}"
  LINUX_SIZE=$((($(wc -c < "$TAR") + 500000) / 1000000))
fi
sed -e "s|@VERSION@|$VERSION|g" -e "s|@LINUX_SHA256@|$LINUX_SHA|g" -e "s|@LINUX_SIZE@|$LINUX_SIZE|g" \
  -e "s|@SITE@|${SITE%/}|g" "$HERE/release/linux-template.sh" > "$HERE/site/linux.sh"
echo "$HERE/site/linux.sh"
