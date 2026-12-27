#!/bin/bash
# Builds the Mac app around Friday's website with the Swift compiler from the Command Line Tools.
# Its hotkeys and live Dock icon (Shared/) came from the Swift app Friday grew out of. Friday's server,
# with its own Python, the website and the compiled planner, goes inside it (Mac/bundle.sh), so it runs on any
# Apple-silicon Mac as it is downloaded.
#
#   ./build.sh                build into build/ for this Mac
#   ./build.sh --install      build, then replace /Applications/Friday.app and launch it (the switch, C11)
#   Every build but Friday Test looks for updates on the site: yours as a downloaded copy does.
#   ./build.sh --test [--open]  Friday Test, a brand-new user's Friday beside yours (Sources/TestUser.swift), into
#                               build/ only: never /Applications. --open opens it.
set -euo pipefail

INSTALL=false TEST=false OPEN=false
for arg in "$@"; do
  case "$arg" in
    --install) INSTALL=true ;;
    --test) TEST=true ;;
    --open) OPEN=true ;;
    *) echo "usage: $0 [--install | --test [--open]]" >&2; exit 2 ;;
  esac
done
if $TEST && $INSTALL; then echo "Friday Test stays in build/: no --install" >&2; exit 2; fi
# Friday's own app keys (Mac/app_keys.json: Trello, Microsoft, TickTick, Slack) go into Friday Test and downloads
# (11 Nov: "ship the keys in download"), never into your own Friday ("i don't want any of these accounts to be linked
# to my actual friday account"). Friday Test also carries Google's client, so Google Tasks can be tried there;
# downloads don't (C77: an unverified Google app lets in 100 people, ever).
if $TEST; then
  export FRIDAY_GOOGLE_CLIENT=1
elif [ "${FRIDAY_RELEASE:-}" != 1 ]; then
  export FRIDAY_NO_APP_KEYS=1
fi

cd "$(dirname "$0")"

APP_NAME="Friday"
EXECUTABLE="Friday"
# Its own id, so it runs beside the Swift app until the switch without sharing its settings or login item.
BUNDLE_ID="com.rubenhayrapetyan.friday.web"
VERSION="$(tr -d '[:space:]' < ../VERSION)"  # set by scripts/prepare-release.sh
# macOS's version fields (what Finder and About show) take three numbers; Friday's whole number, whose last says whose
# line it is (16 Dec: .0 everyone's, .1 test users'), is its own key, FridayVersion, which the updater compares
MAC_VERSION="$(echo "$VERSION" | cut -d. -f1-3)"
TEST_PLIST="" RIBBON=() FEED_PLIST="" SCHEME="friday"
# Every build but Friday Test looks at the site's feed (H169). Friday Test never does: the site's update is the regular
# Friday, which would open on your data.
if ! $TEST; then FEED_PLIST="<key>FridayUpdateFeed</key>       <string>https://friday-scheduler.com/updates.json</string>"; fi
# A practice update (scripts/practice-update.sh): Friday Test looks at a feed on this Mac offering Friday Test builds.
if $TEST && [ -n "${FRIDAY_PRACTICE_FEED:-}" ]; then
  FEED_PLIST="<key>FridayUpdateFeed</key>       <string>$FRIDAY_PRACTICE_FEED</string>"
fi
if $TEST; then
  # Another name and id: its own settings, website data and permissions, so macOS asks it as it would a new user.
  APP_NAME="Friday Test"
  EXECUTABLE="Friday Test"
  BUNDLE_ID="com.rubenhayrapetyan.friday.test"
  TEST_PLIST="<key>FridayTest</key>              <true/>"
  SCHEME="fridaytest"  # Friday's links (Mac/Sources/FridayLink.swift) stay yours; Friday Test answers to its own
  RIBBON=(--ribbon TEST)
fi

