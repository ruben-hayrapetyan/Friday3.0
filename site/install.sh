#!/bin/sh
# Installs Friday on this Mac from the site, with no warning from macOS: run as
#   curl -fsSL https://friday-scheduler.com/install.sh | sh
# macOS checks only what a browser downloads, so Friday fetched here opens like any app. The disk image is checked
# against its checksum before anything is installed. Written by release/make-install.sh for each version.
#
# FRIDAY_INSTALL_DIR puts Friday somewhere other than /Applications (a Mac account that can't write there gets
# ~/Applications without it).
set -eu

VERSION="0.9.0"
SHA256="7cb37e486a9862444743895876b4fbdd92fc028e172869f8370da7a12e83320d"
URL="https://friday-scheduler.com/get/Friday-$VERSION.dmg"

fail() {
  printf '\nFriday wasn'"'"'t installed: %s\n' "$1" >&2
  exit 1
}

install_friday() {
  [ "$(uname -s)" = Darwin ] || fail "Friday is a Mac app for now."
  [ "$(uname -m)" = arm64 ] || fail "Friday needs a Mac with Apple silicon (M1 or newer)."
  major="$(sw_vers -productVersion | cut -d. -f1)"
  [ "$major" -ge 14 ] || fail "Friday needs macOS 14 or later; this Mac has $(sw_vers -productVersion)."

  target="${FRIDAY_INSTALL_DIR:-/Applications}"
  if [ -z "${FRIDAY_INSTALL_DIR:-}" ] && [ ! -w /Applications ]; then target="$HOME/Applications"; fi
  mkdir -p "$target" || fail "can't make $target."
  app="$target/Friday.app"
  if pgrep -f "$app/Contents/MacOS/Friday" >/dev/null 2>&1; then
    fail "Friday is open. Quit it (Friday → Quit Friday), then run this again. Your data stays as it is."
  fi
  # before the download: this one couldn't be replaced (24 Dec, the audit: a list of "Permission denied", after it)
  if [ -d "$app/Contents" ] && [ ! -w "$app/Contents" ]; then
    fail "the Friday in $target belongs to another account on this Mac. Remove it there, or set FRIDAY_INSTALL_DIR."
  fi

  work="$(mktemp -d)"
  mount="$work/disk"
  # a disk image something still holds (Spotlight, Finder) is let go of by force, so the folder holding it goes too
  trap 'hdiutil detach -quiet "$mount" 2>/dev/null || hdiutil detach -quiet -force "$mount" 2>/dev/null || true; rm -rf "$work"' EXIT

  printf 'Downloading Friday %s (about 240 MB)...\n' "$VERSION"
  curl -fL --progress-bar -o "$work/Friday.dmg" "$URL?via=terminal" || fail "the download didn't finish. Try again."
  found="$(shasum -a 256 "$work/Friday.dmg" | cut -d' ' -f1)"
  [ "$found" = "$SHA256" ] || fail "the download isn't the file the site published (its checksum differs)."

  printf 'Installing it in %s...\n' "$target"
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$mount" "$work/Friday.dmg" </dev/null \
    || fail "the disk image wouldn't open."
  # beside the old copy first, so a failed copy leaves the Friday you have; file times kept (the compiled planner
  # inside is checked against them)
  # a copy left from a run cut short is cleared first: copied into, it became a mix of two versions
  rm -rf "$app.new"
  ditto "$mount/Friday.app" "$app.new" || fail "couldn't copy Friday into $target."
  if [ -d "$app" ] && ! rm -r "$app" 2>/dev/null; then
    rm -rf "$app.new"
    fail "couldn't take away the old Friday in $target. Move it to the Trash, then run this again."
  fi
  mv "$app.new" "$app"

  printf 'Friday %s is installed. Opening it...\n' "$VERSION"
  open "$app"
}

# Everything runs only once the whole script has arrived: a download cut short runs nothing.
install_friday
