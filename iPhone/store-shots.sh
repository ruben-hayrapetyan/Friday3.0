#!/bin/bash
# The App Store's screenshots for Friday on your iPhone (12 Dec, App Store Connect): 6.9" (1320 × 2868), JPEG so they
# have no transparency, of the app on the sample week it carries, its status bar at the sample's 2pm. Its own
# simulator ("Friday iPhone 6.9", an iPhone 17 Pro Max), shut down after.
#
#   iPhone/store-shots.sh [OUT]      OUT defaults to ../UI/app-store (kept out of git)
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
OUT="$(mkdir -p "${1:-../UI/app-store}" && cd "${1:-../UI/app-store}" && pwd)"
NAME="Friday iPhone 6.9"
UDID="$(xcrun simctl list devices available -j | python3 -c "
import json, sys
found = [d['udid'] for ds in json.load(sys.stdin)['devices'].values() for d in ds if d['name'] == '$NAME']
print(found[0] if found else '')")"
if [ -z "$UDID" ]; then
  RUNTIME="$(xcrun simctl list runtimes available -j | python3 -c "
import json, sys
print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform'] == 'iOS'][-1])")"
  UDID="$(xcrun simctl create "$NAME" com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro-Max "$RUNTIME")"
fi
DERIVED="$(./build.sh "${TMPDIR:-/tmp}/friday-store-shots")"
RUN="$(find "$DERIVED/Build/Products" -name "*.xctestrun" | head -1)"
xcrun simctl boot "$UDID" 2>/dev/null || true
xcrun simctl bootstatus "$UDID" -b >/dev/null
# the minute the sample was made, as its Now line starts there (tests/phone/review_video.py sample_moment)
MOMENT="$(cd .. && python3 -c 'from tests.phone.review_video import sample_moment; print(sample_moment())')"
xcrun simctl status_bar "$UDID" override --time "$MOMENT" --batteryState charged --batteryLevel 100 \
  --cellularMode active --cellularBars 4 --wifiBars 3
SHOTS_RAW="$(mktemp -d)"
finish() {  # the simulator put back and shut down, whatever came of the run
  xcrun simctl status_bar "$UDID" clear 2>/dev/null || true
  xcrun simctl shutdown "$UDID" 2>/dev/null || true
  cp "$SHOTS_RAW/run.txt" "${TMPDIR:-/tmp}/friday-store-shots-run.txt" 2>/dev/null || true  # what it said, to look at
  rm -r "$SHOTS_RAW"
}
trap finish EXIT
status=0
TEST_RUNNER_SHOTS="$SHOTS_RAW" xcodebuild test-without-building -xctestrun "$RUN" -destination "id=$UDID" \
  -only-testing:FridayPhoneUITests/FridayPhoneStoreShots > "$SHOTS_RAW/run.txt" 2>&1 || status=$?
grep -E "error: -\[" "$SHOTS_RAW/run.txt" | sed 's/.*UITests\///' >&2 || true
for shot in "$SHOTS_RAW"/*.png; do
  [ -e "$shot" ] || continue
  sips -s format jpeg -s formatOptions best "$shot" --out "$OUT/$(basename "${shot%.png}").jpg" >/dev/null
done
ls -l "$OUT"
exit $status
