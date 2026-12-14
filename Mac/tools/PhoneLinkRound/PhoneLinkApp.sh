#!/bin/bash
# The Mac app's link as an app of its own with Friday Test's identity (com.rubenhayrapetyan.friday.test) and profile
# (Mac/provision.sh), so it may use your iCloud, CloudKit's Development environment: what the tests play the Mac's
# side with, against a demo Friday (never Friday Test itself, which you open; never your Friday).
#
#   Mac/tools/PhoneLinkRound/PhoneLinkApp.sh OUT_DIR [friday]  → OUT_DIR/PhoneLink.app/Contents/MacOS/phonelink
#
# `friday`: signed as your Friday is when deploy.sh installs it (its id, development profile and iCloud entitlements),
# to prove that signature runs and reaches iCloud before your Friday is deployed with it. `friday-production`: the same,
# on CloudKit's Production side (the development profile allows both), as the App Store's iPhone app and a release use.
set -euo pipefail
cd "$(dirname "$0")"
MAC="$(cd ../.. && pwd)"
OUT="${1:?usage: PhoneLinkApp.sh OUT_DIR [friday]}"
ID=com.rubenhayrapetyan.friday.test
PROFILE="$MAC/profiles/FridayTest.provisionprofile"
ENTITLEMENTS="$MAC/entitlements/test-icloud.plist"  # Friday Test's: CloudKit's Development, push
if [ "${2:-}" = friday ] || [ "${2:-}" = friday-production ]; then
  ID=com.rubenhayrapetyan.friday.web
  PROFILE="$MAC/profiles/Friday-development.provisionprofile"
  ENTITLEMENTS="$MAC/entitlements/friday-icloud-dev.plist"
fi
if [ "${2:-}" = friday-production ]; then
  mkdir -p "$OUT"
  sed 's#<key>com.apple.developer.icloud-container-environment</key><string>Development</string>#<key>com.apple.developer.icloud-container-environment</key><string>Production</string>#' \
    "$ENTITLEMENTS" > "$OUT/production.entitlements"
  grep -q "<string>Production</string>" "$OUT/production.entitlements" || { echo "no Production in $OUT/production.entitlements" >&2; exit 2; }
  ENTITLEMENTS="$OUT/production.entitlements"
fi
[ -f "$PROFILE" ] || { echo "no profile $PROFILE: run Mac/provision.sh" >&2; exit 2; }
IDENTITY="$(security find-identity -v -p codesigning | sed -n 's/.*"\(Apple Development: [^"]*\)"$/\1/p' | head -1)"
[ -n "$IDENTITY" ] || { echo "no Apple Development certificate in your keychain" >&2; exit 2; }
APP="$OUT/PhoneLink.app"
[ -d "$APP" ] && rm -r "$APP"
mkdir -p "$APP/Contents/MacOS"
xcrun swiftc -swift-version 5 -target "$(uname -m)-apple-macos14.0" -sdk "$(xcrun --sdk macosx --show-sdk-path)" \
  "$MAC/Sources/LinkZone.swift" "$MAC/Sources/CloudZone.swift" "$MAC/Sources/PhoneLink.swift" main.swift \
  -o "$APP/Contents/MacOS/phonelink"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>$ID</string>
  <key>CFBundleExecutable</key><string>phonelink</string>
  <key>CFBundleName</key><string>PhoneLink</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST
cp "$PROFILE" "$APP/Contents/embedded.provisionprofile"
codesign --force --sign "$IDENTITY" --entitlements "$ENTITLEMENTS" --timestamp=none "$APP"
echo "$APP"
