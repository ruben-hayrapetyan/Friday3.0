#!/bin/bash
# Friday on your iPhone in the simulator, against the stand-in for iCloud (tests/phone/demo.py runs one with a demo
# Friday and the Mac's link):
#
#   iPhone/run.sh [STANDIN_URL] [SHIFT_MINUTES]      default http://127.0.0.1:8790/ and 0
#
# Uses (or makes) a simulator named "Friday iPhone 17"; builds first (build.sh).
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
STANDIN="${1:-http://127.0.0.1:8790/}"
SHIFT="${2:-0}"
DEVICE="$(xcrun simctl list devices available | grep -m1 "Friday iPhone 17 (" | grep -oE '[0-9A-F-]{36}' || true)"
if [ -z "$DEVICE" ]; then
  RUNTIME="$(xcrun simctl list runtimes available | grep -m1 -oE 'com\.apple\.CoreSimulator\.SimRuntime\.iOS-[0-9-]+')"
  DEVICE="$(xcrun simctl create "Friday iPhone 17" com.apple.CoreSimulator.SimDeviceType.iPhone-17 "$RUNTIME")"
fi
xcrun simctl boot "$DEVICE" 2>/dev/null || true
xcrun simctl bootstatus "$DEVICE" -b >/dev/null
DERIVED="$(./build.sh)"
xcrun simctl install "$DEVICE" "$DERIVED/Build/Products/Debug-iphonesimulator/Friday.app"
xcrun simctl terminate "$DEVICE" com.rubenhayrapetyan.friday.phone 2>/dev/null || true
SIMCTL_CHILD_FRIDAY_STANDIN="$STANDIN" SIMCTL_CHILD_FRIDAY_SHIFT_MINUTES="$SHIFT" \
  xcrun simctl launch "$DEVICE" com.rubenhayrapetyan.friday.phone >/dev/null
echo "$DEVICE"