BUILD_DIR="build"
APP="$BUILD_DIR/$APP_NAME.app"
SHARED="Shared"  # the hotkeys and the live Dock icon, from the Swift app Friday grew out of
SOURCES=(Sources/*.swift "$SHARED/GlobalHotKey.swift" "$SHARED/FridayIcon.swift" "$SHARED/FridayCountdown.swift"
         "$SHARED/Telling.swift" "$SHARED/TellingCenter.swift" "$SHARED/GlanceGroup.swift")
SDK="$(xcrun --sdk macosx --show-sdk-path)"
TARGET="$(uname -m)-apple-macos14.0"
SWIFTC=(xcrun swiftc)
echo "==> Cleaning"
[ -d "$APP" ] && rm -r "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

echo "==> Compiling"
"${SWIFTC[@]}" -O -wmo -module-name Friday -swift-version 5 -target "$TARGET" -sdk "$SDK" \
  -framework WebKit -framework Carbon -framework EventKit -framework UserNotifications -framework ServiceManagement \
  -framework WidgetKit \
  "${SOURCES[@]}" -o "$APP/Contents/MacOS/$EXECUTABLE"

echo "==> Rendering app icon"
ICONSET="$BUILD_DIR/AppIcon.iconset"
"${SWIFTC[@]}" -swift-version 5 -target "$TARGET" -sdk "$SDK" \
  tools/MakeIcon/main.swift "$SHARED/FridayIcon.swift" "$SHARED/FridayCountdown.swift" -o "$BUILD_DIR/makeicon"
"$BUILD_DIR/makeicon" "$ICONSET" ${RIBBON[@]+"${RIBBON[@]}"} >/dev/null
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"
rm -r "$ICONSET" "$BUILD_DIR/makeicon"

echo "==> Writing Info.plist"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>              <string>$APP_NAME</string>
    <key>CFBundleDisplayName</key>       <string>$APP_NAME</string>
    <key>CFBundleExecutable</key>        <string>$EXECUTABLE</string>
    <key>CFBundleIdentifier</key>        <string>$BUNDLE_ID</string>
    <key>CFBundleIconFile</key>          <string>AppIcon</string>
    <key>CFBundlePackageType</key>       <string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$MAC_VERSION</string>
    <key>CFBundleVersion</key>           <string>$MAC_VERSION</string>
    <key>FridayVersion</key>             <string>$VERSION</string>
    <key>FridayBuild</key>               <string>$(date -u +%Y%m%dT%H%M%SZ)-$$</string>
    <key>LSMinimumSystemVersion</key>    <string>14.0</string>
    <key>LSApplicationCategoryType</key> <string>public.app-category.productivity</string>
    <key>NSHighResolutionCapable</key>   <true/>
    $TEST_PLIST
    $FEED_PLIST
    <key>NSAppTransportSecurity</key>
    <dict><key>NSAllowsLocalNetworking</key><true/></dict>
    <key>NSCalendarsFullAccessUsageDescription</key>
    <string>Friday plans around the calendars on this Mac and adds the events you make to the one you choose.</string>
    <key>NSRemindersFullAccessUsageDescription</key>
    <string>Friday plans your open reminders, once you connect Apple Reminders in Settings, and ticks them off when you finish them in Friday.</string>
    <key>CFBundleURLTypes</key>
    <array><dict>
      <key>CFBundleURLName</key><string>Friday link</string>
      <key>CFBundleURLSchemes</key><array><string>$SCHEME</string></array>
    </dict></array>
    <key>NSAppleEventsUsageDescription</key>
    <string>Friday reads your Things to-dos, once you connect Things in Settings, and ticks them off when you finish them in Friday.</string>
    <key>NSRemindersUsageDescription</key>
    <string>Friday plans your open reminders, once you connect Apple Reminders in Settings, and ticks them off when you finish them in Friday.</string>
</dict>
</plist>
PLIST
printf 'APPL????' > "$APP/Contents/PkgInfo"

# Friday's widgets (21 Dec, approved: UI/goals-4-2/index.html): a WidgetKit extension in PlugIns, built with Xcode
# (Mac/Glances), named after this app (Friday's or Friday Test's) and opening its links; signed below, and by sign.sh
# for a release, with the app group the two share.
echo "==> Building the widgets"
GLANCES="$APP/Contents/PlugIns/FridayGlances.appex"
(cd Glances && mkdir -p build && DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}" xcodegen generate --quiet \
  && DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}" xcodebuild build -project FridayMacGlances.xcodeproj \
    -scheme FridayMacGlances -configuration Release -destination "generic/platform=macOS" -derivedDataPath build/dd -quiet \
    PRODUCT_BUNDLE_IDENTIFIER="$BUNDLE_ID.glances" MARKETING_VERSION="$MAC_VERSION" CURRENT_PROJECT_VERSION="$VERSION" >/dev/null) \
  || { echo "the widgets didn't build" >&2; exit 1; }
mkdir -p "$APP/Contents/PlugIns"
cp -R Glances/build/dd/Build/Products/Release/FridayGlances.appex "$GLANCES"
/usr/libexec/PlistBuddy -c "Add :FridayLinkScheme string $SCHEME" "$GLANCES/Contents/Info.plist"

echo "==> Building the website"
(cd ../web && npx --yes pnpm@10.12.1 build >/dev/null)
./bundle.sh "$APP"
# every file in it runs on the macOS the app says it does, or Friday wouldn't start on an older Mac (25 Dec)
python3 -I needs_macos.py "$APP" >/dev/null || { echo "not built: the app wouldn't start on every Mac it says" >&2; exit 1; }

# Signed with your Apple Development certificate when the keychain has one (2 Dec): with its Team ID Friday is the
# same app to macOS from one build to the next, as an ad hoc signature (new each build) isn't. Only the certificate's
# name is read here; its key stays in the keychain. FRIDAY_LOCAL_IDENTITY names another, or "-" for ad hoc. A release
# is signed again with your Developer ID (sign.sh).
LOCAL_IDENTITY="${FRIDAY_LOCAL_IDENTITY:-$(security find-identity -v -p codesigning 2>/dev/null \
  | sed -n 's/.*"\(Apple Development: .*\)"$/\1/p' | sort -u | head -1)}"
# Friday links to your iPhone through iCloud (C145), with a profile and iCloud's entitlements when Mac/provision.sh
# has made the profile: Friday Test always (its own zone), your Friday only as installed on this Mac (--install, what
# deploy.sh runs; 11 Dec, the user: "Test environment now"). A plain build, the one a release signs, has none: its
# development profile names this Mac, and sign.sh refuses one.
LINKED=()
if [ -n "$LOCAL_IDENTITY" ] && [ "$LOCAL_IDENTITY" != "-" ]; then
  if $TEST && [ -f profiles/FridayTest.provisionprofile ]; then
    cp profiles/FridayTest.provisionprofile "$APP/Contents/embedded.provisionprofile"
    LINKED=(--entitlements entitlements/test-icloud.plist)
  elif $INSTALL && [ -f profiles/Friday-development.provisionprofile ]; then
    cp profiles/Friday-development.provisionprofile "$APP/Contents/embedded.provisionprofile"
    LINKED=(--entitlements entitlements/friday-icloud-dev.plist)
  fi
fi
if [ -n "$LOCAL_IDENTITY" ] && [ "$LOCAL_IDENTITY" != "-" ]; then
  echo "==> Signing ($LOCAL_IDENTITY)${LINKED[0]+, with iCloud for your iPhone}"
  # the widgets and the app share an app group, "<team>.<bundle id>" (the team from the certificate)
  TEAM="$(security find-certificate -c "$LOCAL_IDENTITY" -p 2>/dev/null | openssl x509 -noout -subject -nameopt multiline 2>/dev/null \
    | sed -n 's/^ *organizationalUnitName *= *//p' | head -1)"
  APP_ENTS="$BUILD_DIR/app.entitlements" GLANCE_ENTS="$BUILD_DIR/glances.entitlements"
  if [ -n "${LINKED[1]:-}" ]; then cp "${LINKED[1]}" "$APP_ENTS"; else printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
    '<plist version="1.0"><dict/></plist>' > "$APP_ENTS"; fi
  printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
    '<plist version="1.0"><dict><key>com.apple.security.app-sandbox</key><true/></dict></plist>' > "$GLANCE_ENTS"
  if [ -n "$TEAM" ]; then
    for plist in "$APP/Contents/Info.plist" "$GLANCES/Contents/Info.plist"; do
      /usr/libexec/PlistBuddy -c "Add :FridayGlanceGroup string $TEAM.$BUNDLE_ID" "$plist"
    done
    for ents in "$APP_ENTS" "$GLANCE_ENTS"; do
      /usr/libexec/PlistBuddy -c "Add :com.apple.security.application-groups array" \
        -c "Add :com.apple.security.application-groups:0 string $TEAM.$BUNDLE_ID" "$ents"
    done
  fi
  codesign --force --sign "$LOCAL_IDENTITY" --entitlements "$GLANCE_ENTS" --timestamp=none "$GLANCES"
  codesign --force --sign "$LOCAL_IDENTITY" --entitlements "$APP_ENTS" --timestamp=none "$APP"
else
  echo "==> Signing (ad-hoc): no Apple Development certificate in the keychain"
  codesign --force --sign - --timestamp=none "$GLANCES"
  codesign --force --sign - --timestamp=none "$APP"
fi
touch "$APP"
echo "==> Built $APP"
if $OPEN; then open "$APP"; fi

if $INSTALL; then
  echo "==> Trying it before it takes the place of yours"
  ./try.sh "$APP" || { echo "Not installed: your Friday is as it was." >&2; exit 1; }
  echo "==> Installing to /Applications"
  osascript -e 'tell application id "com.rubenhayrapetyan.friday" to quit' 2>/dev/null || true
  osascript -e "tell application id \"$BUNDLE_ID\" to quit" 2>/dev/null || true
  # Quitting stops its server first, which can take a while; opening while it's still going fails (30 Oct: error -600)
  for _ in {1..150}; do
    # 1 says there's none; an error isn't an answer. In C, as another program's bytes that aren't text are one (25 Dec)
    said=0; LC_ALL=C pgrep -f "/Applications/$APP_NAME.app/" >/dev/null || said=$?
    [ "$said" = 1 ] && break
    sleep 0.1
  done
  [ -d "/Applications/$APP_NAME.app" ] && rm -r "/Applications/$APP_NAME.app"
  ditto "$APP" "/Applications/$APP_NAME.app"  # keeps file times: the compiled planner is checked against them
  for _ in 1 2 3; do
    open "/Applications/$APP_NAME.app" && break
    sleep 2
  done
  echo "==> Installed and launched /Applications/$APP_NAME.app"
fi
