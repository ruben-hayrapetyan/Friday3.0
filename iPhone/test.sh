#!/bin/bash
# The iPhone app's logic without a screen, run on this Mac: its words (the Mac's), the snapshot it reads (a real one,
# Tests/snapshot.json, kept in the server's shape by tests/phone/test_fixture.py), and the changes it shows at once and
# sends. Its screens are tested in the simulator: UITests/, run by tests/system/test_iphone_app.py.
set -euo pipefail
cd "$(dirname "$0")"
OUT="${TMPDIR:-/tmp}/friday-iphone-tests-$$"
mkdir -p "$OUT"
xcrun swiftc -swift-version 5 -target "$(uname -m)-apple-macos14.0" -sdk "$(xcrun --sdk macosx --show-sdk-path)" \
  ../Mac/Sources/LinkZone.swift ../Mac/Shared/FridayCountdown.swift ../Mac/Shared/Telling.swift ../Mac/Glances/MacGlanceFeed.swift Sources/Words.swift Sources/Ink.swift Sources/Snapshot.swift Sources/Lists.swift Sources/Repeats.swift Sources/Clock.swift Sources/Phone.swift Sources/Pages.swift Sources/Day.swift Sources/Elsewhere.swift Sources/OtherWays.swift Sources/Timing.swift Sources/Glance.swift Sources/Place.swift Sources/Sample.swift Tests/main.swift \
  -o "$OUT/tests"
FIXTURE="$PWD/Tests/snapshot.json" "$OUT/tests" "$@"
status=$?
rm -r "$OUT"
exit $status
