#!/bin/bash
# Installs Friday on this Linux computer, for you alone (22 Dec): run as
#   curl -fsSL https://friday-scheduler.com/linux.sh | bash          or, with no curl:   wget -qO- https://friday-scheduler.com/linux.sh | bash
# The download is checked against its checksum before anything is unpacked; its own setup.sh then installs it in your
# home folder and opens it, and Friday updates itself from there. Written by release/make-install.sh for each version.
set -euo pipefail

VERSION="0.9.0"
SHA256="811da41d8ef670ce1b798c4a4ab161af5e9cb787e887718dbb4e0f641c48232f"
URL="https://friday-scheduler.com/get/Friday-$VERSION-linux-x86_64.tar.gz?via=terminal"

fail() {
  printf '\nFriday wasn'"'"'t installed: %s\n' "$1" >&2
  exit 1
}

install_friday() {
  [ -n "$SHA256" ] || fail "Friday for Linux isn't out right now. Look again at https://friday-scheduler.com."
  [ "$(uname -s)" = Linux ] || fail "This line is for Linux. On a Mac, download Friday from https://friday-scheduler.com."
  [ "$(uname -m)" = x86_64 ] || fail "Friday for Linux needs a 64-bit Intel or AMD computer; this one is $(uname -m)."

  # beside where it goes, not where a Linux keeps passing files: those are often in memory, too small for it (23 Dec)
  local near="${XDG_CACHE_HOME:-$HOME/.cache}"
  mkdir -p "$near" && work="$(mktemp -d "$near/friday.XXXXXX")" || fail "it needs a folder in $near to unpack in."
  trap 'rm -rf "$work"' EXIT
  printf 'Downloading Friday %s for Linux (about 358 MB)...\n' "$VERSION"
  if command -v curl >/dev/null; then
    curl -fL --progress-bar -o "$work/friday.tar.gz" "$URL" || fail "the download didn't finish. Try again."
  elif command -v wget >/dev/null; then
    wget -q --show-progress -O "$work/friday.tar.gz" "$URL" || fail "the download didn't finish. Try again."
  else
    fail "this computer has neither curl nor wget to download it with."
  fi
  found="$(sha256sum "$work/friday.tar.gz" | cut -d' ' -f1)"
  [ "$found" = "$SHA256" ] || fail "the download isn't the one published (its checksum differs). Try again."
  tar -xzf "$work/friday.tar.gz" -C "$work" || fail "it couldn't be unpacked. Is the disk full?"
  "$work"/friday-*/setup.sh </dev/null
}

# Everything runs only once the whole script has arrived: a download cut short runs nothing.
install_friday
