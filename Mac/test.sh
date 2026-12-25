#!/bin/bash
# The Mac app's logic without a window: what each menu sends the page, where fridayd is looked for, the menu-bar
# label and the Dock's count of decisions.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
SWIFTC=(xcrun swiftc -swift-version 5 -target "$(uname -m)-apple-macos14.0" -sdk "$(xcrun --sdk macosx --show-sdk-path)")
# The whole app as it's built, the window too (Shell.swift, WebView.swift), which no test below can open (23 Dec)
"${SWIFTC[@]}" -typecheck -suppress-warnings -module-name Friday Sources/*.swift Shared/*.swift
"${SWIFTC[@]}" -framework EventKit \
  Sources/HostAction.swift Sources/FridayLink.swift Sources/Server.swift Sources/Launch.swift Sources/MenuBarTimer.swift Sources/DecisionsBadge.swift Sources/CalendarBridge.swift Sources/PlanCalendar.swift Sources/RemindersBridge.swift Sources/ThingsBridge.swift Sources/TestUser.swift Sources/Updater.swift Sources/Comeback.swift Sources/Tryout.swift Sources/PortChoice.swift Sources/LinkZone.swift Sources/CloudZone.swift Sources/PhoneLink.swift Sources/PhoneLinkService.swift Sources/Notifier.swift Sources/GlanceWriter.swift Sources/Shortcuts.swift Sources/LoginItem.swift Sources/Downloads.swift Sources/WindowKeeps.swift Shared/GlobalHotKey.swift Shared/Telling.swift Shared/TellingCenter.swift Shared/GlanceGroup.swift Tests/Bridges.swift Tests/App.swift Tests/Comebacks.swift Tests/main.swift \
  -o build/tests
# In the zone the tests are written for (27 Nov: on a Mac moved to Chicago, a whole day EventKit keeps in the Mac's
# zone read back a day early through the tests' New York calendar), as the web tests run in Alex's
TZ=America/New_York build/tests "$@"
