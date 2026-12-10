#!/bin/bash
# The iPhone app's icon, drawn by the Mac app's own drawing (Mac/Shared/FridayIcon.swift): the white F in the ring at
# about Thursday, on the whole square (iOS rounds the corners), into Resources/Assets.xcassets. The home screen can't
# show it filling as the week goes without an alert each day, so it's the Mac bundle's still picture; the app's own
# rings fill live (FridayRing).
set -euo pipefail
cd "$(dirname "$0")"
OUT="$(mktemp -d)"
trap 'rm -r "$OUT"' EXIT
xcrun swiftc -swift-version 5 -target "$(uname -m)-apple-macos14.0" -sdk "$(xcrun --sdk macosx --show-sdk-path)" \
  ../Mac/tools/MakeIcon/main.swift ../Mac/Shared/FridayIcon.swift ../Mac/Shared/FridayCountdown.swift -o "$OUT/makeicon"
"$OUT/makeicon" --ios Resources/Assets.xcassets/AppIcon.appiconset/Friday.png
echo "Resources/Assets.xcassets/AppIcon.appiconset/Friday.png"
