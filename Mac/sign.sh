#!/bin/bash
# Signs Friday.app for downloading: every compiled file in it with your Developer ID, under the
# hardened runtime and with a secure timestamp, as Apple's notarizing requires; innermost first, the app last.
#
#   Mac/sign.sh APP [IDENTITY]
#
# IDENTITY: the certificate's name, else FRIDAY_SIGN_IDENTITY, else the one "Developer ID Application" certificate in
# your keychain. "-" signs ad hoc under the hardened runtime, to try the app's entitlements on this Mac (no
# timestamp, not notarizable). Only names are used here: the certificate's key stays in your keychain.
set -euo pipefail

APP="${1:?usage: Mac/sign.sh APP [IDENTITY]}"
HERE="$(cd "$(dirname "$0")" && pwd)"
IDENTITY="${2:-${FRIDAY_SIGN_IDENTITY:-}}"
die() { echo "Not signed: $1" >&2; exit 1; }
[ -d "$APP/Contents/MacOS" ] || die "no app at $APP"
# A development profile (build.sh --install's, for this Mac) lists this Mac's devices and links to your iCloud's test
# side: never in a download (C145).
if [ -f "$APP/Contents/embedded.provisionprofile" ] && LC_ALL=C grep -aq "<key>ProvisionedDevices</key>" "$APP/Contents/embedded.provisionprofile"; then
  die "$APP carries a development profile, for this Mac only: build it again with Mac/build.sh (no --install)"
fi

if [ -z "$IDENTITY" ]; then
  FOUND="$(security find-identity -v -p codesigning | sed -n 's/.*"\(Developer ID Application: .*\)"$/\1/p' | sort -u)"
  [ -n "$FOUND" ] || die "no Developer ID Application certificate in your keychain: make one in Xcode → Settings → Accounts → Manage Certificates → + → Developer ID Application, then run this again"
  [ "$(printf '%s\n' "$FOUND" | wc -l | tr -d ' ')" = 1 ] || die "more than one Developer ID: name one in FRIDAY_SIGN_IDENTITY"
  IDENTITY="$FOUND"
fi
# quiet unless it fails ("replacing existing signature" for every file otherwise)
sign() { local said; said="$(codesign --force --sign "$IDENTITY" --options runtime "${STAMP[@]}" "$@" 2>&1)" || die "$said"; }

# Every Mach-O file, programs apart from libraries (the programs get entitlements), found by their first bytes.
LIST="$(mktemp)"
trap 'rm -f "$LIST" "$LIST".*' EXIT
PYTHON_ENTITLEMENTS="$HERE/entitlements/python.plist"
STAMP=(--timestamp)
if [ "$IDENTITY" = - ]; then
  # Ad hoc has no Team ID, and the hardened runtime loads only libraries of the program's own team: a try-out on this
  # Mac lets Python load them (a Developer ID signs them all with your team, so a download never needs this).
  STAMP=(--timestamp=none)
  PYTHON_ENTITLEMENTS="$LIST.plist"
  cp "$HERE/entitlements/python.plist" "$PYTHON_ENTITLEMENTS"
  /usr/libexec/PlistBuddy -c "Add :com.apple.security.cs.disable-library-validation bool true" "$PYTHON_ENTITLEMENTS"
fi
# Your iPhone (C145; 14 Dec, the user: "ok lets do that"): your Friday, signed with a Developer ID, links through
# iCloud's Production side, as the iPhone app from the App Store does: its Developer ID profile (Mac/provision.sh keeps
# it in Mac/profiles/) embedded and iCloud's entitlements added to the app's, once Mac/profile_check.py finds the profile
# fits (macOS stops an app at launch whose profile doesn't). Never ad hoc (no team: macOS would stop it), nor another
# app (Friday Test links in Development, from build.sh).
APP_ENTITLEMENTS="$HERE/entitlements/app.plist"
BUNDLE="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Contents/Info.plist" 2>/dev/null || true)"
PROFILE=""
CERT=""
if [ "$IDENTITY" != - ] && [ "$BUNDLE" = com.rubenhayrapetyan.friday.web ]; then
  PROFILE="${FRIDAY_PROFILE:-$HERE/profiles/Friday.provisionprofile}"
  [ -f "$PROFILE" ] || die "no Developer ID profile at $PROFILE for your iPhone's link: run Mac/provision.sh"
  CERT="$(security find-certificate -c "$IDENTITY" -Z 2>/dev/null | sed -n 's/^SHA-1 hash: //p' | head -1 || true)"
  said="$(python3 -I "$HERE/profile_check.py" "$PROFILE" "$BUNDLE" "$HERE/entitlements/friday-icloud.plist" "$CERT")" \
    || die "$PROFILE won't do for a download: $said"
  cp "$PROFILE" "$APP/Contents/embedded.provisionprofile"
  APP_ENTITLEMENTS="$LIST.app.plist"
  cp "$HERE/entitlements/app.plist" "$APP_ENTITLEMENTS"
  /usr/libexec/PlistBuddy -c "Merge $HERE/entitlements/friday-icloud.plist" "$APP_ENTITLEMENTS" >/dev/null
