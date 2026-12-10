#!/bin/bash
# Friday's iCloud and push for the Mac app (C145): has Xcode, signed into your team (J9SGR27W4A), register the Mac app
# IDs with Friday's container (iCloud.com.rubenhayrapetyan.friday) and push, and make their profiles, then keeps them in
# Mac/profiles/ (git ignores it: development profiles name this Mac) for Mac/build.sh and Mac/sign.sh to embed:
#
#   Friday.provisionprofile              Developer ID, CloudKit's Production: the Friday people download
#   Friday-development.provisionprofile  Friday as Mac/build.sh signs it on this Mac
#   FridayTest.provisionprofile          Friday Test, CloudKit's Development
#
# Run again when one runs out (development ones after a year). The iPhone app's profile Xcode makes as it builds it.
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
WORK="$(mktemp -d)"
trap 'rm -r "$WORK"' EXIT
(cd Provisioning && xcodegen generate --quiet)
for target in Friday FridayTest; do
  xcodebuild -project Provisioning/FridayProvisioning.xcodeproj -scheme "$target" -configuration Debug \
    -derivedDataPath "$WORK/dd" -allowProvisioningUpdates -allowProvisioningDeviceRegistration -quiet build
done
xcodebuild -project Provisioning/FridayProvisioning.xcodeproj -scheme Friday -configuration Release \
  -archivePath "$WORK/Friday.xcarchive" -allowProvisioningUpdates -quiet archive
cat > "$WORK/export.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>developer-id</string><key>destination</key><string>export</string>
  <key>signingStyle</key><string>automatic</string><key>teamID</key><string>J9SGR27W4A</string>
</dict></plist>
PLIST
xcodebuild -exportArchive -archivePath "$WORK/Friday.xcarchive" -exportOptionsPlist "$WORK/export.plist" \
  -exportPath "$WORK/export" -allowProvisioningUpdates -quiet
mkdir -p profiles
cp "$WORK/export/Friday.app/Contents/embedded.provisionprofile" profiles/Friday.provisionprofile
cp "$WORK/dd/Build/Products/Debug/Friday.app/Contents/embedded.provisionprofile" profiles/Friday-development.provisionprofile
cp "$WORK/dd/Build/Products/Debug/FridayTest.app/Contents/embedded.provisionprofile" profiles/FridayTest.provisionprofile
for p in profiles/*.provisionprofile; do
  echo "$p: $(security cms -D -i "$p" 2>/dev/null | plutil -extract Name raw -o - -), until $(security cms -D -i "$p" 2>/dev/null | plutil -extract ExpirationDate raw -o - -)"
done
