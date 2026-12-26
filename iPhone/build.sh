#!/bin/bash
# Friday on your iPhone, built for the simulator: the Xcode project made from project.yml (xcodegen), then the app and
# its screen tests. Xcode needn't be the selected one: this uses /Applications/Xcode.app.
#
#   iPhone/build.sh [DERIVED_DATA]      prints the folder the app and its tests are built into
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
DERIVED="${1:-${TMPDIR:-/tmp}/friday-iphone-build}"
./pages.sh  # first: the project lists its folder
xcodegen generate --quiet
xcodebuild build-for-testing -project FridayPhone.xcodeproj -scheme FridayPhone \
  -destination "generic/platform=iOS Simulator" -derivedDataPath "$DERIVED" -quiet >&2
echo "$DERIVED"
