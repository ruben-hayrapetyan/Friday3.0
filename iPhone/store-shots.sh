#!/bin/bash
# The App Store's screenshots for Friday on your iPhone (12 Dec, App Store Connect), JPEG so they have no transparency,
# of the app on the sample week it carries, its status bar at the minute the sample was made, for one of App Store
# Connect's iPhone slots, each from a phone of that size so the day reads as it does there:
#
#   6.3   iPhone with Dynamic Island, medium (1206 × 2622, an iPhone 17 Pro): the one App Store Connect requires
#         (14 Dec, the user: the 6.9" shots were "File dimensions are invalid" there)
#   6.9   iPhone with Dynamic Island, large (1320 × 2868, an iPhone 17 Pro Max): optional
#
# Its own simulator ("Friday iPhone 6.3" or "Friday iPhone 6.9"), shut down after. Each picture's size is checked
# against Apple's for the slot (developer.apple.com, Screenshot specifications).
#
#   iPhone/store-shots.sh [SIZE] [OUT]      SIZE 6.3 (default) or 6.9; OUT defaults to ../UI/app-store/SIZE-inch
set -euo pipefail
cd "$(dirname "$0")"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
SIZE="${1:-6.3}"
case "$SIZE" in
  6.3) TYPE=iPhone-17-Pro; ACCEPTED="1206x2622 1179x2556" ;;
  6.9) TYPE=iPhone-17-Pro-Max; ACCEPTED="1320x2868 1290x2796 1260x2736" ;;
  *) echo "SIZE is 6.3 or 6.9" >&2; exit 2 ;;
esac
OUT="$(mkdir -p "${2:-../UI/app-store/$SIZE-inch}" && cd "${2:-../UI/app-store/$SIZE-inch}" && pwd)"
NAME="Friday iPhone $SIZE"
UDID="$(xcrun simctl list devices available -j | python3 -c "
import json, sys
found = [d['udid'] for ds in json.load(sys.stdin)['devices'].values() for d in ds if d['name'] == '$NAME']
print(found[0] if found else '')")"
if [ -z "$UDID" ]; then
  RUNTIME="$(xcrun simctl list runtimes available -j | python3 -c "
import json, sys
print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform'] == 'iOS'][-1])")"
  UDID="$(xcrun simctl create "$NAME" "com.apple.CoreSimulator.SimDeviceType.$TYPE" "$RUNTIME")"
fi
DERIVED="$(./build.sh "${TMPDIR:-/tmp}/friday-store-shots")"
RUN="$(find "$DERIVED/Build/Products" -name "*.xctestrun" | head -1)"
xcrun simctl boot "$UDID" 2>/dev/null || true
xcrun simctl bootstatus "$UDID" -b >/dev/null
# the minute the sample was made, as its Now line starts there (tests/phone/review_video.py sample_moment)
MOMENT="$(cd .. && python3 -c 'from tests.phone.review_video import sample_moment; print(sample_moment())')"
MINUTE="$(cd .. && python3 -c 'from tests.phone.review_video import sample_minute; print(sample_minute())')"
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
TEST_RUNNER_SHOTS="$SHOTS_RAW" TEST_RUNNER_MINUTE="$MINUTE" xcodebuild test-without-building -xctestrun "$RUN" -destination "id=$UDID" \
  -only-testing:FridayPhoneUITests/FridayPhoneStoreShots > "$SHOTS_RAW/run.txt" 2>&1 || status=$?
grep -E "error: -\[" "$SHOTS_RAW/run.txt" | sed 's/.*UITests\///' >&2 || true
for shot in "$SHOTS_RAW"/*.png; do
  [ -e "$shot" ] || continue
  made="$OUT/$(basename "${shot%.png}").jpg"
  sips -s format jpeg -s formatOptions best "$shot" --out "$made" >/dev/null
  px="$(sips -g pixelWidth -g pixelHeight "$made" | awk '/pixelWidth/ {w=$2} /pixelHeight/ {h=$2} END {print w "x" h}')"
  case " $ACCEPTED " in
    *" $px "*) ;;
    *) echo "$(basename "$made") is $px: App Store Connect's $SIZE\" slot takes $ACCEPTED" >&2; status=1 ;;
  esac
done
ls -l "$OUT"
exit $status