fi
# Friday's widgets (21 Dec, Mac/Glances): sandboxed, and sharing an app group with Friday, "<team>.<bundle id>" (the
# Developer ID's team), which each one's Info.plist names; signed before the app, as it holds them.
GLANCES="$APP/Contents/PlugIns/FridayGlances.appex"
GLANCE_ENTITLEMENTS="$LIST.glances.plist"
printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
  '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
  '<plist version="1.0"><dict><key>com.apple.security.app-sandbox</key><true/></dict></plist>' > "$GLANCE_ENTITLEMENTS"
if [ -d "$GLANCES" ] && [ "$IDENTITY" != - ]; then
  TEAM="$(security find-certificate -c "$IDENTITY" -p 2>/dev/null | openssl x509 -noout -subject -nameopt multiline 2>/dev/null \
    | sed -n 's/^ *organizationalUnitName *= *//p' | head -1)"
  [ -n "$TEAM" ] || die "the certificate's team can't be read, for the widgets' app group"
  if [ "$APP_ENTITLEMENTS" = "$HERE/entitlements/app.plist" ]; then  # the repo's own is never changed
    cp "$APP_ENTITLEMENTS" "$LIST.app.plist"
    APP_ENTITLEMENTS="$LIST.app.plist"
  fi
  for plist in "$APP/Contents/Info.plist" "$GLANCES/Contents/Info.plist"; do
    /usr/libexec/PlistBuddy -c "Delete :FridayGlanceGroup" "$plist" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :FridayGlanceGroup string $TEAM.$BUNDLE" "$plist"
  done
  for ents in "$APP_ENTITLEMENTS" "$GLANCE_ENTITLEMENTS"; do
    /usr/libexec/PlistBuddy -c "Delete :com.apple.security.application-groups" "$ents" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :com.apple.security.application-groups array" \
      -c "Add :com.apple.security.application-groups:0 string $TEAM.$BUNDLE" "$ents"
  done
fi
python3 -I - "$APP/Contents/Resources" "$LIST" <<'PY'
import os, struct, sys
programs, libraries = [], []
for root, _, files in os.walk(sys.argv[1]):
    for name in files:
        path = os.path.join(root, name)
        if os.path.islink(path):
            continue
        with open(path, "rb") as f:
            head = f.read(4096)
        if head[:4] == b"\xcf\xfa\xed\xfe":  # 64-bit, little-endian
            kind = struct.unpack("<I", head[12:16])[0]
        elif head[:4] == b"\xca\xfe\xba\xbe" and 0 < struct.unpack(">I", head[4:8])[0] < 8:  # universal (not Java)
            offset = struct.unpack(">I", head[16:20])[0]
            with open(path, "rb") as f:
                f.seek(offset)
                kind = struct.unpack("<I", f.read(16)[12:16])[0]
        else:
            continue
        (programs if kind == 2 else libraries).append(path)  # MH_EXECUTE
open(sys.argv[2] + ".programs", "w").write("".join(p + "\0" for p in programs))
open(sys.argv[2] + ".libraries", "w").write("".join(p + "\0" for p in libraries))
print(f"    {len(libraries)} libraries, {len(programs)} programs")
PY

echo "==> Signing as ${IDENTITY}"
# One first, on its own: if macOS asks to use the certificate's key, it asks once ("Always Allow"), not once for each
# of eight signings already waiting (10 Nov: "there are still popups").
FIRST="$(python3 -I -c 'import sys; print(open(sys.argv[1], "rb").read().split(b"\0")[0].decode())' "$LIST.libraries")"
[ -z "$FIRST" ] || sign "$FIRST"
# eight at a time; one that fails stops them all (xargs stops at an exit of 255) and is said
# shellcheck disable=SC2016  # the inner shell expands them
xargs -0 -P 8 -n 16 sh -c 'said="$(codesign --force --sign "$0" --options runtime '"${STAMP[*]}"' "$@" 2>&1)" \
  || { echo "$said" >&2; exit 255; }' "$IDENTITY" < "$LIST.libraries" || die "a library couldn't be signed"
while IFS= read -r -d '' program; do
  sign --entitlements "$PYTHON_ENTITLEMENTS" "$program"
done < "$LIST.programs"
[ ! -d "$GLANCES" ] || sign --entitlements "$GLANCE_ENTITLEMENTS" "$GLANCES"
sign --entitlements "$APP_ENTITLEMENTS" "$APP"
# --deep doesn't look in Resources, where the Python is: each of its files is checked too
xargs -0 -P 8 -n 32 codesign --verify --strict < "$LIST.libraries" || die "a library's signature doesn't check"
codesign --verify --deep --strict "$APP" || die "the signature doesn't check"
if [ -n "$PROFILE" ]; then  # what it was signed with, against its profile, once more
  codesign -d --entitlements - --xml "$APP" > "$LIST.signed.plist" 2>/dev/null || die "its entitlements can't be read"
  said="$(python3 -I "$HERE/profile_check.py" "$APP/Contents/embedded.provisionprofile" "$BUNDLE" "$LIST.signed.plist" "$CERT")" \
    || die "signed, but its profile won't do: $said"
  echo "    with iCloud (Production) for your iPhone"
fi
echo "    signed: $APP"
