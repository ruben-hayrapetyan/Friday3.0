import Carbon.HIToolbox
import CloudKit
import EventKit
import Foundation

// A plain executable rather than XCTest, like UI/Tests: runs with only the Command Line Tools. Run ./test.sh.

if CommandLine.arguments.contains("--hold-a-key") {  // run by a test below as another app, keeping keys for itself
    let key = KeySpec("ctrl+alt+shift+cmd+F12")!
    var ref: EventHotKeyRef?
    let status = RegisterEventHotKey(key.code, key.modifiers, EventHotKeyID(signature: 1, id: 1), GetApplicationEventTarget(),
                                     OptionBits(kEventHotKeyExclusive), &ref)
    print(status == noErr ? "held" : "not held: \(status)")
    fflush(stdout)
    sleep(60)
    exit(0)
}

if CommandLine.arguments.contains("--on-another-calendar") {  // run by a test in Bridges.swift, as on another Mac
    onAnotherCalendar()
    exit(0)
}

var failures = 0

func check(_ condition: @autoclosure () -> Bool, _ message: String, line: UInt = #line) {
    if !condition() {
        failures += 1
        print("  ✘ \(message)  (line \(line))")
    }
}

func test(_ name: String, _ body: () -> Void) {
    print("• \(name)")
    body()
}

/// What the page receives: the event's detail, parsed back out of the script.
func detail(_ action: HostAction) -> [String: String]? {
    let script = action.script
    guard script.hasPrefix("window.dispatchEvent(new CustomEvent('friday:host', { detail: "),
          let open = script.firstIndex(of: "{"), let start = script[script.index(after: open)...].firstIndex(of: "{"),
          let end = script.lastIndex(of: "}") else { return nil }
    let json = script[start ..< script.index(before: end)].trimmingCharacters(in: .whitespaces)
    return (try? JSONSerialization.jsonObject(with: Data(json.utf8))) as? [String: String]
}

test("every action reaches the page as a friday:host event with its name") {
    let all: [(HostAction, String)] = [
        (.newEvent, "newEvent"), (.newTodo, "newTodo"), (.search, "search"), (.askClaude, "ask"), (.today, "today"),
        (.previous, "previous"), (.next, "next"), (.drawer, "drawer"), (.otherWays, "ways"), (.shove, "shove"),
        (.pace, "pace"), (.brief, "brief"), (.triage, "triage"), (.tour, "tour"), (.setup, "setup"),
    ]
    for (action, name) in all {
        check(detail(action) == ["action": name], "\(action) sends \(String(describing: detail(action)))")
    }
}

test("a view or a page goes with its argument") {
    check(detail(.view("month")) == ["action": "view", "argument": "month"], "view month")
    check(detail(.go("/settings")) == ["action": "go", "argument": "/settings"], "go settings")
    check(detail(.go("/")) == ["action": "go", "argument": "/"], "go plan")
    check(detail(.openDrawer) == ["action": "drawer", "argument": "open"], "the summon hotkey opens the drawer")
}

test("an argument can't break out of the script") {
    let sneaky = HostAction.go("'); alert(1); ('\" </script>")
    check(detail(sneaky)?["argument"] == "'); alert(1); ('\" </script>", "quoted as JSON: \(sneaky.script)")
}

test("fridayd: what you chose first, then the usual places") {
    let home = URL(fileURLWithPath: "/Users/someone")
    let found = Server.candidates(chosen: "/opt/friday/fridayd", home: home).map(\.path)
    check(found.first == "/opt/friday/fridayd", "chosen first: \(found)")
    check(found.contains("/Users/someone/.local/bin/fridayd"), "uv tool install's place")
    check(found.contains("/Users/someone/venvs/friday2.0/bin/fridayd"), "the checkout")
    check(Server.candidates(chosen: "", home: home).first == home.appendingPathComponent(".local/bin/fridayd"),
          "an empty choice is no choice")
    check(Server.candidates(chosen: nil, home: home).count == 4, "four usual places")
}

test("the server inside the app: chosen in Settings first, then the app's own, then the usual places (H109)") {
    let home = URL(fileURLWithPath: "/Users/someone")
    let resources = URL(fileURLWithPath: "/Applications/Friday.app/Contents/Resources")
    let python = "/Applications/Friday.app/Contents/Resources/friday/python/bin/python3.12"
    let bundled = Server.bundledPython(resources: resources, isExecutable: { $0 == python })
    check(bundled?.path == python, "the app's own Python")
    check(Server.bundledPython(resources: resources, isExecutable: { _ in false }) == nil, "an app built without one")
    let everything: (String) -> Bool = { _ in true }
    let own = Server.launcher(chosen: nil, bundled: bundled, home: home, isExecutable: everything, exists: { _ in false })
    check(own?.executable.path == python && own?.prefix == ["-P", "-m", "friday.server.main"] && own?.bundled == true,
          "nothing chosen: the app's own, run as a module")
    let chosen = Server.launcher(chosen: "/opt/fridayd", bundled: bundled, home: home, isExecutable: everything,
                                 exists: { _ in false })
    check(chosen?.executable.path == "/opt/fridayd" && chosen?.prefix == [] && chosen?.bundled == false, "what you chose wins")
    let gone = Server.launcher(chosen: "/opt/gone", bundled: nil, home: home, isExecutable: { $0 != "/opt/gone" },
                               exists: { _ in false })
    check(gone?.executable.path == "/Users/someone/.local/bin/fridayd", "a choice that's gone, no app's own: installed")
    check(Server.launcher(chosen: nil, bundled: nil, home: home, isExecutable: { _ in false }, exists: { _ in false })
          == nil, "none anywhere: nil, and the window says so")
}

test("the app's own server: the shipped planner as it is, nothing written into the app, nothing of a shell's Python") {
    let home = URL(fileURLWithPath: "/Users/someone")
    let python = URL(fileURLWithPath: "/Applications/Friday.app/Contents/Resources/friday/python/bin/python3.12")
    let own = Server.bundledLauncher(python, home: home, exists: { _ in false })
    let env = own.environment(["PATH": "/usr/bin", "PYTHONPATH": "/Users/someone/src", "PYTHONHOME": "/x"])
    check(env["NUMBA_CPU_NAME"] == "generic", "the planner compiled for any Apple silicon (H111)")
    check(env["NUMBA_CACHE_DIR"] == "/Users/someone/Library/Caches/Friday/planner",
          "what the planner compiles more goes to Caches, never into the app: \(env["NUMBA_CACHE_DIR"] ?? "")")
    check(env["PYTHONDONTWRITEBYTECODE"] == "1" && env["PYTHONNOUSERSITE"] == "1", "writes nothing, reads no user site")
    check(env["PYTHONPATH"] == nil && env["PYTHONHOME"] == nil && env["PATH"] == "/usr/bin", "a shell's Python left out")
    let process = Process()
    Server.prepare(process, own, ["serve"], user: nil, base: ["PATH": "/usr/bin"])
    // -P: started in your home folder, whose random.py or calendar.py was run in place of Python's (23 Dec, an audit)
    check(process.arguments == ["-P", "-m", "friday.server.main", "serve"], "\(process.arguments ?? [])")
    let test = Process()
    Server.prepare(test, own, ["serve"], user: TestUser(folder: "/tmp/f", port: 8770, claude: true), base: [:])
    check(test.arguments == ["-P", "-m", "friday.server.main", "--data-dir", "/tmp/f/data", "serve", "--port", "8770"],
          "Friday Test on the app's own Python, in its folder: \(test.arguments ?? [])")
    check(test.environment?["FRIDAY_DATA_DIR"] == "/tmp/f/data", "its folder wins over the new user's place")
}

test("where Friday keeps its data: yours where it is, anyone new in Application Support (H114, H115)") {
    let home = URL(fileURLWithPath: "/Users/someone")
    check(Server.dataPlace(home: home, exists: { $0 == "/Users/someone/.local/share/friday/friday.db" }) == [:],
          "a Friday already set up in ~/.local/share/friday stays there")
    let fresh = Server.dataPlace(home: home, exists: { _ in false })
    check(fresh["FRIDAY_DATA_DIR"] == "/Users/someone/Library/Application Support/Friday", "new: Application Support")
    check(fresh["FRIDAY_CONFIG"] == "/Users/someone/Library/Application Support/Friday/friday.toml",
          "its friday.toml beside the data")
}

test("the server is on this Mac only") {
    check(Server.base.absoluteString == "http://127.0.0.1:8765/", "base \(Server.base)")
    check(URL(string: "api/q/item?id=3", relativeTo: Server.base)?.absoluteString == "http://127.0.0.1:8765/api/q/item?id=3",
          "a query survives")
}

test("the menu-bar label") {
    check(MenuBarTimer.label(title: "Essay", seconds: 0) == "● Essay 0:00", "zero")
    check(MenuBarTimer.label(title: "Essay", seconds: 59.9) == "● Essay 0:59", "rounds down")
    check(MenuBarTimer.label(title: "Essay", seconds: 3599) == "● Essay 59:59", "under an hour")
    check(MenuBarTimer.label(title: "Essay", seconds: 3723) == "● Essay 1:02:03", "over an hour")
    check(MenuBarTimer.label(title: "Essay", seconds: -5) == "● Essay 0:00", "a clock that ran back")
    let long = MenuBarTimer.label(title: "Problem set 7 for linear algebra", seconds: 61)
    check(long == "● Problem set 7 for linea… 1:01", "a long title is cut: \(long)")
    check(MenuBarTimer.label(title: String(repeating: "x", count: 24), seconds: 0).contains(String(repeating: "x", count: 24)),
          "24 characters fit")
}

test("the menu bar timer's ring (21 Dec, approved: UI/goals-4-2/index.html): how far along its estimate, as the phone's") {
    let essay: [String: Any] = ["amount": "estimate", "done_min": 30, "remaining_min": 90]
    check(MenuBarTimer.estimate(essay) == 120, "done and left")
    check(MenuBarTimer.estimate(["amount": "open", "done_min": 30, "remaining_min": NSNull()]) == nil, "open-ended: none")
    check(MenuBarTimer.estimate(["amount": "estimate", "done_min": 0, "remaining_min": 0]) == nil, "no length: none")
    check(MenuBarTimer.estimate(nil) == nil, "not read: none")
    // 24 Dec, change 7: past a guess of Friday's something is still left, so its ring isn't over (red) beside a plan
    // with more of it ahead; 45 minutes in, 26 are left
    let guessed: [String: Any] = ["amount": "fixed", "length_by": "friday", "status": "todo", "done_min": 0, "remaining_min": 30,
                                  "left_after": [30, 24, 18, 26, 31]]
    let status: [String: Any] = ["timer": ["item_id": 7, "title": "Essay", "elapsed_s": 2700]]
    if case .show(let now) = MenuBarTimer.look(on: true, status: status, item: guessed, was: nil) {
        check(now.length == 75, "45 minutes in and about 30 left: \(String(describing: now.length))")
    } else { check(false, "shown") }
    check(MenuBarTimer.fraction(before: 30, seconds: 30 * 60, length: 120) == 0.5, "half, with what was done before")
    check(MenuBarTimer.fraction(before: 30, seconds: 120 * 60, length: 120)! > 1, "past it: more than all")
    check(MenuBarTimer.fraction(before: 30, seconds: 60, length: nil) == nil, "no estimate: no ring")
    check(MenuBarTimer.words(title: "Essay", seconds: 62) == "Essay 1:02", "beside the ring: no dot")
    let ring = MenuBarTimer.ring(0.5)
    check(ring.size == NSSize(width: 14, height: 14) && !ring.isTemplate, "a ring the menu bar's size, its red its own")
}

test("the Dock counts the decisions waiting in the Inbox, and shows nothing when none wait") {
    check(DecisionsBadge.label(["decisions": [["key": "late"], ["key": "lock:-1509"]]]) == "2", "two")
    check(DecisionsBadge.label(["decisions": []]) == nil, "none")
    check(DecisionsBadge.label([:]) == nil, "an older server without decisions")
}

test("calendar payload: one id per occurrence") {
    let monday = Date(timeIntervalSince1970: 1_792_504_800)  // 2026-10-20 10:00 New York
    let week = monday.addingTimeInterval(7 * 86400)
    check(MacPayload.occurrenceID("abc", at: monday) != MacPayload.occurrenceID("abc", at: week), "differ by occurrence")
    check(MacPayload.occurrenceID("abc", at: monday) == MacPayload.occurrenceID("abc", at: monday), "stable")
}

// 27 Nov, a user's notes: every birthday read "Repeats every Tuesday": the Mac sent no rule, and Friday took a yearly
// event seen once for a weekly one. Each repeat goes with its rule, as Google's do.
test("calendar payload: a repeat's rule as an RRULE") {
    check(MacPayload.rrule(EKRecurrenceRule(recurrenceWith: .yearly, interval: 1, end: nil)) == "FREQ=YEARLY", "a birthday: yearly")
    check(MacPayload.rrule(EKRecurrenceRule(recurrenceWith: .monthly, interval: 1, end: nil)) == "FREQ=MONTHLY", "monthly")
    check(MacPayload.rrule(EKRecurrenceRule(recurrenceWith: .daily, interval: 3, end: nil)) == "FREQ=DAILY;INTERVAL=3", "every 3 days")
    let days = [EKRecurrenceDayOfWeek(.monday), EKRecurrenceDayOfWeek(.wednesday), EKRecurrenceDayOfWeek(.sunday)]
    let weekly = EKRecurrenceRule(recurrenceWith: .weekly, interval: 2, daysOfTheWeek: days, daysOfTheMonth: nil,
                                  monthsOfTheYear: nil, weeksOfTheYear: nil, daysOfTheYear: nil, setPositions: nil, end: nil)
    check(MacPayload.rrule(weekly) == "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE,SU;WKST=MO",
          "every other week on its days, Sunday too, its weeks from their first day")
    check(MacPayload.rrule(EKRecurrenceRule(recurrenceWith: .weekly, interval: 1, end: nil)) == "FREQ=WEEKLY", "plain weekly")
    // all of a rule, so the phone draws it years ahead (11 Dec: "do the proper fix")
    let second = EKRecurrenceRule(recurrenceWith: .monthly, interval: 1,
                                  daysOfTheWeek: [EKRecurrenceDayOfWeek(.tuesday, weekNumber: 2), EKRecurrenceDayOfWeek(.friday, weekNumber: -1)],
                                  daysOfTheMonth: nil, monthsOfTheYear: nil, weeksOfTheYear: nil, daysOfTheYear: nil,
                                  setPositions: nil, end: EKRecurrenceEnd(occurrenceCount: 10))
    check(MacPayload.rrule(second) == "FREQ=MONTHLY;BYDAY=2TU,-1FR;COUNT=10", "numbered weekdays, a count: \(MacPayload.rrule(second))")
    let thanks = EKRecurrenceRule(recurrenceWith: .yearly, interval: 1, daysOfTheWeek: [EKRecurrenceDayOfWeek(.thursday, weekNumber: 4)],
                                  daysOfTheMonth: nil, monthsOfTheYear: [11], weeksOfTheYear: nil, daysOfTheYear: nil,
                                  setPositions: nil, end: nil)
    check(MacPayload.rrule(thanks) == "FREQ=YEARLY;BYDAY=4TH;BYMONTH=11", "a month: \(MacPayload.rrule(thanks))")
    let payday = EKRecurrenceRule(recurrenceWith: .monthly, interval: 1,
                                  daysOfTheWeek: [.init(.monday), .init(.tuesday), .init(.wednesday), .init(.thursday), .init(.friday)],
                                  daysOfTheMonth: nil, monthsOfTheYear: nil, weeksOfTheYear: nil, daysOfTheYear: nil,
                                  setPositions: [-1], end: EKRecurrenceEnd(end: Date(timeIntervalSince1970: 1_835_000_000)))
    check(MacPayload.rrule(payday) == "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;UNTIL=20280224T101320Z",
          "which of them, its end in UTC: \(MacPayload.rrule(payday))")
    let fifteenth = EKRecurrenceRule(recurrenceWith: .monthly, interval: 2, daysOfTheWeek: nil, daysOfTheMonth: [15, -1],
                                     monthsOfTheYear: nil, weeksOfTheYear: nil, daysOfTheYear: nil, setPositions: nil, end: nil)
    check(MacPayload.rrule(fifteenth) == "FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=15,-1", "days of the month: \(MacPayload.rrule(fifteenth))")
}

test("calendar payload: times with the Mac's offset") {
    let monday = Date(timeIntervalSince1970: 1_792_504_800)
    let york = TimeZone(identifier: "America/New_York")!
    check(MacPayload.timestamp(monday, zone: york) == "2026-10-20T10:00:00-04:00", MacPayload.timestamp(monday, zone: york))
    let november = monday.addingTimeInterval(14 * 86400)  // after the clocks change
    check(MacPayload.timestamp(november, zone: york) == "2026-11-03T09:00:00-05:00", MacPayload.timestamp(november, zone: york))
    check(MacPayload.timestamp(monday, zone: TimeZone(identifier: "UTC")!) == "2026-10-20T14:00:00+00:00", "UTC spelled as an offset")
}

test("calendar payload: whole days end the day after the last") {
    var york = Calendar(identifier: .gregorian)
    york.timeZone = TimeZone(identifier: "America/New_York")!
    let start = york.date(from: DateComponents(year: 2026, month: 10, day: 22))!
    let lastSecond = york.date(from: DateComponents(year: 2026, month: 10, day: 23, hour: 23, minute: 59, second: 59))!
    check(MacPayload.day(MacPayload.allDayEnd(start: start, end: lastSecond, calendar: york), calendar: york) == "2026-10-24",
          "EventKit's 23:59:59 end")
    let nextMidnight = york.date(from: DateComponents(year: 2026, month: 10, day: 24))!
    check(MacPayload.day(MacPayload.allDayEnd(start: start, end: nextMidnight, calendar: york), calendar: york) == "2026-10-24",
          "an end already at midnight")
    check(MacPayload.day(MacPayload.allDayEnd(start: start, end: start, calendar: york), calendar: york) == "2026-10-23",
          "a zero-length one is still a day")
    check(MacPayload.day(start, calendar: york) == "2026-10-22", "the day")
}

test("calendar payload: types and colors") {
    check(MacPayload.typeName(.calDAV) == "caldav" && MacPayload.typeName(.birthday) == "birthday", "types")
    check(MacPayload.typeName(.subscription) == "subscription" && MacPayload.typeName(.local) == "local", "more types")
    check(MacPayload.hex(red: 0.227, green: 0.353, blue: 0.549) == "#3a5a8c", MacPayload.hex(red: 0.227, green: 0.353, blue: 0.549))
    check(MacPayload.hex(red: 1.2, green: -0.1, blue: 1) == "#ff00ff", "clamped")
}

test("calendar payload: the body mac_sync takes") {
    let since = Date(timeIntervalSince1970: 1_792_382_400)  // 2026-10-19 00:00 New York
    let body = MacPayload.body(calendars: [["id": "c", "name": "Home"]], events: [], since: since, until: since.addingTimeInterval(86400))
    check(Set(body.keys) == ["calendars", "events", "since", "until"], "\(body.keys)")
    check((body["since"] as? String)?.count == 25, "since with an offset: \(body["since"] ?? "")")
    if CommandLine.arguments.count > 1 {  // ./test.sh payload.json writes a sample for the server's test
        let monday = Date(timeIntervalSince1970: 1_792_504_800)
        let sample = MacPayload.body(
            calendars: [["id": "home-id", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": true]],
            events: [["id": MacPayload.occurrenceID("dentist", at: monday), "calendar": "home-id", "title": "Dentist",
                      "start": MacPayload.timestamp(monday), "end": MacPayload.timestamp(monday.addingTimeInterval(3600)),
                      "all_day": false, "free": false, "declined": false]],
            since: since, until: since.addingTimeInterval(12 * 7 * 86400))
        let data = try! JSONSerialization.data(withJSONObject: sample, options: [.sortedKeys])
        try! data.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
    }
}

test("a change Friday asks of a Mac event: which occurrence, and what it changes") {
    var york = Calendar(identifier: .gregorian)
    york.timeZone = TimeZone(identifier: "America/New_York")!
    let (identifier, at) = MacWriter.parts("6F9619FF:abc@google.com@1761000000")!
    check(identifier == "6F9619FF:abc@google.com", "the identifier keeps its own @")
    check(Int(at.timeIntervalSince1970) == 1_761_000_000, "the occurrence's start")
    check(MacWriter.parts("no-occurrence") == nil && MacWriter.parts("x@later") == nil, "not an occurrence id")
    check(MacWriter.parts(MacPayload.occurrenceID("abc", at: Date(timeIntervalSince1970: 1_761_000_000)))!.0 == "abc", "round trip")

    let event = EKEvent(eventStore: EKEventStore())
    event.title = "Chem 2090 Lec (room 200)"
    event.startDate = Date(timeIntervalSince1970: 1_761_000_000)
    event.endDate = event.startDate.addingTimeInterval(3600)
    let later: [String: Any] = ["start": "2025-10-20T23:40:00Z", "end": "2025-10-21T00:40:00Z", "all_day": false]
    check(MacWriter.change(event, to: later), "moved")
    check(event.title == "Chem 2090 Lec (room 200)", "no title sent: the calendar's stays")
    check(Int(event.startDate.timeIntervalSince1970) == 1_761_003_600, "the new start \(event.startDate!)")
    check(!MacWriter.change(event, to: later), "the same again changes nothing")
    check(MacWriter.change(event, to: later.merging(["title": "Chem (moved to 120)"]) { $1 }), "renamed")
    check(event.title == "Chem (moved to 120)", "the new title")

    let day: [String: Any] = ["start": "2026-10-23", "end": "2026-10-24", "all_day": true]
    check(MacWriter.change(event, to: day, calendar: york) && event.isAllDay, "a whole day")
    check(MacPayload.day(event.startDate, calendar: york) == "2026-10-23", "starts that day")
    let end = MacPayload.allDayEnd(start: event.startDate, end: event.endDate, calendar: york)
    check(MacPayload.day(end, calendar: york) == "2026-10-24", "and reads back ending the day after, as Friday sent it")
    check(!MacWriter.change(event, to: day, calendar: york), "the same whole day again changes nothing")
    check(MacWriter.moment("2026-10-25T19:30:00Z", allDay: false) == Date(timeIntervalSince1970: 1_792_956_600), "a time")

    // Where it is (27 Oct): sent only when you changed it in Friday; "" takes it off.
    check(MacWriter.change(event, to: day.merging(["location": "Baker 200"]) { $1 }, calendar: york), "a place")
    check(event.location == "Baker 200", "the place")
    check(!MacWriter.change(event, to: day.merging(["location": "Baker 200"]) { $1 }, calendar: york), "the same place again")
    check(!MacWriter.change(event, to: day, calendar: york) && event.location == "Baker 200", "no place sent: it stays")
    check(MacWriter.change(event, to: day.merging(["location": ""]) { $1 }, calendar: york) && event.location == nil,
          "taken off")
}

test("an event's alert: its nearest alarm read, and the one Friday sends set (21 Dec)") {
    let event = EKEvent(eventStore: EKEventStore())
    event.title = "Dentist"
    event.startDate = Date(timeIntervalSince1970: 1_792_944_000)
    event.endDate = event.startDate.addingTimeInterval(3600)
    check(MacPayload.alertMinutes(event) == nil, "no alarm: none")
    event.addAlarm(EKAlarm(relativeOffset: -15 * 60))
    event.addAlarm(EKAlarm(relativeOffset: -24 * 3600))
    check(MacPayload.alertMinutes(event) == 15, "its nearest: 15 minutes before")
    let at = EKEvent(eventStore: EKEventStore())
    at.startDate = event.startDate
    at.endDate = event.endDate
    at.addAlarm(EKAlarm(absoluteDate: event.startDate.addingTimeInterval(-10 * 60)))
    check(MacPayload.alertMinutes(at) == 10, "one at a moment: from its start")

    let times: [String: Any] = ["start": "2026-10-25T16:00:00Z", "end": "2026-10-25T17:00:00Z", "all_day": false]  // its own
    check(!MacWriter.change(event, to: times.merging(["alerts": NSNull()]) { $1 }), "none sent: its alarms stay")
    check(event.alarms?.count == 2, "both kept")
    check(MacWriter.change(event, to: times.merging(["alerts": [30]]) { $1 }), "changed here")
    check(MacPayload.alertMinutes(event) == 30 && event.alarms?.count == 2, "its alert, the one a day before kept")
    check(MacWriter.change(event, to: times.merging(["alerts": [2880]]) { $1 }), "two days before")
    check(MacPayload.alertMinutes(event) == 2880 && event.alarms?.count == 1, "the nearer one goes: it's the nearest")
    check(MacWriter.change(event, to: times.merging(["alerts": [30]]) { $1 }), "back")
    check(!MacWriter.change(event, to: times.merging(["alerts": [30]]) { $1 }), "the same again changes nothing")
    check(MacWriter.change(event, to: times.merging(["alerts": [Int]()]) { $1 }), "taken off")
    check(MacPayload.alertMinutes(event) == nil && (event.alarms ?? []).isEmpty, "no alarms left")

    let store = EKEventStore()
    let sent = EKEvent(eventStore: store)
    sent.calendar = EKCalendar(for: .event, eventStore: store)
    sent.title = "Dentist"
    sent.startDate = event.startDate
    sent.endDate = event.endDate
    check(MacPayload.event(sent)?["alert_min"] is NSNull, "sent to Friday: none, said")
    sent.addAlarm(EKAlarm(relativeOffset: -5 * 60))
    check(MacPayload.event(sent)?["alert_min"] as? Int == 5, "sent to Friday: 5 minutes before")
}

test("notifications (21 Dec): the server's answer read, as it says it") {
    let answer: [String: Any] = [
        "inbox": true, "clock": "24h",
        "events": [["id": 4, "title": "Advisor meeting", "start": "2026-10-19T15:00", "at": "2026-10-19T14:50:00-04:00",
                    "all_day": false, "location": NSNull()]],
        "waiting": [["key": "suggestion:9", "title": "Problem set 6"]],
    ]
    let said = Notifier.said(answer)
    check(said?.inbox == true && said?.clock == "24h", "the switch and the clock")
    check(said?.events.first?.allDay == false && said?.events.first?.location == nil, "an event, its fields")
    check(said.map { Telling.banner($0.events[0], clock: $0.clock ?? "12h").body } == "15:00", "its banner on that clock")
    check(said?.waiting.map(\.key) == ["suggestion:9"], "what's waiting")
    check(Notifier.said(nil) == nil && Notifier.said(["nothing": 1]) == nil, "no answer: nothing")
}

test("shortcuts from any app (21 Dec): read as Friday keeps them") {
    let f = KeySpec("ctrl+alt+cmd+KeyF")
    check(f?.code == UInt32(kVK_ANSI_F) && f?.modifiers == UInt32(controlKey | optionKey | cmdKey), "⌃⌥⌘F")
    check(KeySpec("ctrl+Space") == KeySpec(code: UInt32(kVK_Space), modifiers: UInt32(controlKey)), "⌃Space")
    check(KeySpec("shift+cmd+Digit3") == KeySpec(code: UInt32(kVK_ANSI_3), modifiers: UInt32(shiftKey | cmdKey)), "⇧⌘3")
    check(KeySpec("ctrl+Nope") == nil && KeySpec("") == nil && KeySpec("hyper+KeyF") == nil, "not a key")
}

// macOS's own, as com.apple.symbolichotkeys keeps them: (character, key code, modifier flags), on or off
let symbolic: [String: Any] = [
    "60": ["enabled": true, "value": ["parameters": [32, 49, 262144], "type": "standard"]],
    "61": ["enabled": true, "value": ["parameters": [32, 49, 786432], "type": "standard"]],
    "64": ["enabled": false, "value": ["parameters": [32, 49, 1048576], "type": "standard"]],
    "79": ["enabled": true],  // on, its key left as macOS ships it: a Mac lists some so (22 Dec, seen on the user's)
    "81": ["enabled": false],
    "999": ["enabled": true, "value": ["parameters": [102, 3, 1835008], "type": "standard"]],
    "1000": ["enabled": true, "value": ["parameters": [97, 0, 8650752], "type": "standard"]],  // 🌐⌃A, not ⌃A
]

test("your Mac's own shortcuts, as you've set them, by name (21 Dec)") {
    let macs = MacShortcuts.read(symbolic)
    let name = { (key: String) in MacShortcuts.name(of: KeySpec(key)!, in: macs) }
    check(name("ctrl+Space") == "Select the previous input source", "⌃Space")
    check(name("ctrl+alt+Space") == "Select next source in Input menu", "⌃⌥Space")
    check(name("cmd+Space") == nil, "Spotlight's switched off: free")
    check(name("ctrl+ArrowLeft") == "Move left a space", "on, with macOS's own key: \(name("ctrl+ArrowLeft") ?? "free")")
    check(name("ctrl+ArrowRight") == nil, "off, with macOS's own key: free")
    check(name("shift+cmd+Digit4") == "Save picture of selected area as a file", "not listed: as shipped")
    check(name("ctrl+alt+cmd+KeyF") == "one of your Mac's keyboard shortcuts", "one Friday has no name for")
    check(name("ctrl+KeyA") == nil, "one held with 🌐 isn't the same keys")
    check(name("ctrl+alt+cmd+KeyN") == nil, "free")
    let pristine = MacShortcuts.read([:])  // a Mac that never changed one: its defaults
    check(MacShortcuts.name(of: KeySpec("ctrl+Space")!, in: pristine) == "Select the previous input source", "as shipped")
    check(MacShortcuts.name(of: KeySpec("cmd+Space")!, in: pristine) == "Show Spotlight search", "Spotlight as shipped")
}

test("what macOS says is on now wins over what's kept (22 Dec): every one of its own, the switched off free") {
    // CopySymbolicHotKeys: Carbon's codes and modifiers, 🌐 (1 << 17) said on arrows and F keys whether held or not
    let live = MacShortcuts.live([
        ["kHISymbolicHotKeyCode": 49, "kHISymbolicHotKeyModifiers": 4096, "kHISymbolicHotKeyEnabled": false],
        ["kHISymbolicHotKeyCode": 126, "kHISymbolicHotKeyModifiers": 135168, "kHISymbolicHotKeyEnabled": true],
        ["kHISymbolicHotKeyCode": 2, "kHISymbolicHotKeyModifiers": 4352, "kHISymbolicHotKeyEnabled": true],
        ["kHISymbolicHotKeyCode": 3, "kHISymbolicHotKeyModifiers": 135168, "kHISymbolicHotKeyEnabled": true],
        ["kHISymbolicHotKeyCode": 65535, "kHISymbolicHotKeyModifiers": 0, "kHISymbolicHotKeyEnabled": true],
    ])
    let macs = MacShortcuts.held(live: live, kept: [:])
    let name = { (key: String) in MacShortcuts.name(of: KeySpec(key)!, in: macs) }
    check(name("ctrl+Space") == nil, "one input source, so macOS has it off: free")
    check(name("ctrl+ArrowUp") == "Mission Control", "⌃↑, by its name")
    check(name("ctrl+cmd+KeyD") == "one of your Mac's keyboard shortcuts", "⌃⌘D looks a word up")
    check(name("ctrl+KeyF") == nil, "🌐⌃F isn't ⌃F")
    check(live.count == 2, "off, held with 🌐, or no key at all: none of these; \(live)")
    let unsaid = MacShortcuts.held(live: [], kept: symbolic)
    check(MacShortcuts.name(of: KeySpec("ctrl+Space")!, in: unsaid) == "Select the previous input source", "nothing said: as kept")
    check(!MacShortcuts.current().isEmpty, "this Mac's own are read")
}

test("which keys are taken, and why not (21 Dec)") {
    let macs = MacShortcuts.read(symbolic)
    let fridays: [String: Any] = ["anywhere": true, "open": "ctrl+alt+cmd+KeyF", "new_event": "ctrl+alt+cmd+KeyN",
                                  "ask_claude": "ctrl+Space", "keys": [String: String]()]
    let wanted = ShortcutKeeper.wanted(fridays)
    check(wanted == ["open": "ctrl+alt+cmd+KeyF", "new_event": "ctrl+alt+cmd+KeyN", "ask_claude": "ctrl+Space"], "\(wanted)")
    check(ShortcutKeeper.wanted(fridays.merging(["anywhere": false]) { $1 }).isEmpty, "switched off: none")
    var tried: [String] = []
    let taken = ShortcutKeeper.take(wanted, macs: macs) { action, _ in tried.append(action); return action != "new_event" }
    check(taken == ["ask_claude": "your Mac's “Select the previous input source”", "new_event": "another app uses it",
                    "open": "one of your Mac's keyboard shortcuts"], "\(taken)")  // ⌃⌥⌘F is the Mac's here (999)
    check(tried == ["new_event"], "your Mac's own never tried: \(tried)")
    let pristine = MacShortcuts.read([:])
    check(ShortcutKeeper.take(wanted, macs: pristine) { _, _ in true } == ["ask_claude": "your Mac's “Select the previous input source”"],
          "a Mac as shipped: only ⌃Space left to you")
    check(ShortcutKeeper.take(["open": "ctrl+Numpad1"], macs: []) { _, _ in true } == ["open": "it doesn't work from any app"],
          "a key Friday can't register says so, never nothing")
}

/// Runs work on the main actor and waits for it, the main queue running meanwhile (`waited` would hold it up).
func onMain(_ work: @escaping @MainActor () async -> Void) {
    let done = Waiting<Bool>()
    Task { @MainActor in await work(); done.value = true }
    while done.value == nil { RunLoop.main.run(until: Date().addingTimeInterval(0.005)) }
}

/// Friday and a Mac as the keeper asks them: what's registered now is in `on`, let go of as its token goes.
@MainActor
final class KeysMac {
    final class Token {
        let gone: () -> Void
        init(gone: @escaping () -> Void) { self.gone = gone }
        deinit { gone() }
    }

    var kept: [String: Any] = ["anywhere": true, "open": "ctrl+alt+cmd+KeyF", "new_event": "ctrl+alt+cmd+KeyN",
                               "ask_claude": "ctrl+alt+cmd+KeyA", "keys": ["quickAdd": "q"]]
    var macs: [MacShortcuts.Held] = []
    var others: Set<UInt32> = []  // key codes another app keeps for itself
    var on: [UInt32: () -> Void] = [:]
    var made = 0
    var sent: [(name: String, body: [String: Any])] = []
    var answers = true
    let defaults = UserDefaults(suiteName: "friday-tests-\(UUID().uuidString)")!

    func keeper() -> ShortcutKeeper {
        ShortcutKeeper(ways: .init(
            settings: { ["shortcuts": self.kept] },
            send: { name, body in
                guard self.answers else { return false }
                self.sent.append((name, body))
                if name == "settings_set", let value = body["value"] as? [String: Any] { self.kept = value }
                return true
            },
            macs: { self.macs },
            register: { key, action in
                if self.others.contains(key.code) { return nil }
                self.made += 1
                self.on[key.code] = action
                return Token { MainActor.assumeIsolated { self.on[key.code] = nil } }
            },
            defaults: defaults))
    }

    var reports: [[String: [String: String]]] {
        sent.filter { $0.name == "shortcuts_report" }.compactMap { $0.body["taken"] as? [String: [String: String]] }
    }
}

let keyF = UInt32(kVK_ANSI_F), keyN = UInt32(kVK_ANSI_N), keyA = UInt32(kVK_ANSI_A), keyG = UInt32(kVK_ANSI_G), space = UInt32(kVK_Space)

test("Friday's keys from any app follow its settings at once, no restart (21 Dec)") {
    onMain {
        let mac = KeysMac(), keeper = mac.keeper()
        var did: [String] = []
        keeper.actions = ["open": { did.append("open") }, "ask_claude": { did.append("ask") }]
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyF, keyN, keyA], "all three taken: \(mac.on.keys)")
        mac.on[keyF]?()
        mac.on[keyA]?()
        check(did == ["open", "ask"], "each does its own: \(did)")
        check(mac.reports.map(\.count) == [0], "said once: none refused")
        await keeper.refresh()
        check(mac.made == 3 && mac.reports.count == 1, "nothing changed: nothing let go of, nothing said again")
        mac.kept["open"] = "ctrl+alt+cmd+KeyG"
        check(keeper.heard(["shortcuts": true]), "the page's word is the keeper's")
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyG, keyN, keyA], "the new key taken, the old let go of: \(mac.on.keys)")
        mac.kept["anywhere"] = false
        await keeper.refresh()
        check(mac.on.isEmpty, "switched off: none")
        check(!keeper.heard(["update": "install"]) && !keeper.heard(["quit": true]), "the updater's words aren't")
    }
}

test("a key your Mac starts using is left to it, and taken back when it's free (22 Dec)") {
    onMain {
        let mac = KeysMac(), keeper = mac.keeper()
        mac.kept["ask_claude"] = "ctrl+Space"
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyF, keyN, space], "one input source: ⌃Space is free")
        mac.macs = MacShortcuts.read(["60": ["enabled": true]])  // a second input source added
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyF, keyN], "⌃Space switches input sources again: \(mac.on.keys)")
        check(mac.reports.last == ["ask_claude": ["key": "ctrl+Space", "why": "your Mac's “Select the previous input source”"]],
              "and Settings says why: \(mac.reports)")
        mac.macs = []
        mac.others = [keyF]
        await keeper.refresh()
        check(mac.reports.last == ["open": ["key": "ctrl+alt+cmd+KeyF", "why": "another app uses it"]], "\(mac.reports)")
        mac.others = []  // that app quit
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyF, keyN, space] && mac.reports.last?.isEmpty == true, "taken once it's free: \(mac.on.keys)")
    }
}

test("a report that didn't go through is said again (22 Dec)") {
    onMain {
        let mac = KeysMac(), keeper = mac.keeper()
        mac.others = [keyF]
        mac.answers = false
        await keeper.refresh()
        check(mac.reports.isEmpty, "Friday wasn't answering")
        mac.answers = true
        await keeper.refresh()
        check(mac.reports.last?["open"]?["why"] == "another app uses it", "said on the next look: \(mac.reports)")
    }
}

test("while Settings waits for new keys Friday's own are let go of, so they reach the page (22 Dec)") {
    onMain {
        let mac = KeysMac(), keeper = mac.keeper()
        await keeper.refresh()
        check(keeper.heard(["recording": true]) && mac.on.isEmpty, "let go of at once: ⌃⌥⌘F there would have hidden Friday")
        await keeper.refresh()
        check(mac.on.isEmpty, "and not taken back by the minute's look")
        check(keeper.heard(["recording": false]), "the keys were pressed, or Esc")
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyF, keyN, keyA], "taken again: \(mac.on.keys)")
        _ = keeper.heard(["recording": true])
        await keeper.refresh(now: Date().addingTimeInterval(61))
        check(Set(mac.on.keys) == [keyF, keyN, keyA], "a page that went away doesn't leave them off: \(mac.on.keys)")
    }
}

test("never started, as in Friday Test, the page's word takes no key (22 Dec)") {
    onMain {
        let mac = KeysMac(), keeper = mac.keeper()
        _ = keeper.heard(["shortcuts": true])
        _ = keeper.heard(["recording": false])
        try? await Task.sleep(for: .milliseconds(50))
        check(mac.on.isEmpty && mac.sent.isEmpty, "your Friday keeps them: \(mac.on.keys)")
    }
}

test("hotkeys you had switched off in the app's settings stay off (21 Dec): said to Friday's settings once") {
    onMain {
        let mac = KeysMac(), keeper = mac.keeper()
        mac.defaults.set(false, forKey: "hotkeys")
        mac.answers = false
        await keeper.refresh()
        check(mac.on.isEmpty, "Friday wasn't answering yet: none taken before it's known")
        mac.answers = true
        await keeper.refresh()
        check(mac.on.isEmpty && mac.kept["anywhere"] as? Bool == false, "off, as you had them")
        check((mac.kept["keys"] as? [String: String]) == ["quickAdd": "q"], "the rest of your shortcuts kept: \(mac.kept)")
        mac.kept["anywhere"] = true  // switched on in Settings → Shortcuts
        await keeper.refresh()
        check(Set(mac.on.keys) == [keyF, keyN, keyA], "and not switched off a second time: \(mac.on.keys)")
        let other = KeysMac()
        other.defaults.set(true, forKey: "hotkeys")
        await other.keeper().refresh()
        check(other.sent.allSatisfy { $0.name != "settings_set" }, "had them on: nothing to move")
    }
}

test("keys another app keeps for itself, for real: found, and free again once it quits (22 Dec)") {
    let key = KeySpec("ctrl+alt+shift+cmd+F12")!  // one nobody uses
    let held = { GlobalHotKey.heldElsewhere(keyCode: key.code, modifiers: key.modifiers) }
    check(!held(), "free at first")
    let other = Process(), said = Pipe()
    other.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
    other.arguments = ["--hold-a-key"]
    other.standardOutput = said
    try! other.run()
    _ = said.fileHandleForReading.availableData  // it has the key
    check(held(), "held by another app")
    other.terminate()
    other.waitUntilExit()
    check(!held(), "free again")
}

test("new events Friday made are made once") {
    let defaults = UserDefaults(suiteName: "friday-tests-\(UUID().uuidString)")!
    let made = Made(defaults: defaults)
    check(made.event(for: 41) == nil, "nothing made yet")
    made.keep(41, occurrence: "ABC@1761000000", calendar: "gmail-cal")
    check(made.event(for: 41)?.occurrence == "ABC@1761000000" && made.event(for: 41)?.calendar == "gmail-cal", "kept")
    check(made.event(for: 42) == nil, "only that job's")
    let gone = MacWriter.apply(["id": 7, "op": "create", "calendar": "no-such-calendar", "title": "Salsa",
                                "start": "2026-10-30T22:15:00Z", "end": "2026-10-30T23:15:00Z"],
                               in: EKEventStore(), made: made)
    check(gone["ok"] as? Bool == false && (gone["error"] as? String ?? "").contains("isn't on this Mac"),
          "a calendar not on this Mac says so: \(gone)")
    let missing = MacWriter.apply(["id": 8, "op": "save", "calendar": "no-such-calendar", "event": "ABC@1761000000",
                                   "start": "2026-10-30T22:15:00Z", "end": "2026-10-30T23:15:00Z"],
                                  in: EKEventStore(), made: made)
    check(missing["ok"] as? Bool == false && missing["gone"] as? Bool == true,
          "a change to an event not found says it's gone, for Friday to make it again: \(missing)")
    for op in ["delete", "delete_from"] {
        let deleted = MacWriter.apply(["id": 9, "op": op, "calendar": "no-such-calendar", "event": "ABC@1761000000"],
                                      in: EKEventStore(), made: made)
        check(deleted["ok"] as? Bool == true, "\(op) of an event already gone is done: \(deleted)")
    }
}

test("calendar writes: a move of an event no longer on its calendar is done: Friday makes it where it's going") {
    let moved = MacWriter.apply(["id": 10, "op": "move", "calendar": "no-such-calendar", "event": "ABC@1761000000",
                                 "to": "home"], in: EKEventStore())
    check(moved["ok"] as? Bool == true && moved["event"] == nil && moved["gone"] == nil, "\(moved)")
}

test("the start's ring creeps while it waits, never closing on its own") {
    var last = 0.0
    for tenth in 0 ... 1200 {  // two minutes
        let at = LaunchCurve.frame(at: Double(tenth) / 10, readyAt: nil)
        check(at.fill >= last && at.fill < 0.92, "fill \(at.fill) at \(tenth)")
        check(at.gold == 0 && at.open == 0, "gold or open before ready at \(tenth)")
        last = at.fill
    }
    check(LaunchCurve.creep(1) > 0.3 && LaunchCurve.creep(3) > 0.6, "slow to start: \(LaunchCurve.creep(1)), \(LaunchCurve.creep(3))")
    check(LaunchCurve.creep(0) > 0, "the ring shows where it starts")
}

test("ready, it closes from where it was, turns gold, then opens, without a jump") {
    for ready in [0.2, 1.5, 9.0, 61.0] {
        let before = LaunchCurve.frame(at: ready, readyAt: nil)
        let at = LaunchCurve.frame(at: ready, readyAt: ready)
        check(abs(at.fill - before.fill) < 1e-9, "fill jumps when ready at \(ready)")
        let closed = LaunchCurve.frame(at: ready + LaunchCurve.fill, readyAt: ready)
        check(abs(closed.fill - 1) < 1e-9 && closed.open == 0, "closed but not yet open at \(ready)")
        let gold = LaunchCurve.frame(at: ready + LaunchCurve.goldAt + LaunchCurve.gold, readyAt: ready)
        check(gold.gold == 1 && gold.open == 0, "gold before opening at \(ready)")
        let shown = LaunchCurve.frame(at: ready + LaunchCurve.total, readyAt: ready)
        check(shown.open == 1 && shown.fill == 1, "open by the end at \(ready)")
        var last = LaunchCurve.Frame(fill: 0, gold: 0, open: 0)
        for step in 0 ... 100 {
            let f = LaunchCurve.frame(at: ready + LaunchCurve.total * Double(step) / 100, readyAt: ready)
            check(f.fill >= last.fill && f.gold >= last.gold && f.open >= last.open, "goes back at step \(step)")
            last = f
        }
    }
    check(LaunchCurve.total < 1.5, "the app waits \(LaunchCurve.total) s after it's ready")
    let inGold = LaunchCurve.openAt - (LaunchCurve.goldAt + LaunchCurve.gold)
    check(inGold >= 0.5 && inGold > LaunchCurve.fill, "the gold is held \(inGold) s, the close takes \(LaunchCurve.fill) s")
}

// Friday Test (TestUser): a new user's Friday beside yours.

func scratch() -> URL {
    let url = FileManager.default.temporaryDirectory.appendingPathComponent("friday-test-\(UUID().uuidString)")
    try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
    return url
}

test("this is your Friday unless its Info.plist says Friday Test") {
    check(!TestUser.isTest && TestUser.current == nil, "the tests aren't Friday Test")
    check(Server.port == 8765, "yours stays on 8765: \(Server.port)")
}

test("a test user's server: its folder, its port, calendars read only, no keys") {
    let user = TestUser(folder: "/tmp/fresh/mac-1", port: 8771, claude: true)
    let mac = ["PATH": "/usr/bin", "HOME": "/Users/x", "ANTHROPIC_API_KEY": "sk-a", "OPENAI_API_KEY": "sk-o",
               "FRIDAY_AI_KEY": "k", "FRIDAY_CLAUDE": "/opt/claude", "FRIDAY_DATA_DIR": "/Users/x/.local/share/friday"]
    let serve = user.launch(["serve"], environment: mac)
    check(serve.arguments == ["--data-dir", "/tmp/fresh/mac-1/data", "serve", "--port", "8771"], "\(serve.arguments)")
    check(serve.environment["FRIDAY_DATA_DIR"] == "/tmp/fresh/mac-1/data", "your data folder replaced")
    check(serve.environment["FRIDAY_CONFIG"] == "/tmp/fresh/mac-1/config/friday.toml", "its own config")
    check(serve.environment["FRIDAY_CALENDARS_READ_ONLY"] == "1", "calendars read only")
    check(serve.environment.keys.allSatisfy { !$0.hasSuffix("_API_KEY") } && serve.environment["FRIDAY_AI_KEY"] == nil,
          "no key from the Mac's environment: \(serve.environment.keys.sorted())")
    check(serve.environment["FRIDAY_CLAUDE"] == nil, "with Claude: the usual claude command")
    check(serve.environment["PATH"] == "/usr/bin" && serve.environment["HOME"] == "/Users/x", "the rest kept")
    let without = TestUser(folder: "/tmp/fresh/mac-1", port: 8771, claude: false).launch(["serve"], environment: mac)
    check(without.environment["FRIDAY_CLAUDE"] == "none", "without Claude: none")
    let initial = user.launch(["init", "--timezone", "America/New_York"], environment: mac)
    check(initial.arguments == ["--data-dir", "/tmp/fresh/mac-1/data", "init", "--timezone", "America/New_York"],
          "init takes no port: \(initial.arguments)")
}

test("Server.prepare: yours as before, a test user's in its folder") {
    let installed = Server.Launcher(executable: URL(fileURLWithPath: "/Users/someone/.local/bin/fridayd"))
    let yours = Process()
    Server.prepare(yours, installed, ["serve"], user: nil)
    check(yours.arguments == ["serve"] && yours.environment == nil, "yours inherits the app's environment")
    let theirs = Process()
    Server.prepare(theirs, installed, ["serve"], user: TestUser(folder: "/tmp/f", port: 8770, claude: true))
    check(theirs.arguments == ["--data-dir", "/tmp/f/data", "serve", "--port", "8770"], "\(theirs.arguments ?? [])")
    check(theirs.environment?["FRIDAY_CALENDARS_READ_ONLY"] == "1", "its environment")
}

test("a new test user: a folder of its own, kept, a port nothing uses") {
    let root = scratch(), defaults = UserDefaults(suiteName: "friday-test-\(UUID().uuidString)")!
    var parts = DateComponents()
    (parts.year, parts.month, parts.day, parts.hour, parts.minute, parts.second) = (2026, 10, 29, 0, 30, 12)
    let now = Calendar.current.date(from: parts)!
    check(TestUser.kept(defaults: defaults) == nil, "none kept at first")
    let first = TestUser.make(claude: true, root: root, now: now, defaults: defaults, isFree: { $0 != 8770 })
    check(first.name == "mac-2026-10-29-003012", "named for when: \(first.name)")
    check(first.port == 8771, "8770 is busy: \(first.port)")
    var isDir: ObjCBool = false
    check(FileManager.default.fileExists(atPath: first.folder + "/config", isDirectory: &isDir) && isDir.boolValue,
          "its config folder made")
    check(TestUser.kept(defaults: defaults) == first, "kept for the next start")
    let again = TestUser.make(claude: false, root: root, now: now, defaults: defaults, isFree: { _ in true })
    check(again.name == "mac-2026-10-29-003012-2", "the same second: another folder, \(again.name)")
    check(TestUser.kept(defaults: defaults) == again && !again.claude, "the newest is the one kept")
    check(FileManager.default.fileExists(atPath: first.folder), "the old user's folder stays")
    try? FileManager.default.removeItem(at: root)
}

test("a port: the first free from where it starts, never yours") {
    check(TestUser.freePort(from: 8770, isFree: { _ in true }) == 8770, "the first")
    check(TestUser.freePort(from: 8764, isFree: { $0 != 8764 }) == 8766, "skips the busy one and 8765")
    check(TestUser.freePort(from: 8770, isFree: { $0 > 8775 }) == 8776, "past several")
    let s = socket(AF_INET, SOCK_STREAM, 0)
    var address = sockaddr_in()
    address.sin_family = sa_family_t(AF_INET)
    address.sin_addr.s_addr = inet_addr("127.0.0.1")
    address.sin_port = 0
    var length = socklen_t(MemoryLayout<sockaddr_in>.size)
    _ = withUnsafePointer(to: &address) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(s, $0, length) } }
    listen(s, 1)
    _ = withUnsafeMutablePointer(to: &address) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(s, $0, &length) } }
    let taken = Int(UInt16(bigEndian: address.sin_port))
    check(!TestUser.isFree(taken), "a port something listens on is busy (\(taken))")
    close(s)
    check(TestUser.isFree(taken), "free again once closed (\(taken))")
}

test("Friday Test refuses every change to the Mac's calendars, saying why") {
    let refused = TestCalendars.refuse(["id": 7, "op": "create", "calendar": "Home"])
    check(refused["id"] as? Int == 7 && refused["ok"] as? Bool == false, "\(refused)")
    check(refused["error"] as? String == "Friday Test never changes this Mac's calendars", "said")
    check(TestCalendars.refuse(["op": "delete"]).isEmpty, "a job without an id: nothing to answer")
}

test("Friday Test doesn't send this Mac's calendars unless switched on; your Friday does unless switched off") {
    check(!CalendarBridge.sends(stored: nil, isTest: true), "Friday Test, never set: not sent (a demo to show people)")
    check(CalendarBridge.sends(stored: true, isTest: true), "Friday Test, switched on: sent")
    check(CalendarBridge.sends(stored: nil, isTest: false), "your Friday, never set: sent")
    check(!CalendarBridge.sends(stored: false, isTest: false), "your Friday, switched off: not sent")
}

test("Friday Test opens as a new user each time, unless kept and not started over") {
    check(TestUser.startsNew(keep: false, asked: false), "not kept: new")
    check(!TestUser.startsNew(keep: true, asked: false), "kept: the same user")
    check(TestUser.startsNew(keep: true, asked: true), "Start Over beats keeping")
    let root = scratch(), defaults = UserDefaults(suiteName: "friday-test-\(UUID().uuidString)")!
    let first = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    let second = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    check(first != second && TestUser.kept(defaults: defaults) == second, "two openings, two users")
    defaults.set(true, forKey: TestUser.keepKey)
    check(TestUser.opening(defaults: defaults, root: root, isFree: { _ in true }) == second, "kept: opens as the last one")
    defaults.set(true, forKey: TestUser.askedKey)
    defaults.set(false, forKey: TestUser.claudeKey)
    let over = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    check(over != second && !over.claude, "Start Over without Claude: a new user without it")
    check(!defaults.bool(forKey: TestUser.askedKey), "asked once: the next opening keeps it again")
    check(TestUser.opening(defaults: defaults, root: root, isFree: { _ in true }) == over, "kept from then on")
    try? FileManager.default.removeItem(at: root)
}

test("only the newest test users' folders stay; nothing else there is touched") {
    let root = scratch()
    let names = (1 ... 11).map { String(format: "mac-2026-10-%02d-120000", $0) } + ["mac-2026-10-05-120000-2", "2026-10-28-225128", "current"]
    for n in names { try? FileManager.default.createDirectory(at: root.appendingPathComponent(n), withIntermediateDirectories: true) }
    let stale = TestUser.stale(in: root, keeping: 8).map(\.lastPathComponent)
    check(stale == ["mac-2026-10-01-120000", "mac-2026-10-02-120000", "mac-2026-10-03-120000", "mac-2026-10-04-120000"],
          "the four oldest of twelve: \(stale)")
    check(!stale.contains("2026-10-28-225128") && !stale.contains("current"), "fresh_user.sh's are never Friday Test's")
    let defaults = UserDefaults(suiteName: "friday-test-\(UUID().uuidString)")!
    _ = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    let left = ((try? FileManager.default.contentsOfDirectory(atPath: root.path)) ?? []).filter { $0.hasPrefix("mac-") }
    check(left.count == TestUser.keeping, "a new user, and the newest \(TestUser.keeping) kept: \(left.count)")
    check(FileManager.default.fileExists(atPath: root.appendingPathComponent("2026-10-28-225128").path), "the website's test user stays")
    try? FileManager.default.removeItem(at: root)
}

test("a repeat Friday asks of a Mac event, as EventKit's rule") {
    // 30 Oct: "the friday night salsa that's on this week should be a weekly event"
    let weekly = MacWriter.recurrence("FREQ=WEEKLY;BYDAY=FR")!
    check(weekly.frequency == .weekly && weekly.interval == 1, "every week")
    check(weekly.daysOfTheWeek?.map(\.dayOfTheWeek) == [.friday], "on Fridays")
    check(weekly.recurrenceEnd == nil, "for good")
    let fortnight = MacWriter.recurrence("FREQ=WEEKLY;INTERVAL=2;BYDAY=TH")!
    check(fortnight.interval == 2 && fortnight.daysOfTheWeek?.map(\.dayOfTheWeek) == [.thursday], "every other Thursday")
    let york = TimeZone(identifier: "America/New_York")!
    let until = MacWriter.recurrence("FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261211T235959", zone: york)!
    check(until.daysOfTheWeek?.count == 2, "two days")
    check(until.recurrenceEnd?.endDate == Date(timeIntervalSince1970: 1_797_051_599), "until the 11th, in this Mac's time")
    check(MacWriter.recurrence("FREQ=DAILY;COUNT=5")?.recurrenceEnd?.occurrenceCount == 5, "five times")
    check(MacWriter.recurrence("FREQ=HOURLY") == nil && MacWriter.recurrence("nonsense") == nil, "what it can't read")
}

test("a repeating event's stop date set in Friday changes only its rule's end (4 Dec)") {
    // the user: "update the stop date for calendar into google and mac calendars"
    let york = TimeZone(identifier: "America/New_York")!
    let lectures = MacWriter.recurrence("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH;COUNT=20", zone: york)!
    let ended = MacWriter.ended(lectures, at: "UNTIL=20261211", zone: york)
    check(ended.frequency == .weekly && ended.interval == 2, "its frequency and interval stay")
    check(ended.daysOfTheWeek?.map(\.dayOfTheWeek) == [.tuesday, .thursday], "its days stay")
    check(ended.recurrenceEnd?.endDate == Date(timeIntervalSince1970: 1_797_051_599), "after the 11th's times, this Mac's time")
    check(ended.recurrenceEnd?.occurrenceCount == 0, "a day, not a count")
    check(MacWriter.ended(lectures, at: "", zone: york).recurrenceEnd == nil, "never: no end at all")
    check(MacWriter.ended(ended, at: "UNTIL=20261218", zone: york).recurrenceEnd?.endDate
          == Date(timeIntervalSince1970: 1_797_051_599 + 7 * 86400), "a later day")
}

test("a build with a feed tells its server the feed; every bundled one its version and place (H169)") {
    let home = URL(fileURLWithPath: "/Users/someone")
    let python = URL(fileURLWithPath: "/Applications/Friday.app/Contents/Resources/friday/python/bin/python3.12")
    let downloaded = Server.ThisApp(version: "0.2.0", path: "/Applications/Friday.app",
                                    feed: "https://site.example/updates.json")
    let env = Server.bundledLauncher(python, home: home, exists: { _ in false }, app: downloaded).environment([:])
    check(env["FRIDAY_APP_VERSION"] == "0.2.0" && env["FRIDAY_APP_PATH"] == "/Applications/Friday.app", "its version, its place")
    check(env["FRIDAY_UPDATE_FEED"] == "https://site.example/updates.json", "the feed it looks at")
    let yours = Server.ThisApp(version: "0.2.0", path: "/Applications/Friday.app", feed: nil)
    let built = Server.bundledLauncher(python, home: home, exists: { _ in false }, app: yours).environment([:])
    check(built["FRIDAY_UPDATE_FEED"] == nil && built["FRIDAY_APP_VERSION"] == "0.2.0", "a build without a feed (Friday Test) never looks")
}

test("the version Friday runs is its whole number; macOS's own field has three (16 Dec: .0 everyone's, .1 test users')") {
    check(Server.ThisApp.version(info: ["FridayVersion": "0.9.0.1", "CFBundleShortVersionString": "0.9.0"]) == "0.9.0.1",
          "the whole number, whose line it is in its last")
    check(Server.ThisApp.version(info: ["CFBundleShortVersionString": "0.6.18"]) == "0.6.18",
          "a build from before the lines: macOS's field")
    check(Server.ThisApp.version(info: [:]) == nil, "none: not a bundled app")
}

test("the updater swaps in only a Friday.app the server unpacked into its updates folder") {
    let cache = URL(fileURLWithPath: "/Users/someone/Library/Caches/Friday/updates")
    check(Updater.accepted("/Users/someone/Library/Caches/Friday/updates/0.2.0/Friday.app", cache: cache) != nil, "its own")
    check(Updater.accepted("/Users/someone/Downloads/Friday.app", cache: cache) == nil, "anywhere else")
    check(Updater.accepted("/Users/someone/Library/Caches/Friday/updates/../../../Evil/Friday.app", cache: cache) == nil,
          "not by climbing out")
    check(Updater.accepted("/Users/someone/Library/Caches/Friday/updates/0.2.0/Other.app", cache: cache) == nil,
          "only Friday.app")
}

test("the swap waits for Friday to quit, puts the new app in place, and the old back if it can't") {
    let files = FileManager.default
    let root = files.temporaryDirectory.appendingPathComponent("friday-swap-\(UUID().uuidString)")
    let app = root.appendingPathComponent("Applications/Friday.app")
    let staged = root.appendingPathComponent("updates/0.2.0/Friday.app")
    try? files.createDirectory(at: app, withIntermediateDirectories: true)
    try? files.createDirectory(at: staged, withIntermediateDirectories: true)
    try? "0.1.0".write(to: app.appendingPathComponent("version"), atomically: true, encoding: .utf8)
    try? "0.2.0".write(to: staged.appendingPathComponent("version"), atomically: true, encoding: .utf8)
    func swap(waitingFor pid: Int32) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/sh")
        process.arguments = Updater.swapArguments(pid: pid, app: app, staged: staged, reopen: false, updates: root.appendingPathComponent("updates"))
        try? process.run()
        process.waitUntilExit()
    }
    let gone = Process()
    gone.executableURL = URL(fileURLWithPath: "/usr/bin/true")
    try? gone.run()
    gone.waitUntilExit()  // a Friday that has quit
    swap(waitingFor: gone.processIdentifier)
    let now = try? String(contentsOf: app.appendingPathComponent("version"), encoding: .utf8)
    check(now == "0.2.0", "the new version in place: \(now ?? "nothing")")
    check(!files.fileExists(atPath: staged.path), "moved, not copied")
    let left = (try? files.contentsOfDirectory(atPath: app.deletingLastPathComponent().path)) ?? []
    check(left == ["Friday.app"], "the old one gone: \(left)")
    swap(waitingFor: gone.processIdentifier)  // nothing staged any more: the swap can't happen
    let kept = try? String(contentsOf: app.appendingPathComponent("version"), encoding: .utf8)
    check(kept == "0.2.0", "the app put back when the new one can't be moved in: \(kept ?? "nothing")")
    try? files.removeItem(at: root)
}

test("an update keeps Friday Test's user through the restart, once; then it starts new again as set") {
    let defaults = UserDefaults(suiteName: "friday-test-updated-\(UUID().uuidString)")!
    let root = FileManager.default.temporaryDirectory.appendingPathComponent("friday-fresh-\(UUID().uuidString)")
    let first = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    defaults.set(true, forKey: TestUser.updatedKey)
    let after = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    check(after.folder == first.folder, "the same user after updating")
    check(defaults.object(forKey: TestUser.updatedKey) == nil, "only for that one opening")
    let next = TestUser.opening(defaults: defaults, root: root, isFree: { _ in true })
    check(next.folder != first.folder, "then a new user again, Keep This User being off")
    try? FileManager.default.removeItem(at: root)
}

test("the server stopping while it starts is said with what to do, the detail after (8 Nov)") {
    let busy = Server.startupWords(started: true, log: "ERROR: [Errno 48] error while attempting to bind: address already in use")
    check(busy.hasPrefix("Another app is using Friday's port"), "a taken port: quit the other copy")
    check(busy.contains("What it said:\n") && busy.contains("[Errno 48]"), "the detail stays, below")
    check(Server.startupWords(started: true, log: "sqlite3.OperationalError: database is locked").hasPrefix("Friday's data is in use"), "a locked database")
    check(Server.startupWords(started: true, log: "OSError: [Errno 28] No space left on device").hasPrefix("Your Mac's disk is full"), "a full disk")
    check(Server.startupWords(started: false, log: "The file doesn't exist.").hasPrefix("Friday's server couldn't be opened"), "not opened at all")
    let other = Server.startupWords(started: true, log: "Traceback (most recent call last): …")
    check(other.contains("friday_support@friday-scheduler.com") && !other.hasPrefix("Traceback"), "anything else: plain words first")
    check(Server.startupWords(started: true, log: "  ").hasSuffix("with what happened."), "no detail: no heading, nothing pointed at")
}

test("a reminder reaches Friday with its list and its due as Friday reads it (C100)") {
    check(RemindersPayload.due(DateComponents(year: 2026, month: 11, day: 20)) == "2026-11-20", "a whole day")
    check(RemindersPayload.due(DateComponents(year: 2026, month: 11, day: 20, hour: 17, minute: 5)) == "2026-11-20T17:05",
          "at a time, to the minute")
    check(RemindersPayload.due(DateComponents(year: 2026, month: 11, day: 20, hour: 9)) == "2026-11-20T09:00", "on the hour")
    check(RemindersPayload.due(DateComponents(hour: 9)) == nil, "no day: no due")
    let r = EKReminder(eventStore: EKEventStore())
    r.title = "Pay rent"
    r.dueDateComponents = DateComponents(year: 2026, month: 11, day: 1, hour: 9, minute: 0)
    r.url = URL(string: "https://bank.example")
    let sent = RemindersPayload.reminder(r)
    check(sent["title"] as? String == "Pay rent" && sent["due"] as? String == "2026-11-01T09:00", "\(sent)")
    check(sent["url"] as? String == "https://bank.example" && sent["completed"] as? Bool == false, "\(sent)")
    check(!(sent["id"] as? String ?? "").isEmpty, "known by its own id")
}

test("a reminder says which list it's in by the list's id, which a rename keeps (13 Nov)") {
    let store = EKEventStore()
    let shopping = EKCalendar(for: .reminder, eventStore: store)
    shopping.title = "Shopping List"
    let r = EKReminder(eventStore: store)
    r.title = "Milk"
    r.calendar = shopping
    let sent = RemindersPayload.reminder(r)
    check(sent["list"] as? String == "Shopping List", "\(sent)")
    check(sent["list_id"] as? String == shopping.calendarIdentifier && !shopping.calendarIdentifier.isEmpty, "\(sent)")
    let body = RemindersPayload.body(reminders: [sent], lists: [shopping])
    let lists = body["lists"] as? [[String: Any]] ?? []
    check(lists.count == 1 && lists[0]["id"] as? String == shopping.calendarIdentifier, "\(body)")
    check(lists[0]["title"] as? String == "Shopping List", "\(body)")
    shopping.title = "Groceries"
    check(RemindersPayload.list(shopping)["id"] as? String == lists[0]["id"] as? String, "renamed: the same list")
    let loose = EKReminder(eventStore: store)
    check(RemindersPayload.reminder(loose)["list_id"] as? String == "", "in no list: none")
}

test("done or opened again in Friday is made on the reminder, once, and a refusal said (C100)") {
    let r = EKReminder(eventStore: EKEventStore())
    var saved = 0
    let done = ReminderWriter.apply("done", to: r, id: 4) { _ in saved += 1 }
    check(r.isCompleted && saved == 1 && done["ok"] as? Bool == true && done["id"] as? Int == 4, "ticked off")
    _ = ReminderWriter.apply("done", to: r, id: 5) { _ in saved += 1 }
    check(saved == 1, "already done: not saved again")
    struct No: LocalizedError { var errorDescription: String? { "The list is read-only" } }
    let refused = ReminderWriter.apply("reopen", to: r, id: 6) { _ in throw No() }
    check(r.isCompleted && refused["ok"] as? Bool == false && refused["error"] as? String == "The list is read-only",
          "refused: left as it was, the reason said")
    check(ReminderWriter.apply("delete", to: r, id: 7) { _ in saved += 1 }["ok"] as? Bool == false && saved == 1,
          "only done and reopen")
    let test = ReminderWriter.refuse(["id": 8])
    check(test["ok"] as? Bool == false && test["error"] as? String == ReminderWriter.refusal, "Friday Test changes none of yours")
}

test("Things' to-dos read from its AppleScript answer: the open ones, their deadline and When day (C108)") {
    func list(_ items: [NSAppleEventDescriptor]) -> NSAppleEventDescriptor {
        let out = NSAppleEventDescriptor.list()
        for (i, d) in items.enumerated() { out.insert(d, at: i + 1) }
        return out
    }
    func status(_ code: String) -> NSAppleEventDescriptor { NSAppleEventDescriptor(enumCode: ThingsScript.code(code)) }
    let nov20 = Calendar.current.date(from: DateComponents(year: 2026, month: 11, day: 20, hour: 0))!
    let answer = list([
        list([NSAppleEventDescriptor(string: "A1"), NSAppleEventDescriptor(string: "B2")]),
        list([NSAppleEventDescriptor(string: "File taxes"), NSAppleEventDescriptor(string: "Done already")]),
        list([NSAppleEventDescriptor(string: "Forms in the drawer"), NSAppleEventDescriptor(string: "")]),
        list([NSAppleEventDescriptor(date: nov20), NSAppleEventDescriptor.null()]),
        list([NSAppleEventDescriptor.null(), NSAppleEventDescriptor(date: nov20)]),
        list([status("tdio"), status("tdcm")]),
    ])
    let todos = ThingsScript.todos(answer, list: "Today")
    check(todos.count == 1, "only the open one: \(todos)")
    check(todos.first?["id"] as? String == "A1" && todos.first?["due"] as? String == "2026-11-20", "\(todos)")
    check(todos.first?["when"] == nil && todos.first?["list"] as? String == "Today", "no When day: none sent")
    check(ThingsScript.todos(list([list([]), list([]), list([]), list([]), list([]), list([])]), list: "Inbox").isEmpty,
          "an empty list")
}

test("a Things to-do is ticked only by an id that can't break out of the script; Friday Test ticks none (C108)") {
    let sneaky = waited { await ThingsScript.apply(["id": 3, "external_id": "A1\" to open\ndo shell script \"rm", "op": "done"]) }
    check(sneaky["ok"] as? Bool == false, "an id with quotes isn't put in a script")
    check(waited { await ThingsScript.apply(["id": 4, "external_id": "A1", "op": "delete"]) }["ok"] as? Bool == false, "only done and reopen")
    check(ThingsScript.refuse(["id": 5])["error"] as? String == ThingsScript.refusal, "Friday Test changes none of yours")
}

test("the plan's calendar holds exactly the plan: made, moved, renamed, gone, a duplicate removed (C113)") {
    let t0 = Date(timeIntervalSince1970: 1_792_000_000)
    let at = { (m: Double) in t0.addingTimeInterval(m * 60) }
    let have = [
        PlanCalendar.Have(key: "1@a", title: "essay", start: at(0), end: at(90), id: "e1"),
        PlanCalendar.Have(key: "2@b", title: "lab", start: at(120), end: at(180), id: "e2"),
        PlanCalendar.Have(key: "3@c", title: "gone", start: at(200), end: at(260), id: "e3"),
        PlanCalendar.Have(key: "1@a", title: "essay", start: at(0), end: at(90), id: "e4"),
    ]
    let wanted = [
        PlanCalendar.Wanted(key: "1@a", title: "essay", start: at(0), end: at(90)),
        PlanCalendar.Wanted(key: "2@b", title: "lab report", start: at(150), end: at(210)),
        PlanCalendar.Wanted(key: "4@d", title: "reading", start: at(300), end: at(330)),
    ]
    let (make, change, remove) = PlanCalendar.changes(have: have, wanted: wanted)
    check(make.map(\.key) == ["4@d"], "made: \(make)")
    check(change.map { $0.0.id } == ["e2"], "changed: the lab, moved and renamed")
    check(Set(remove.map(\.id)) == ["e3", "e4"], "removed: the gone block and the duplicate: \(remove)")
    let none = PlanCalendar.changes(have: Array(have.prefix(1)), wanted: Array(wanted.prefix(1)))
    check(none.make.isEmpty && none.change.isEmpty && none.remove.isEmpty, "as it is: nothing touched")
    let read = PlanCalendar.wanted([["key": "1@a", "title": "essay", "start": "2026-10-19T14:00:00Z", "end": "2026-10-19T15:30:00Z"],
                                    ["key": "bad", "title": "x", "start": "2026-10-19T15:00:00Z", "end": "2026-10-19T14:00:00Z"]])
    check(read.count == 1 && read[0].end.timeIntervalSince(read[0].start) == 5400, "the server's blocks read; a backwards one left out")
    check(read[0].allDay == false, "a block of the plan is timed")
}

test("a break is one all-day event on the plan's calendar, changed when it turns timed or back (19 Nov)") {
    let read = PlanCalendar.wanted([["key": "break:3", "title": "Fall break", "start": "2026-10-21T00:00:00-04:00",
                                     "end": "2026-10-24T00:00:00-04:00", "all_day": true]])
    check(read.count == 1 && read[0].allDay && read[0].end.timeIntervalSince(read[0].start) == 3 * 86400, "read as three whole days")
    let timed = PlanCalendar.Have(key: "break:3", title: "Fall break", start: read[0].start, end: read[0].end, id: "e9")
    check(PlanCalendar.changes(have: [timed], wanted: read).change.count == 1, "an event that isn't all-day yet is changed to one")
    let same = PlanCalendar.Have(key: "break:3", title: "Fall break", start: read[0].start, end: read[0].end, id: "e9", allDay: true)
    check(PlanCalendar.changes(have: [same], wanted: read).change.isEmpty, "as it is: nothing touched")
}

test("Friday's links: add a to-do, open a page or a new box; anything else is ignored (C114)") {
    let link = { (s: String) in FridayLink.of(URL(string: s)!, scheme: "friday") }
    check(link("friday://add?text=essay%203h%20due%20fri") == .add("essay 3h due fri"), "a to-do, as the add box reads it")
    check(link("friday://add?text=%20%20") == nil && link("friday://add") == nil, "nothing to add: nothing")
    check(link("friday://open?page=Inbox") == .open(.go("/inbox")) && link("friday://open") == .open(.go("/")), "a page")
    check(link("friday://open?page=passwords") == nil, "a page Friday doesn't have")
    check(link("friday://new?what=event") == .open(.newEvent) && link("friday://new") == .open(.newTodo), "a new box")
    check(link("fridaytest://add?text=x") == nil, "Friday Test's links aren't Friday's")
    check(FridayLink.of(URL(string: "fridaytest://add?text=x")!, scheme: "fridaytest") == .add("x"), "and the other way")
    check(link("friday://delete?all=1") == nil, "anything else: ignored")
    // H233: the join page's Accept invite hands the invite to Friday, which joins with it on Settings → Updates
    check(link("friday://join?invite=Inv1te-abcdefghijklmnop") == .open(.join("Inv1te-abcdefghijklmnop")), "an invite")
    check(link("friday://join?invite=short") == nil && link("friday://join") == nil, "no invite: nothing")
    check(link("friday://join?invite=%3Cscript%3Exxxxxxxxxxxxxxxx") == nil, "only an invite's letters")
    check(HostAction.join("Inv1te-abcdefghijklmnop").script.contains(#""action":"join","argument":"Inv1te-abcdefghijklmnop""#),
          "the page is sent the invite")
}

test("a + in a link's text is a +, %2B one too, and %20 or a space a space (the audit, 12 Nov)") {
    let link = { (s: String) in FridayLink.of(URL(string: s)!, scheme: "friday") }
    check(link("friday://add?text=C++%20homework") == .add("C++ homework"), "C++ stays C++, not \"C  \"")
    check(link("friday://add?text=+1%20call%20mom") == .add("+1 call mom"), "+1 keeps its +")
    check(link("friday://add?text=essay+3h") == .add("essay+3h"), "a + is never read as a space (a link isn't a form)")
    check(link("friday://add?text=a%2Bb%20c") == .add("a+b c"), "%2B is a +, %20 a space")
    check(link("friday://add?text=%2B%2B") == .add("++"), "only pluses")
    check(link("friday://add?text=+") == .add("+") && link("friday://add?text=%2B") == .add("+"), "a + alone is something to add")
    // Shortcuts' Open URLs hands over the text as typed; macOS encodes its spaces, never its pluses
    if let typed = URL(string: "friday://add?text=C++ 2h due fri") {
        check(FridayLink.of(typed, scheme: "friday") == .add("C++ 2h due fri"), "typed with spaces: \(typed.absoluteString)")
    }
}

test("an add link's text is everything after text=, & and # included, as Shortcuts sends it (13 Nov)") {
    let link = { (s: String) in FridayLink.of(URL(string: s)!, scheme: "friday") }
    // Shortcuts' Open URLs puts the Provided Input after text= as it is: an & or # in it isn't a new part of the link
    check(link("friday://add?text=Tom%20&%20Jerry%20due%20fri") == .add("Tom & Jerry due fri"), "an & stays in the text")
    check(link("friday://add?text=read%20ch.%204#2") == .add("read ch. 4#2"), "a # stays in the text")
    check(link("friday://add?text=Q&A%20prep%20#cs2110") == .add("Q&A prep #cs2110"), "both, and a #tag")
    check(link("friday://add?text=a&b=c") == .add("a&b=c"), "even what looks like another setting")
    check(link("friday://add?text=Tom%20%26%20Jerry") == .add("Tom & Jerry"), "an encoded & (%26) is an & too")
    check(link("friday://add?text=100%25%20done") == .add("100% done"), "%25 is a %")
    check(link("friday://add?text=C++%20#1") == .add("C++ #1"), "a + stays a +")
    check(link("friday://add?text=&") == .add("&") && link("friday://add?text=#") == .add("#"), "an & or # alone is text")
    if let typed = URL(string: "friday://add?text=Tom & Jerry 2h") {
        check(FridayLink.of(typed, scheme: "friday") == .add("Tom & Jerry 2h"), "typed with spaces: \(typed.absoluteString)")
    }
    check(link("friday://open?page=inbox&x=1") == .open(.go("/inbox")), "open and new still read their settings")
}

test("a server left over from a Friday that's gone is stopped; a hand-started one or a live app's is used") {
    let theirs: [String: Any] = ["server_build": "old", "server_orphan": true, "server_pid": 4242]
    check(Server.leftover(theirs, mine: "new") == 4242, "another build's, its app gone: stopped")
    check(Server.leftover(theirs, mine: "old") == 4242, "this build's own too, since 23 Dec: Friday can't stop it on Quit")
    check(Server.leftover(theirs.merging(["server_orphan": false]) { $1 }, mine: "new") == nil, "its app still open: used")
    check(Server.leftover(["server_orphan": true, "server_pid": 4242], mine: "new") == nil, "started by hand: used")
    check(Server.leftover(theirs, mine: nil) == nil, "a build without a stamp stops nothing")
    check(Server.leftover(theirs.merging(["server_pid": 1]) { $1 }, mine: "new") == nil, "never launchd")
}

test("the server's output is read until it stops, then no more (audit, 12 Nov: the end was read for ever)") {
    final class Count: @unchecked Sendable {
        var calls = 0
        var text = ""
        let lock = NSLock()
    }
    let count = Count()
    let echo = Process()
    echo.executableURL = URL(fileURLWithPath: "/bin/echo")
    echo.arguments = ["Uvicorn running"]
    let pipe = Pipe()
    echo.standardOutput = pipe
    pipe.fileHandleForReading.readabilityHandler = Server.reader { text in
        count.lock.lock()
        count.calls += 1
        count.text += text
        count.lock.unlock()
    }
    try? echo.run()
    echo.waitUntilExit()
    Thread.sleep(forTimeInterval: 0.5)
    count.lock.lock()
    let (calls, text) = (count.calls, count.text)
    count.lock.unlock()
    check(text == "Uvicorn running\n", "what it said: \(text)")
    check(calls < 5, "read \(calls) times after it stopped")
    check(pipe.fileHandleForReading.readabilityHandler == nil, "stopped reading at the end")
}

test("a calendar or reminders body counts as unchanged only when it's the same, not just as long (audit, 12 Nov)") {
    let header = String(repeating: "x", count: 90)
    let ten = Data("\(header)10:00".utf8), eleven = Data("\(header)11:00".utf8)
    let now = Date()
    check(!MacPayload.unchanged(eleven, since: (ten, now), now: now), "an event moved an hour is a change")
    check(MacPayload.unchanged(ten, since: (ten, now.addingTimeInterval(-60)), now: now), "the same within the hour")
    check(!MacPayload.unchanged(ten, since: (ten, now.addingTimeInterval(-3700)), now: now), "sent again after an hour")
}

test("a swap that can't move the old app aside opens it again, rather than leaving Friday closed") {
    let files = FileManager.default
    let root = files.temporaryDirectory.appendingPathComponent("friday-stuck-\(UUID().uuidString)")
    let folder = root.appendingPathComponent("Applications")
    let app = folder.appendingPathComponent("Friday.app")
    let staged = root.appendingPathComponent("updates/0.2.0/Friday.app")
    let bin = root.appendingPathComponent("bin")
    try? files.createDirectory(at: app, withIntermediateDirectories: true)
    try? files.createDirectory(at: staged, withIntermediateDirectories: true)
    try? files.createDirectory(at: bin, withIntermediateDirectories: true)
    // `open` stood in for: it notes what it was asked to open
    let opened = root.appendingPathComponent("opened")
    let open = bin.appendingPathComponent("open")
    try? "#!/bin/sh\necho \"$1\" > '\(opened.path)'\n".write(to: open, atomically: true, encoding: .utf8)
    try? files.setAttributes([.posixPermissions: 0o755], ofItemAtPath: open.path)
    try? files.setAttributes([.posixPermissions: 0o555], ofItemAtPath: folder.path)  // Friday.app can't be moved
    let gone = Process()
    gone.executableURL = URL(fileURLWithPath: "/usr/bin/true")
    try? gone.run()
    gone.waitUntilExit()
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/bin/sh")
    process.arguments = Updater.swapArguments(pid: gone.processIdentifier, app: app, staged: staged, reopen: true, updates: root.appendingPathComponent("updates"))
    process.environment = ["PATH": "\(bin.path):/usr/bin:/bin"]
    try? process.run()
    process.waitUntilExit()
    let said = (try? String(contentsOf: opened, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
    check(process.terminationStatus == 1, "it says it failed")
    check(said == app.path, "the old Friday opened again: \(said ?? "nothing")")
    check(files.fileExists(atPath: staged.path), "the new one left where it was")
    try? files.setAttributes([.posixPermissions: 0o755], ofItemAtPath: folder.path)
    try? files.removeItem(at: root)
}

test("a server that stops by itself is started again, but not a fourth time in five minutes (audit, 12 Nov)") {
    let now = Date()
    check(Server.restartAgain(after: [], now: now), "the first time")
    check(Server.restartAgain(after: [now.addingTimeInterval(-60), now.addingTimeInterval(-30)], now: now), "the third")
    let three = [now.addingTimeInterval(-200), now.addingTimeInterval(-60), now.addingTimeInterval(-30)]
    check(!Server.restartAgain(after: three, now: now), "not a fourth within five minutes")
    check(Server.restartAgain(after: three.map { $0.addingTimeInterval(-400) }, now: now), "long ago don't count")
}

// 19 Nov, a client's screenshot: "Friday's server isn't running. Another app is using Friday's port" (most likely
// Anki's AnkiConnect, on 8765 too); you: "lets do that", "test this thoroughly w edge cases". Real processes here use
// spare ports, never 8765, where your own Friday is.

test("who holds a port, from lsof: each process once, whatever else lsof says") {
    let two = "p501\ncpython3.12\nf24\np501\ncpython3.12\nf25\np777\ncAnki\nf9\n"
    check(PortChoice.holders(two) == [.init(pid: 501, command: "python3.12"), .init(pid: 777, command: "Anki")], "IPv4 and IPv6 list a process twice: \(PortChoice.holders(two))")
    check(PortChoice.holders("").isEmpty && PortChoice.holders("\n\n").isEmpty, "nothing listening: no one")
    check(PortChoice.holders("cpython\np12\n").isEmpty, "a command before any process isn't anyone's")
    check(PortChoice.holders("pnot-a-number\ncx\n").isEmpty, "a broken line is passed over")
}

test("a Friday server is told by its program; nothing else is ever taken for one") {
    check(PortChoice.isFriday(arguments: "/Applications/Friday.app/Contents/Resources/friday/python/bin/python3.12 -P -m friday.server.main serve"), "the app's own, as it really runs")
    check(PortChoice.isFriday(arguments: "/Users/a/.local/bin/fridayd serve --port 8765"), "started by hand")
    check(PortChoice.isFriday(arguments: "/Users/a/code/.venv/bin/python /Users/a/code/.venv/bin/fridayd demo --port 8799"), "under uv, a demo")
    check(!PortChoice.isFriday(arguments: "/usr/bin/python3 -m http.server 8765"), "someone's web server")
    check(!PortChoice.isFriday(arguments: "/Applications/Anki.app/Contents/MacOS/anki"), "Anki")
    check(!PortChoice.isFriday(arguments: "/usr/bin/python3 /Users/a/fridayd_notes.py"), "a file only named like it")
    check(!PortChoice.isFriday(arguments: ""), "a process gone: nothing")
}

test("what holds the port is named in a sentence") {
    check(PortChoice.name(.init(pid: 1, command: "Anki")) == "Anki" && PortChoice.name(.init(pid: 1, command: "anki")) == "Anki", "Anki, however lsof spells it")
    check(PortChoice.name(.init(pid: 1, command: "node")) == "node", "else its command")
    check(PortChoice.name(.init(pid: 1, command: " ")) == "Another app", "no name: another app")
}

test("the next port skips the busy ones, 8765 and Friday Test's") {
    check(PortChoice.next(after: 8765, isFree: { _ in true }) == 8766, "the one after")
    check(PortChoice.next(after: 8765, isFree: { $0 > 8767 }) == 8768, "past the busy ones")
    check(PortChoice.next(after: 8769, isFree: { $0 > 8769 }) == 8800, "past Friday Test's 8770-8799: \(PortChoice.next(after: 8769, isFree: { $0 > 8769 }))")
    check(PortChoice.next(after: 8766, isFree: { $0 != 8767 }) == 8768, "moved once already, moving again")
    check(PortChoice.next(after: 65534, isFree: { $0 == 8766 }) == 8766, "from the top it starts again low")
    check(PortChoice.next(after: 8765, isFree: { _ in false }) == 8765, "none free: stays, and says what holds it")
}

test("the friday command is told the port, and nothing of yours is lost") {
    check(PortChoice.cliToml(nil, port: 8766) == "server = \"http://127.0.0.1:8766\"\n", "no file: made: \(PortChoice.cliToml(nil, port: 8766) ?? "nil")")
    check(PortChoice.cliToml(nil, port: 8765) == nil, "on 8765 with no file: the command's own default, nothing written")
    let mine = "token = \"abc\"\n\n[colors]\nlate = \"red\"\n"
    check(PortChoice.cliToml(mine, port: 8766) == "token = \"abc\"\n\nserver = \"http://127.0.0.1:8766\"\n[colors]\nlate = \"red\"\n", "added before the first table, the rest as it was: \(PortChoice.cliToml(mine, port: 8766) ?? "nil")")
    check(PortChoice.cliToml("server = \"http://localhost:8765\"\ntoken = \"abc\"", port: 8766) == "server = \"http://127.0.0.1:8766\"\ntoken = \"abc\"", "this Mac's: changed")
    check(PortChoice.cliToml("server = \"http://127.0.0.1:8766\"\n", port: 8766) == nil, "already right: not written again")
    check(PortChoice.cliToml("server = \"http://work-mac.tailnet.ts.net:8765\"\n", port: 8766) == nil, "a server on another machine is yours: left alone")
    check(PortChoice.cliToml("server = 'http://localhost:8766'\n", port: 8765) == "server = \"http://127.0.0.1:8765\"\n", "back on 8765, single quotes and all")
}

test("tellCommand writes the friday command's file, making its folder") {
    let folder = scratch()
    let file = folder.appendingPathComponent("config/friday/cli.toml")
    PortChoice.tellCommand(port: 8766, file: file)
    check((try? String(contentsOf: file, encoding: .utf8)) == "server = \"http://127.0.0.1:8766\"\n", "written")
    try? "server = \"http://elsewhere:9000\"\n".write(to: file, atomically: true, encoding: .utf8)
    PortChoice.tellCommand(port: 8767, file: file)
    check((try? String(contentsOf: file, encoding: .utf8)) == "server = \"http://elsewhere:9000\"\n", "yours elsewhere: untouched")
}

test("your Friday's port: 8765, or the one it moved to") {
    let key = PortChoice.defaultsKey
    UserDefaults.standard.removeObject(forKey: key)
    check(Server.port == 8765, "nothing kept: 8765")
    UserDefaults.standard.set(8766, forKey: key)
    check(Server.port == 8766 && Server.base.absoluteString == "http://127.0.0.1:8766/", "moved: 8766, and the window asks there")
    UserDefaults.standard.removeObject(forKey: key)
    check(Server.port == 8765, "back")
}

test("when it can't start, the words name what holds the port") {
    let log = "ERROR: [Errno 48] error while attempting to bind on address ('127.0.0.1', 8765): address already in use"
    let named = Server.startupWords(started: true, log: log, heldBy: "Anki")
    check(named.hasPrefix("Anki is using Friday's port, and no other port was free. Quit Anki, then press Try again"), named)
    check(Server.startupWords(started: true, log: log).hasPrefix("Another app is using Friday's port."), "no name: as before")
}

/// A free port on this Mac, not 8765 nor Friday Test's.
func sparePort() -> Int { PortChoice.next(after: 8840, isFree: TestUser.isFree) }

/// A process from a script, holding `port`; ended by the caller.
func holding(_ port: Int, as name: String, script: String) -> Process {
    let folder = scratch()
    let file = folder.appendingPathComponent(name)
    try? script.write(to: file, atomically: true, encoding: .utf8)
    chmod(file.path, 0o755)
    let process = Process()
    process.executableURL = file
    process.arguments = [String(port)]
    process.standardOutput = FileHandle.nullDevice
    process.standardError = FileHandle.nullDevice
    try? process.run()
    for _ in 0 ..< 50 where TestUser.isFree(port) { usleep(100_000) }
    return process
}

let listenForever = """
#!/usr/bin/env python3
import socket, sys, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen(5)
time.sleep(600)
"""

test("another app on the port, for real: found, not taken for Friday, never stopped, and Friday moves past it") {
    let port = sparePort()
    let other = holding(port, as: "notes-server", script: listenForever)
    defer { other.terminate(); other.waitUntilExit() }
    check(!TestUser.isFree(port), "it holds \(port)")
    let found = PortChoice.listening(on: port)
    check(found.map(\.pid) == [other.processIdentifier], "lsof finds it: \(found)")
    check(!PortChoice.isFriday(arguments: PortChoice.arguments(of: other.processIdentifier)), "not Friday: \(PortChoice.arguments(of: other.processIdentifier))")
    let moved = PortChoice.next(after: port, isFree: TestUser.isFree)
    check(moved != port && TestUser.isFree(moved), "the next free port: \(moved)")
    check(other.isRunning, "still running: another app's is never stopped")
}

test("a Friday server that holds the port and never answers, for real: found and stopped, and the port is free") {
    let port = sparePort()
    let stuck = holding(port, as: "fridayd", script: listenForever)  // named as Friday's server is, and silent
    defer { if stuck.isRunning { stuck.terminate() } }
    let found = PortChoice.listening(on: port)
    check(found.count == 1 && PortChoice.isFriday(arguments: PortChoice.arguments(of: found[0].pid)), "taken for Friday: \(found)")
    PortChoice.stop(found[0].pid) { TestUser.isFree(port) }
    check(TestUser.isFree(port), "the port is free after")
    stuck.waitUntilExit()
    check(!stuck.isRunning, "and it's gone")
}

test("one that ignores being asked to stop is made to") {
    let port = sparePort()
    let stubborn = holding(port, as: "fridayd", script: listenForever.replacingOccurrences(of: "import socket, sys, time", with: "import signal, socket, sys, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)"))
    defer { if stubborn.isRunning { kill(stubborn.processIdentifier, SIGKILL) } }
    PortChoice.stop(stubborn.processIdentifier) { TestUser.isFree(port) }
    check(TestUser.isFree(port), "free after SIGKILL")
}

test("nothing listening: no one to stop or move for") {
    let port = sparePort()
    check(TestUser.isFree(port) && PortChoice.listening(on: port).isEmpty, "free and no holder")
}


// MARK: - The iPhone link (C94, C143–C145, 9 Dec): the Mac's side, against a store and a server made up here

final class Waiting<T>: @unchecked Sendable { var value: T? }

/// What the link's async work comes to, waited for: these tests are a plain executable.
func waited<T>(_ work: @escaping () async -> T) -> T {
    let box = Waiting<T>(), done = DispatchSemaphore(value: 0)
    Task.detached { box.value = await work(); done.signal() }
    done.wait()
    return box.value!
}

/// The zone as CloudKit's private database keeps it (the contract tests/phone/test_standin.py holds the stand-in to).
final class MemoryStore: RecordStore {
    var records: [String: (record: LinkRecord, change: Int)] = [:]
    var deleted: [String: Int] = [:]
    var change = 0
    var failSaves = false
    var failChanges = false
    var saved: [LinkRecord] = []
    var zone = true  // made by a phone: until it is, the Mac reads and saves nothing
    var reads = 0
    var refusing: Set<String> = []  // tokens refused, as iCloud refuses one from a zone made again
    var dropped = false  // the zone's data deleted from iCloud: nothing there, and anything saved would make it again
    struct Refused: Error {}
    struct Dropped: Error {}
    // one at a time, as iCloud answers: the link saves and deletes from several tasks at once (24 Dec: the tests crashed
    // now and then, two of them inside `records` together)
    private let one = NSLock()

    func passing(_ error: Error) -> Bool { !(error is Refused) && !(error is Dropped) }
    func gone(_ error: Error) -> Bool { error is Dropped }

    func hasZone() async throws -> Bool {
        if failChanges { throw StandInStore.Refused(status: 503) }
        return zone
    }

    func save(_ record: LinkRecord) async throws {
        if failSaves { throw StandInStore.Refused(status: 503) }
        try one.withLock {
            if dropped { saved.append(record); throw Dropped() }
            change += 1
            records[record.name] = (record, change)
            deleted[record.name] = nil
            saved.append(record)
        }
    }

    func delete(_ name: String) async throws {
        one.withLock {
            guard records.removeValue(forKey: name) != nil else { return }
            change += 1
            deleted[name] = change
        }
    }

    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        if failChanges { throw StandInStore.Refused(status: 503) }
        if dropped { throw Dropped() }
        return try one.withLock {
            reads += 1
            if let token, refusing.contains(token) { throw Refused() }
            let since = Int(token ?? "0") ?? 0
            let changed = records.values.filter { $0.change > since }.sorted { $0.change < $1.change }.map(\.record)
            let gone = deleted.filter { $0.value > since }.sorted { $0.value < $1.value }.map(\.key)
            return (changed, gone, String(change))
        }
    }

    /// As the phone saves a change it made; `at`: when iCloud got it, as it says for each record.
    func phoneSends(_ id: String, _ name: String, _ input: String = "{}", at: Date? = nil) {
        let made = LinkRecord(type: "Command", name: "command/\(id)", fields: ["name": name, "input": input], at: at)
        _ = waited { try? await self.save(made) }
    }
}

/// Friday's server, made up: answers each change as told, and keeps what it was sent.
final class FakeFriday: FridayAPI {
    var snapshot: [String: Any]? = ["version": 1, "generation": 7, "made": "2026-12-09T15:00", "badge": 2]
    var sent: [(command: String, input: [String: Any], once: String)] = []
    var zones: [String?] = []  // the time zone each change's times are in, as sent with it
    var answers: [String: (status: Int, answer: Any?)] = [:]
    var silent = false
    var told: [(command: String, input: [String: Any])] = []

    func query(_ name: String) async -> Any? { name == "phone_snapshot" ? snapshot : nil }
    var asked: [(name: String, input: [String: Any])] = []
    var replies: [String: (status: Int, answer: Any?)] = [:]

    var thinking = false  // a question takes until this is off, as the planner takes minutes

    func ask(_ name: String, _ input: [String: Any]) async -> (status: Int, answer: Any?)? {
        if silent { return nil }
        asked.append((name, input))
        let began = Date()  // no longer than 2 seconds: a link that waits for it fails its test, and goes on
        while thinking, Date().timeIntervalSince(began) < 2 { try? await Task.sleep(nanoseconds: 2_000_000) }
        return replies[name] ?? (200, ["asked": name])
    }

    var looked: [(path: String, body: [String: Any]?)] = []  // what a page of the phone's asked, and its answers by path
    var pages: [String: (status: Int, answer: Any?)] = [:]
    private let looking = NSLock()

    func look(_ path: String, _ body: [String: Any]?) async -> (status: Int, body: String)? {
        if silent { return nil }
        return looking.withLock {  // several at once
            looked.append((path, body))
            let (status, answer) = pages[path] ?? (200, ["path": path])
            return (status, answer as? String ?? PhonePage.text(answer))
        }
    }

    func tell(_ command: String, _ input: [String: Any]) async -> Bool {
        if silent { return false }
        told.append((command, input))
        return true
    }

    func send(_ command: String, _ input: [String: Any], once: String, zone: String?) async -> (status: Int, answer: Any?)? {
        if silent { return nil }
        zones.append(zone)
        sent.append((command, input, once))
        return answers[command] ?? (200, ["command_id": sent.count, "result": ["message": "Done: \(command)"]])
    }
}

func linked() -> (PhoneLink, MemoryStore, FakeFriday) {
    let store = MemoryStore(), friday = FakeFriday()
    return (PhoneLink(store: store, api: friday, mac: "mac-1"), store, friday)
}

test("phone link: until a phone shows up (the zone it makes), the Mac reads and saves nothing in iCloud") {
    // 14 Dec, the user chose "When a phone shows up": a release links through iCloud's Production side, and a Mac
    // without the iPhone app kept its plan in iCloud every ten minutes
    let (link, store, _) = linked()
    store.zone = false
    waited { await link.round() }
    waited { await link.round() }
    check(store.saved.isEmpty && store.reads == 0 && !link.phoneHere, "no phone: nothing read or saved")
    // nothing said in Settings → Phone: the iPhone app isn't in the App Store yet for everyone it'd send there
    check(link.report == nil, "Settings → Phone says nothing: \(String(describing: link.report))")
    store.zone = true  // the iPhone app opened
    waited { await link.round() }
    check(link.phoneHere && store.saved.count == 1 && store.saved[0].type == "Snapshot", "a phone: the plan saved")
    check(link.report == .linked, "linked")
    store.zone = false  // once here, not asked again
    waited { await link.round() }
    check(link.phoneHere && store.reads == 2, "still linked: \(store.reads) reads")
    let (offline, offlineStore, _) = linked()
    offlineStore.failChanges = true
    waited { await offline.round() }
    check(offline.report == nil && offlineStore.saved.isEmpty && !offline.phoneHere, "no phone, iCloud out of reach: quiet")
}

test("phone link: a token the zone refuses is dropped and the zone read from its start, each change answered once") {
    // 15 Dec, the iPhone stuck on "Can't reach iCloud": a refused token was asked with every round, for good. The
    // Mac's token is a running app's (not kept); a phone making the zone again refuses it as well
    let (link, store, friday) = linked()
    waited { await link.round() }
    store.phoneSends("a", "add", "{\"text\":\"Buy milk\"}")
    waited { await link.round() }
    check(friday.sent.count == 1, "answered: \(friday.sent.count)")
    store.refusing = [link.token ?? ""]
    store.phoneSends("b", "done", "{\"id\":3}")
    waited { await link.round() }
    check(friday.sent.map(\.once) == ["a", "b"] && link.report == .linked, "the next answered once: \(friday.sent.map(\.once))")
    check(!store.records.values.contains { $0.record.type == "Command" }, "both gone from the zone")
}

test("phone link: a question the phone asks is the server's to answer, its answer in the Result (17 Dec)") {
    // the user chose the Mac's Try elsewhere and Other ways for the phone: each a question (why_not, other_way) whose
    // answer the phone shows, not a change; anything else is a change, the server's to take or refuse
    let (link, store, friday) = linked()
    friday.replies["why_not"] = (200, ["to_start": "2026-12-09T16:00", "to_end": "2026-12-09T17:00", "total": 12])
    store.phoneSends("w", "why_not", "{\"key\":\"T7@2026-12-09T15:00\"}")
    waited { await link.round(); await link.answered() }  // beside the rounds since 23 Dec
    check(friday.asked.map(\.name) == ["why_not"] && friday.asked.first?.input["key"] as? String == "T7@2026-12-09T15:00",
          "asked as a question: \(friday.asked.map(\.name))")
    check(friday.sent.isEmpty, "never sent as a change")
    let fields = store.records["result/w"]?.record.fields ?? [:]
    // packed in the Result's message, a field iCloud's Production schema has (a new one it would refuse until deployed)
    let answer = fields["message"].flatMap(LinkZone.unpacked).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    check(fields["ok"] == "true" && answer?["to_start"] as? String == "2026-12-09T16:00" && answer?["total"] as? Int == 12,
          "its answer, packed in the Result: \(fields)")
    check(Set(fields.keys) == ["ok", "message", "command"], "only the fields a Result has: \(fields.keys.sorted())")
    friday.replies["other_way"] = (422, ["detail": [["msg": "seed: too big"]]])
    store.phoneSends("o", "other_way", "{\"seed\":99}")
    waited { await link.round(); await link.answered() }
    let refused = store.records["result/o"]?.record.fields ?? [:]
    check(refused["ok"] == "false" && refused["message"].flatMap(LinkZone.unpacked) == nil && !(refused["message"] ?? "").isEmpty,
          "refused, in words: \(refused)")
    store.phoneSends("p", "plan", "{}")  // not a question the phone may ask: a change, which the server refuses
    waited { await link.round() }
    check(friday.sent.map(\.command) == ["plan"] && friday.asked.count == 2, "a change, not a question")
}

/// What a page of the phone's was answered: the change's, and each question's in the order asked.
func pageSaid(_ store: MemoryStore, _ id: String) -> (did: [[String: Any]], answers: [[String: Any]]) {
    let said = store.records["result/\(id)"]?.record.fields["message"].flatMap(LinkZone.unpacked)
        .flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    let read = { (all: Any?) in
        (all as? [[String: Any]] ?? []).map { one in  // each body a text of JSON, as the server wrote it
            let body = (one["body"] as? String).flatMap { try? JSONSerialization.jsonObject(with: Data($0.utf8), options: .fragmentsAllowed) }
            return ["status": one["status"]!, "body": body ?? NSNull(), "text": one["body"] ?? ""] as [String: Any]
        }
    }
    return (read(said?["did"]), read(said?["answers"]))
}

test("phone link: a page behind the phone's eye asks all it shows at once (26 Dec)") {
    // Projects, Rules, Insights and Settings on the iPhone are the Mac's own pages: what each asks of Friday comes here,
    // all of it in one trip through iCloud
    let (link, store, friday) = linked()
    friday.pages["/api/q/exams"] = (200, [["title": "Prelim"]])
    friday.pages["/api/q/gone"] = (404, ["detail": "Not Found"])
    store.phoneSends("p", "page", #"{"ask": [{"path": "/api/q/exams"}, {"path": "/api/q/gone"}, {"path": "/api/q/fit", "body": {"minutes": 30}}, {"path": "/api/q/load?weeks=8"}]}"#)
    waited { await link.round(); await link.answered() }
    let (did, answers) = pageSaid(store, "p")
    check(did.isEmpty && answers.count == 4, "nothing changed, all four answered: \(answers.count)")
    check((answers.first?["body"] as? [[String: Any]])?.first?["title"] as? String == "Prelim" && answers.first?["status"] as? Int == 200,
          "a list, as the server says it: \(answers.first ?? [:])")
    check(answers[1]["status"] as? Int == 404, "one refused holds up no other")
    friday.pages["/api/q/paces"] = (200, #"{"Steady":{"x":1.0},"Push":{"x":2.50},"Easy":{}}"#)
    store.phoneSends("o", "page", #"{"ask": [{"path": "/api/q/paces"}]}"#)
    waited { await link.round(); await link.answered() }
    check(pageSaid(store, "o").answers.first?["text"] as? String == #"{"Steady":{"x":1.0},"Push":{"x":2.50},"Easy":{}}"#,
          "word for word, its order kept: \(pageSaid(store, "o").answers)")
    check((answers[3]["body"] as? [String: Any])?["path"] as? String == "/api/q/load?weeks=8", "in the order asked")
    check(friday.looked.first { $0.path == "/api/q/fit" }?.body?["minutes"] as? Int == 30, "one with a body, with its body")
    check(friday.sent.isEmpty && store.records["command/p"] == nil, "no change made; the question gone")
}

test("phone link: a page's change is made once, then what the page shows is read (26 Dec)") {
    let (link, store, friday) = linked()
    friday.answers["rule_set"] = (200, ["command_id": 12, "result": ["message": "Saved"]])
    let asked = #"{"do": [{"name": "rule_set", "input": {"id": "breaks", "on": false}}], "ask": [{"path": "/api/q/rules"}]}"#
    store.phoneSends("c@mac-1", "page", asked)
    waited { await link.round(); await link.answered() }
    let (did, answers) = pageSaid(store, "c@mac-1")
    check(friday.sent.map(\.command) == ["rule_set"] && friday.sent.first?.once == "c@mac-1" && friday.sent.first?.input["on"] as? Bool == false,
          "sent as the phone's, with its id: \(friday.sent)")
    check(did.count == 1 && did[0]["status"] as? Int == 200 && (did[0]["body"] as? [String: Any])?["command_id"] as? Int == 12,
          "all the server said: \(did)")
    check(answers.count == 1, "and what the page shows, after it")

    friday.answers["rule_set"] = (422, ["field": "id", "message": "id: no such rule"])
    store.phoneSends("r", "page", asked)
    waited { await link.round(); await link.answered() }
    let refused = pageSaid(store, "r")
    check(refused.did.first?["status"] as? Int == 422 && (refused.did.first?["body"] as? [String: Any])?["message"] as? String == "id: no such rule",
          "refused, in the server's words")
    check(refused.answers.count == 1, "and what it shows, as it still is")

    // iCloud took the change but not its answer: asked again, the same once, so the server makes it no second time
    store.failSaves = true
    store.phoneSends("again", "page", asked)  // (not saved by the phone either)
    store.failSaves = false
    store.phoneSends("again", "page", asked)
    store.failSaves = true
    waited { await link.round(); await link.answered() }
    check(store.records["command/again"] != nil && store.records["result/again"] == nil, "its answer not taken: it waits")
    store.failSaves = false
    waited { await link.round(); await link.answered() }
    check(friday.sent.suffix(2).map(\.once) == ["again", "again"] && store.records["result/again"] != nil, "asked again as the same one")

    // the server gone in between: nothing said, nothing lost
    friday.silent = true
    store.phoneSends("later", "page", asked)
    waited { await link.round(); await link.answered() }
    check(store.records["command/later"] != nil && store.records["result/later"] == nil, "it waits for the server")
    friday.silent = false
    waited { await link.round(); await link.answered() }
    check(pageSaid(store, "later").answers.count == 1, "then answered")
}

test("phone link: a page's changes in one trip are made in the order they were made there, each once (26 Dec)") {
    // two taps while the last trip is on its way go together in the next one
    let (link, store, friday) = linked()
    friday.answers["rule_set"] = (422, ["message": "no such rule"])
    let asked = #"{"do": [{"name": "area_add", "input": {"name": "CS"}}, {"name": "rule_set", "input": {}}, {"name": "area_edit", "input": {"name": "CS"}}], "ask": [{"path": "/api/q/areas"}]}"#
    store.phoneSends("t", "page", asked)
    waited { await link.round(); await link.answered() }
    check(friday.sent.map(\.command) == ["area_add", "rule_set", "area_edit"], "in order: \(friday.sent.map(\.command))")
    check(Set(friday.sent.map(\.once)).count == 3 && friday.sent.allSatisfy { $0.once.hasPrefix("t") }, "each an id of its own: \(friday.sent.map(\.once))")
    let (did, answers) = pageSaid(store, "t")
    check(did.map { $0["status"] as? Int } == [200, 422, 200] && answers.count == 1, "one refused holds up no other: \(did)")
}

test("phone link: a page asks questions of Friday's and nothing else (26 Dec)") {
    let (link, store, friday) = linked()
    let paths = ["/api/c/undo", "/events", "http://example.com/api/q/x", "//example.com/api/q/x", "/api/q/../c/undo", "/api/q/", "/api/q/a/b", ""]
    let asked = paths.map { #"{"path": "\#($0)"}"# }.joined(separator: ", ")
    store.phoneSends("p", "page", #"{"ask": [\#(asked), {"path": "/api/q/now"}]}"#)
    waited { await link.round(); await link.answered() }
    let (_, answers) = pageSaid(store, "p")
    check(friday.looked.map(\.path) == ["/api/q/now"], "only that: \(friday.looked.map(\.path))")
    check(answers.count == paths.count + 1 && answers.dropLast().allSatisfy { $0["status"] as? Int == 404 }, "the rest there's none of")
    store.phoneSends("c", "page", #"{"do": [{"name": "../q/x", "input": {}}], "ask": []}"#)
    waited { await link.round(); await link.answered() }
    check(friday.sent.isEmpty && pageSaid(store, "c").did.first?["status"] as? Int == 404, "nor a change by another name")
}

test("phone link: a page isn't held up by the planner thinking for minutes (26 Dec)") {
    let (link, store, friday) = linked()
    friday.thinking = true
    store.phoneSends("q", "other_way", #"{"seed": 1}"#)
    waited { await link.round() }
    store.phoneSends("p", "page", #"{"ask": [{"path": "/api/q/rules"}]}"#)
    waited { await link.round(); try? await Task.sleep(nanoseconds: 200_000_000) }
    check(store.records["result/p"] != nil && store.records["result/q"] == nil, "answered while the other's being found")
    friday.thinking = false
    waited { await link.answered() }
    check(store.records["result/q"] != nil, "which comes too")
}

test("phone link: a page's answers too big for iCloud are said so, not asked for good (26 Dec)") {
    let (link, store, friday) = linked()
    var random = SystemRandomNumberGenerator()
    friday.pages["/api/q/items"] = (200, ["all": Data((0..<1_000_000).map { _ in UInt8.random(in: 0...255, using: &random) }).base64EncodedString()])
    store.phoneSends("p", "page", #"{"ask": [{"path": "/api/q/items"}, {"path": "/api/q/now"}]}"#)
    waited { await link.round(); await link.answered() }
    let (_, answers) = pageSaid(store, "p")
    check(answers.first?["status"] as? Int == 413 && answers.last?["status"] as? Int == 200, "that one; the rest came: \(answers.map { $0["status"] ?? 0 })")
    // two that fit alone and not together: the second said so, and asked for alone it comes
    for name in ["items", "log"] {
        friday.pages["/api/q/\(name)"] = (200, ["all": Data((0..<300_000).map { _ in UInt8.random(in: 0...255, using: &random) }).base64EncodedString()])
    }
    store.phoneSends("two", "page", #"{"ask": [{"path": "/api/q/items"}, {"path": "/api/q/log"}]}"#)
    store.phoneSends("one", "page", #"{"ask": [{"path": "/api/q/log"}]}"#)
    waited { await link.round(); await link.answered() }
    check(pageSaid(store, "two").answers.map { $0["status"] as? Int } == [200, 413], "the first of two")
    check((store.records["result/two"]?.record.fields["message"]?.count ?? .max) < 900_000, "within what iCloud takes")
    check(pageSaid(store, "one").answers.map { $0["status"] as? Int } == [200], "alone it comes")
}

test("cloud store: what passes by itself is asked again; anything else from iCloud may be the token, refused") {
    for code in [CKError.Code.networkUnavailable, .networkFailure, .notAuthenticated, .quotaExceeded, .serviceUnavailable,
                 .requestRateLimited, .zoneBusy] {
        check(CloudStore.passing(CKError(code)), "\(code.rawValue) passes by itself")
    }
    for code in [CKError.Code.changeTokenExpired, .zoneNotFound, .userDeletedZone, .partialFailure, .internalError,
                 .badContainer] {
        check(!CloudStore.passing(CKError(code)), "\(code.rawValue): may be the token")
    }
    check(CloudStore.passing(URLError(.notConnectedToInternet)), "not iCloud's: asked again")
}

test("phone link store: saved whole, changes since a token oldest first, deletions marked (the stand-in's contract)") {
    let store = MemoryStore()
    _ = waited { try? await store.save(LinkRecord(type: "Snapshot", name: "s", fields: ["generation": "1", "made": "9am"])) }
    _ = waited { try? await store.save(LinkRecord(type: "Snapshot", name: "s", fields: ["generation": "2"])) }
    let all = waited { try? await store.changes(since: nil) }
    check(all?.records == [LinkRecord(type: "Snapshot", name: "s", fields: ["generation": "2"])], "once, as it is now: \(String(describing: all?.records))")
    check(all?.token == "2", "two changes: \(String(describing: all?.token))")
    store.phoneSends("c1", "add")
    _ = waited { try? await store.delete("s") }
    let later = waited { try? await store.changes(since: "2") }
    check(later?.records.map(\.name) == ["command/c1"] && later?.deleted == ["s"], "only after the token: \(String(describing: later))")
}

test("phone link: what the phone shows is saved once, then again only when it changes, its time aside") {
    let (link, store, friday) = linked()
    check(waited { await link.publish() }, "the first is saved")
    guard let record = store.saved.last else { return check(false, "nothing saved") }
    check(record.type == "Snapshot" && record.name == "snapshot/mac-1", "named by this Mac: \(record.name)")
    check(record.fields["version"] == "1" && record.fields["generation"] == "7" && record.fields["made"] == "2026-12-09T15:00"
          && record.fields["mac"] == "mac-1", "its fields: \(record.fields)")
    let body = record.fields["body"].flatMap(LinkZone.unpacked).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    check(body?["badge"] as? Int == 2 && body?["generation"] as? Int == 7, "the whole snapshot, packed: \(String(describing: body))")
    friday.snapshot?["made"] = "2026-12-09T15:01"
    check(!waited { await link.publish() } && store.saved.count == 1, "only its time changed: not saved")
    friday.snapshot?["badge"] = 3
    check(waited { await link.publish() } && store.saved.count == 2, "the badge changed: saved")
}

test("the Mac's widgets (21 Dec): each snapshot the link asks for, left for them; asked for when none is handed") {
    let (link, _, friday) = linked()
    var handed: [[String: Any]] = []
    link.made = { handed.append($0) }
    _ = waited { await link.publish() }
    friday.snapshot?["made"] = "2026-12-09T15:01"
    _ = waited { await link.publish() }
    check(handed.count == 2 && handed[1]["made"] as? String == "2026-12-09T15:01", "every one it asked for, handed over")

    let now = Date()
    check(GlanceWriter.due(handed: nil, now: now), "none handed yet: asked for")
    check(!GlanceWriter.due(handed: now.addingTimeInterval(-30), now: now), "the link's, a moment ago: not asked again")
    check(GlanceWriter.due(handed: now.addingTimeInterval(-120), now: now), "the link quiet (no iPhone): asked for")

    let snapshot: [String: Any] = ["version": 1, "made": "2026-12-09T15:00", "badge": 2]
    guard let first = GlanceWriter.packed(snapshot, after: nil) else { return check(false, "the first: left") }
    check(LinkZone.unpacked(first.body).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }?["badge"] as? Int == 2,
          "packed as the phone gets it")
    check(GlanceWriter.packed(snapshot.merging(["made": "2026-12-09T15:05"]) { $1 }, after: first.steady) == nil,
          "only its time changed: not left again (the widgets aren't redrawn)")
    check(GlanceWriter.packed(snapshot.merging(["badge": 3]) { $1 }, after: first.steady) != nil, "changed: left")
    check(GlanceGroup.name(Bundle(for: MemoryStore.self)) == nil && GlanceGroup.url(nil) == nil, "signed without a group: none")
}

test("phone link: unchanged, the snapshot is saved again every ten minutes, so the phone knows the Mac is there") {
    // 13 Dec, the review: a quiet hour's unchanged plan read "As your Mac planned it at 2pm" on the phone, Mac on
    let (link, store, friday) = linked()
    var now = Date(timeIntervalSince1970: 1_800_000_000)
    link.clock = { now }
    check(waited { await link.publish() } && store.saved.count == 1, "the first")
    now += PhoneLink.heartbeat - 1
    friday.snapshot?["made"] = "2026-12-09T15:09"
    check(!waited { await link.publish() } && store.saved.count == 1, "within ten minutes, unchanged: not again")
    now += 2
    friday.snapshot?["made"] = "2026-12-09T15:10"
    check(waited { await link.publish() } && store.saved.count == 2, "ten minutes on: again, with its new time")
    check(store.saved.last?.fields["made"] == "2026-12-09T15:10", "the time it was made")
}

test("phone link: a build with its iCloud profile links, each Friday in its own zone, under an id of its own") {
    check(PhoneLinkService.build(isTest: false, hasProfile: true) == .may, "yours as deploy.sh installs it: links")
    check(PhoneLinkService.build(isTest: false, hasProfile: false) == .silent, "a download, no profile: says nothing")
    check(PhoneLinkService.build(isTest: true, hasProfile: true) == .may, "Friday Test, profiled: links")
    check(PhoneLinkService.build(isTest: true, hasProfile: false) == .unlinked(PhoneLinkService.noProfile),
          "Friday Test without it: says why")
    check(PhoneLinkService.zone(isTest: false) == CloudStore.zoneName && CloudStore.zoneName == "FridayLink",
          "yours: the zone your iPhone reads")
    check(PhoneLinkService.zone(isTest: true) == "FridayTestLink" && PhoneLinkService.zone(isTest: true) != CloudStore.zoneName,
          "Friday Test's own: a change on your phone is never made by both")
    let defaults = UserDefaults(suiteName: "phone-link-test-\(UUID().uuidString)")!
    let id = PhoneLinkService.macID(defaults)
    check(id.hasPrefix("mac-") && id.count == 12 && id.allSatisfy(\.isASCII), "a plain id: \(id)")
    check(PhoneLinkService.macID(defaults) == id, "kept from one start to the next")
}

test("phone link: the app's profile is found where the build puts it, beside Info.plist") {
    let app = FileManager.default.temporaryDirectory.appendingPathComponent("profile-\(UUID().uuidString)/Friday.app")
    let contents = app.appendingPathComponent("Contents")
    try? FileManager.default.createDirectory(at: contents.appendingPathComponent("Resources"), withIntermediateDirectories: true)
    let info: [String: Any] = ["CFBundleIdentifier": "test.friday.profile", "CFBundleExecutable": "Friday",
                               "CFBundlePackageType": "APPL"]
    (info as NSDictionary).write(to: contents.appendingPathComponent("Info.plist"), atomically: true)
    let bundle = Bundle(url: app)!
    check(!PhoneLinkService.hasProfile(bundle), "none yet")
    FileManager.default.createFile(atPath: contents.appendingPathComponent("embedded.provisionprofile").path, contents: Data("p".utf8))
    check(PhoneLinkService.hasProfile(Bundle(url: app)!), "Contents/embedded.provisionprofile: found (build.sh puts it there)")
    let elsewhere = app.deletingLastPathComponent().appendingPathComponent("Other.app/Contents/Resources")
    try? FileManager.default.createDirectory(at: elsewhere, withIntermediateDirectories: true)
    (info as NSDictionary).write(to: elsewhere.deletingLastPathComponent().appendingPathComponent("Info.plist"), atomically: true)
    FileManager.default.createFile(atPath: elsewhere.appendingPathComponent("embedded.provisionprofile").path, contents: Data("p".utf8))
    check(!PhoneLinkService.hasProfile(Bundle(url: elsewhere.deletingLastPathComponent().deletingLastPathComponent())!),
          "a resource of that name isn't the app's profile")
    let built = (try? String(contentsOfFile: "build.sh", encoding: .utf8)) ?? ""
    check(built.contains("\"$APP/Contents/embedded.provisionprofile\""), "build.sh puts it in Contents/")
    try? FileManager.default.removeItem(at: app.deletingLastPathComponent())
}

test("phone link: iCloud's states and errors in words, on this Mac or on the iPhone") {
    check(CloudStore.words(for: .available, on: .mac) == nil, "signed in: nothing to say")
    check(CloudStore.words(for: .noAccount, on: .mac)
          == "Sign in to iCloud in System Settings on this Mac, with the Apple ID your iPhone uses.", "no account, Mac")
    check(CloudStore.words(for: .noAccount, on: .iPhone)
          == "Sign in to iCloud in Settings on this iPhone, with the Apple ID your Mac uses.", "no account, iPhone")
    check(CloudStore.words(for: .restricted, on: .mac) == "iCloud is restricted on this Mac (Screen Time or a profile).", "restricted")
    check(CloudStore.words(for: .temporarilyUnavailable, on: .iPhone)
          == "iCloud isn't ready on this iPhone yet: it may still be signing in.", "signing in")
    check(CloudStore.words(for: .couldNotDetermine, on: .mac) == "iCloud can't be reached right now.", "unknown")
    check(CloudStore.words(for: CKError(.networkUnavailable), on: .mac) == "This Mac isn't online.", "offline")
    check(CloudStore.words(for: CKError(.networkFailure), on: .iPhone) == "This iPhone isn't online.", "network failed")
    check(CloudStore.words(for: CKError(.notAuthenticated), on: .mac) == CloudStore.words(for: .noAccount, on: .mac),
          "signed out mid-round: sign in")
    check(CloudStore.words(for: CKError(.quotaExceeded), on: .mac) == "Your iCloud storage is full.", "full")
    for busy in [CKError.Code.serviceUnavailable, .requestRateLimited, .zoneBusy] {
        check(CloudStore.words(for: CKError(busy), on: .mac) == "iCloud is busy. Friday tries again by itself.", "busy \(busy)")
    }
    check(CloudStore.words(for: CKError(.internalError), on: .mac) == "iCloud can't be reached right now.", "anything else")
    check(CloudStore.words(for: URLError(.timedOut), on: .mac) == "iCloud can't be reached right now.", "not iCloud's own")
    check(CloudStore.Side.here == .mac, "on the Mac, the Mac's words")
    let standIn = StandInStore(base: URL(string: "http://127.0.0.1:9/")!)
    check(standIn.words(for: StandInStore.Refused(status: 503)) == "The stand-in for iCloud answered 503.", "stand-in refused")
    check(standIn.words(for: URLError(.cannotConnectToHost)) == "The stand-in for iCloud can't be reached.", "stand-in gone")
    check(MemoryStore().words(for: URLError(.timedOut)) == "The link's records can't be reached right now.", "any other zone")
}

test("phone link: a round that doesn't go through says why; the next that does says linked") {
    let (link, _, _) = linked()
    waited { await link.round() }
    check(link.report == .linked && link.failure == nil, "went through: \(link.report)")
    let (fresh, failing, _) = linked()
    failing.failSaves = true
    waited { await fresh.round() }
    check(fresh.report == .failed("The link's records can't be reached right now."), "saving failed: \(fresh.report)")
    failing.failSaves = false
    waited { await fresh.round() }
    check(fresh.report == .linked, "the next round went: linked again")
    failing.failChanges = true
    waited { await fresh.round() }
    check(fresh.report == .failed("The link's records can't be reached right now."), "reading failed: \(fresh.report)")
    check(LinkReport.failed("x").input as NSDictionary == ["state": "failed", "said": "x"] as NSDictionary, "as sent")
    check(LinkReport.unlinked("y").input as NSDictionary == ["state": "unlinked", "said": "y"] as NSDictionary, "as sent")
    check(LinkReport.linked.input as NSDictionary == ["state": "linked"] as NSDictionary, "as sent")
}

test("phone link: how it's going is said when it changes and every minute, again when not taken") {
    let start = Date(timeIntervalSince1970: 1_800_000_000)
    check(LinkReporter.due(.linked, after: nil, now: start), "never said: due")
    check(!LinkReporter.due(.linked, after: (.linked, start), now: start.addingTimeInterval(59)), "the same, within the minute")
    check(LinkReporter.due(.linked, after: (.linked, start), now: start.addingTimeInterval(60)), "the same, a minute on")
    check(LinkReporter.due(.failed("offline"), after: (.linked, start), now: start.addingTimeInterval(1)), "changed: at once")
    check(LinkReporter.due(.failed("full"), after: (.failed("offline"), start), now: start.addingTimeInterval(1)),
          "another reason: at once")
    let friday = FakeFriday()
    let reporter = LinkReporter(api: friday)
    check(waited { await reporter.say(.linked, now: start) }, "first: said")
    check(!waited { await reporter.say(.linked, now: start.addingTimeInterval(15)) }, "a round later: not again")
    friday.silent = true
    check(!waited { await reporter.say(.failed("offline"), now: start.addingTimeInterval(30)) }, "the server didn't take it")
    friday.silent = false
    check(waited { await reporter.say(.failed("offline"), now: start.addingTimeInterval(45)) }, "so said next round")
    check(friday.told.map(\.command) == ["phone_link_report", "phone_link_report"]
          && friday.told.last?.input["said"] as? String == "offline", "as the Mac's own: \(friday.told.map(\.input))")
}

test("phone link: a record kept in iCloud is the same record back; a change token survives as text") {
    let zone = CKRecordZone.ID(zoneName: "FridayLink", ownerName: CKCurrentUserDefaultName)
    let link = LinkRecord(type: "Command", name: "command/abc-1", fields: ["name": "add", "input": "{\"text\":\"Buy milk\"}"])
    let record = CloudStore.record(link, in: zone)
    check(record.recordType == "Command" && record.recordID.recordName == "command/abc-1", "its kind and name")
    check(record.recordID.zoneID == zone, "in the zone")
    check(CloudStore.link(record) == link, "and back, every field")
    let snapshot = LinkRecord(type: "Snapshot", name: "snapshot/mac-1", fields: ["body": String(repeating: "x", count: 20_000)])
    check(CloudStore.link(CloudStore.record(snapshot, in: zone)) == snapshot, "a week's snapshot, whole")
    check(CloudStore.unpack("not a token") == nil && CloudStore.unpack("") == nil, "not a token: none")
}

test("phone link: restarted, the link doesn't save the same snapshot again, but a changed one it does") {
    let (link, store, friday) = linked()
    check(waited { await link.publish() }, "saved before the restart")
    let restarted = PhoneLink(store: store, api: friday, mac: "mac-1")
    waited { await restarted.round() }
    check(store.saved.count == 1, "the same, not saved again: \(store.saved.count)")
    friday.snapshot?["badge"] = 5
    waited { await restarted.round() }
    check(store.saved.count == 2, "changed since: saved")
    let other = PhoneLink(store: store, api: friday, mac: "mac-2")
    waited { await other.round() }
    check(store.saved.count == 3 && store.saved.last?.name == "snapshot/mac-2", "another Mac's isn't this one's")
}

test("phone link: a snapshot not saved is tried again, and none when the server has none") {
    let (link, store, friday) = linked()
    store.failSaves = true
    check(!waited { await link.publish() }, "iCloud refused: not saved")
    store.failSaves = false
    check(waited { await link.publish() }, "the next round saves it: not taken as sent")
    let (other, otherStore, otherFriday) = linked()
    otherFriday.snapshot = nil
    check(!waited { await other.publish() } && otherStore.saved.isEmpty, "the server had nothing: nothing saved")
}

test("phone link: the phone's changes are run in the order made, once each, answered, and taken away") {
    let (link, store, friday) = linked()
    store.phoneSends("a", "add", #"{"text": "Call Sam ~15m"}"#)
    store.phoneSends("b", "start", #"{"id": 4}"#)
    check(waited { await link.apply() } == 2, "two answered")
    check(friday.sent.map(\.command) == ["add", "start"] && friday.sent.map(\.once) == ["a", "b"], "in order, each with its id: \(friday.sent.map(\.command))")
    check(friday.sent.first?.input["text"] as? String == "Call Sam ~15m", "its input as the phone sent it")
    let results = store.records.values.map(\.record).filter { $0.type == "Result" }.sorted { $0.name < $1.name }
    check(results.map(\.name) == ["result/a", "result/b"], "an answer each: \(results.map(\.name))")
    check(results.first?.fields == ["ok": "true", "message": "Done: add", "command": "add", "command_id": "1"], "what came of it: \(String(describing: results.first?.fields))")
    check(store.records["command/a"] == nil && store.records["command/b"] == nil, "and the changes are gone")
    check(waited { await link.apply() } == 0 && friday.sent.count == 2, "nothing run twice")
}

test("phone link: an answer says which of the plan's changes it was, so the phone waits for a plan that has it") {
    // 12 Dec: a block moved on the phone jumped back while the Mac planned again
    let (link, store, friday) = linked()
    friday.answers["pin"] = (200, ["command_id": 7, "generation": 42, "result": ["message": "Pinned"]])
    store.phoneSends("p", "pin", #"{"id": 4, "start": "2026-10-20T08:00"}"#)
    store.phoneSends("n", "add", #"{"text": "Milk"}"#)
    waited { await link.apply() }
    check(store.records["result/p"]?.record.fields["generation"] == "42", "the pin's: 42")
    check(store.records["result/n"]?.record.fields["generation"] == nil, "a change with none (it didn't touch the plan): none")
}

test("phone link: a change Friday won't make is answered with its words, as the Mac's pages say them") {
    let (link, store, friday) = linked()
    friday.answers["settings_set"] = (422, ["field": "command", "message": "command: That's done in Friday on your Mac, not on your phone"])
    store.phoneSends("s", "settings_set", #"{"key": "clock", "value": "24h"}"#)
    waited { await link.apply() }
    let result = store.records["result/s"]?.record.fields
    check(result?["ok"] == "false" && result?["message"] == "That's done in Friday on your Mac, not on your phone", "refused in words: \(String(describing: result))")
    check(store.records["command/s"] == nil, "answered, so gone")
}

test("phone link: with the server not answering nothing is lost; the next round makes each change once") {
    let (link, store, friday) = linked()
    store.phoneSends("a", "add")
    friday.silent = true
    check(waited { await link.apply() } == 0, "nothing answered")
    check(store.records["command/a"] != nil && store.records["result/a"] == nil, "the change waits")
    check(link.token == nil, "the token stays before it")
    friday.silent = false
    check(waited { await link.apply() } == 1 && friday.sent.count == 1, "the next round makes it, once")
}

test("phone link: a change the phone sends after a round is the next round's") {
    let (link, store, friday) = linked()
    store.phoneSends("a", "add")
    waited { await link.round() }
    store.phoneSends("b", "done", #"{"id": 1}"#)
    waited { await link.round() }
    check(friday.sent.map(\.once) == ["a", "b"], "each once: \(friday.sent.map(\.once))")
}

test("phone link: only the phone's changes are run, not answers or snapshots") {
    let (link, store, friday) = linked()
    _ = waited { try? await store.save(LinkRecord(type: "Result", name: "result/x", fields: ["ok": "true"])) }
    _ = waited { try? await store.save(LinkRecord(type: "Snapshot", name: "snapshot/other-mac", fields: [:])) }
    check(waited { await link.apply() } == 0 && friday.sent.isEmpty, "nothing sent")
}

test("phone link: the words of what happened") {
    check(PhoneLink.withoutKeys("end: that's later than now", field: "end") == "That's later than now", "the field's name goes")
    check(PhoneLink.withoutKeys("value: planner.debounce_s: Input should be a number", field: "value") == "Input should be a number", "a setting's path too")
    check(PhoneLink.withoutKeys("lab_report: too long", field: "title") == "Lab_report: too long", "another name stays, as the pages keep it")
    check(PhoneLink.withoutKeys("command: ", field: "command") == "command: ", "nothing left: as it came")
    check(PhoneLink.words(of: nil, ok: false) == "Friday on your Mac couldn't do that", "no answer to read")
    check(PhoneLink.words(of: ["result": [:]], ok: true) == "Done", "done, with no message")
    check(LinkZone.id(of: "command/abc-1") == "abc-1" && LinkZone.id(of: "plain") == "plain", "a record's id")
    check(PhoneLink.words(of: ["result": ["id": 3]], ok: true, command: "add") == "Added", "the pages' word for add")
    check(PhoneLink.words(of: ["result": [:]], ok: true, command: "done") == "Marked done", "for done")
    check(PhoneLink.words(of: ["result": [:]], ok: true, command: "late_accept") == "Late accept", "one with none")
    check(PhoneLink.words(of: nil, ok: true) == "Done", "no command named")
    check(PhoneLink.words(of: ["result": ["message": ""]], ok: true, command: "stop") == "Timer stopped", "empty")
}

test("phone link: a snapshot packed and unpacked is the same, and smaller") {
    let big = Data(String(repeating: #"{"title": "Essay", "due": "2026-12-10T23:00"}, "#, count: 500).utf8)
    let packed = LinkZone.packed(big)
    check(packed.flatMap(LinkZone.unpacked) == big, "the same back")
    check((packed?.count ?? .max) < big.count / 10, "and much smaller: \(packed?.count ?? 0) of \(big.count)")
    check(LinkZone.unpacked("not base64!") == nil, "not a packed one: nothing")
}

// MARK: - the audit of 23 Dec: the Mac's side of the link

test("phone link: a change made on another Mac's plan is left for that Mac (23 Dec, the audit)") {
    // whichever Mac read it first ran it, against its own numbers: Done on item 42 of one was done to 42 of the other
    let store = MemoryStore(), laptop = FakeFriday(), desktop = FakeFriday()
    let one = PhoneLink(store: store, api: laptop, mac: "mac-1"), two = PhoneLink(store: store, api: desktop, mac: "mac-2")
    store.phoneSends("a-1@mac-1", "done", #"{"id": 42}"#)
    store.phoneSends("a-2@mac-2", "drop", #"{"id": 7}"#)
    store.phoneSends("a-q3@mac-1", "why_not", #"{"key": "x"}"#)
    waited { await two.round(); await two.answered() }
    check(desktop.sent.map(\.once) == ["a-2@mac-2"] && desktop.asked.isEmpty, "the desktop's own alone: \(desktop.sent.map(\.once))")
    check(store.records["command/a-1@mac-1"] != nil && store.records["result/a-1@mac-1"] == nil, "the laptop's waits for it")
    check(two.token != nil && two.report == .linked, "and holds nothing up")
    waited { await one.round(); await one.answered() }
    check(laptop.sent.map(\.once) == ["a-1@mac-1"] && laptop.asked.count == 1, "made by the laptop: \(laptop.sent.map(\.once))")
    store.phoneSends("old-3", "add", #"{"text": "Milk"}"#)  // an older phone's names no Mac
    waited { await one.round() }
    check(laptop.sent.count == 2, "an older phone's: whichever reads it, as before")
    check(LinkZone.mac(of: "a-1@mac-1") == "mac-1" && LinkZone.mac(of: "old-3") == nil, "the Mac in an id")
}

test("phone link: a change's times go to the server with the zone they're in (23 Dec, the audit)") {
    // tapped at 8:10pm in New York, made in Vienna: read as 8:10pm there. The phone sends its zone in the input, where a
    // new field needs no new schema in iCloud; the server's commands don't know it, so it goes beside them
    let (link, store, friday) = linked()
    store.phoneSends("a", "start", #"{"id": 4, "at": "2026-10-20T20:10:00", "zone": "America/New_York"}"#)
    store.phoneSends("b", "done", #"{"id": 4}"#)
    waited { await link.apply() }
    check(friday.zones == ["America/New_York", nil], "the zone, and none from an older phone: \(friday.zones)")
    check(friday.sent[0].input["zone"] == nil && friday.sent[0].input["at"] as? String == "2026-10-20T20:10:00", "not in the command")
}

test("phone link: a question the planner takes minutes over holds up no change, and no plan (23 Dec, the audit)") {
    // Other ways asked on the phone, then Start: the Start waited behind it, up to three minutes, and past those the
    // question was asked again each round, for good, and no change was ever made
    let (link, store, friday) = linked()
    friday.thinking = true
    store.phoneSends("q1", "other_way", #"{"seed": 1}"#)
    store.phoneSends("q2", "other_way", #"{"seed": 2}"#)
    store.phoneSends("a", "start", #"{"id": 4}"#)
    waited { await link.round() }
    check(friday.sent.map(\.command) == ["start"] && store.records["snapshot/mac-1"] != nil, "the Start made, the plan saved")
    check(store.records["result/q1"] == nil && link.report == .linked, "the question still being answered")
    _ = waited { try? await store.delete("command/q2") }  // given up on the phone
    store.phoneSends("b", "stop")
    waited { await link.round() }
    check(friday.sent.map(\.command) == ["start", "stop"], "and the next change")
    friday.thinking = false
    waited { await link.answered() }
    check(store.records["result/q1"] != nil && store.records["command/q1"] == nil, "answered when it's found")
    check(friday.asked.count == 1, "one asked twice or withdrawn isn't asked: \(friday.asked.count)")
    // the server not answering: asked again next round
    friday.silent = true
    store.phoneSends("q3", "why_not", #"{"key": "x"}"#)
    waited { await link.round(); await link.answered() }
    check(store.records["command/q3"] != nil, "it waits")
    friday.silent = false
    waited { await link.round(); await link.answered() }
    check(store.records["result/q3"] != nil, "then answered")
}

test("phone link: a question asked long before the Mac woke is for nobody now: taken out, not answered (23 Dec, the audit)") {
    let (link, store, friday) = linked()
    let now = Date(timeIntervalSince1970: 1_800_000_000)
    link.clock = { now }
    store.phoneSends("old", "other_way", at: now - 3600)
    store.phoneSends("new", "why_not", at: now - 30)
    store.phoneSends("done", "done", #"{"id": 4}"#, at: now - 3600)
    waited { await link.round(); await link.answered() }
    check(friday.asked.map(\.name) == ["why_not"], "the one just asked: \(friday.asked.map(\.name))")
    check(store.records["command/old"] == nil && store.records["result/old"] == nil, "the old one gone")
    check(friday.sent.map(\.command) == ["done"], "a change is made however old")
}

test("phone link: the server slow to answer a question is said, once; one that isn't there is asked again (23 Dec, the audit)") {
    // a question past three minutes counted as the server gone: asked again every round, the zone never read past it
    let port = sparePort()
    let friday = LocalFriday(base: URL(string: "http://127.0.0.1:\(port)/")!)
    check(waited { await friday.ask("why_not", ["key": "x"]) } == nil, "nothing there: asked again next round")
    let slow = holding(port, as: "fridayd", script: listenForever)
    defer { slow.terminate(); slow.waitUntilExit() }
    let was = LocalFriday.thinks
    LocalFriday.thinks = 0.5
    defer { LocalFriday.thinks = was }
    let said = waited { await friday.ask("why_not", ["key": "x"]) }
    check(said != nil && said?.status != 200, "too slow: an answer, refused: \(String(describing: said))")
    check(PhoneLink.words(of: said?.answer, ok: false) == "Friday on your Mac took too long to work that out. Try again.",
          PhoneLink.words(of: said?.answer, ok: false))
}

test("phone link: a timer running changes nothing the phone must be told each minute (23 Dec, the audit)") {
    // the timer's minutes made every minute a new plan: 60 saves an hour in iCloud, each waking the phone
    let (link, store, friday) = linked()
    func timed(_ minute: Int) -> [String: Any] {
        let timer = { (id: Int) -> [String: Any] in ["item_id": id, "title": "Essay", "started": "2026-12-09T15:00",
                                                     "minutes": minute, "elapsed_s": minute * 60] }
        return ["version": 1, "generation": 7, "made": "2026-12-09T15:0\(minute)", "made_utc": "2026-12-09T20:0\(minute)Z",
                "badge": 2, "timer": timer(3), "alongside": [timer(4)],
                "now": ["now": "2026-12-09T15:0\(minute)", "current": ["title": "Essay"], "next": NSNull(), "timer": timer(3),
                        "free_min": 60 - minute] as [String: Any]]
    }
    friday.snapshot = timed(1)
    check(waited { await link.publish() }, "the first")
    friday.snapshot = timed(2)
    check(!waited { await link.publish() } && store.saved.count == 1, "a minute on: nothing new")
    for (what, change) in [("another current", { $0["now"] = ["current": ["title": "Lab"], "next": NSNull()] }),
                           ("another started", { $0["timer"] = ["item_id": 3, "started": "2026-12-09T14:50", "minutes": 12] }),
                           ("one timed no more", { $0["alongside"] = [[String: Any]]() }),
                           ("the timer stopped", { $0["timer"] = NSNull() })] as [(String, (inout [String: Any]) -> Void)] {
        change(&friday.snapshot!)
        check(waited { await link.publish() }, "\(what): saved")
    }
    friday.snapshot = timed(3)
    _ = waited { await link.publish() }
    let body = store.saved.last?.fields["body"].flatMap(LinkZone.unpacked).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    check((body?["timer"] as? [String: Any])?["minutes"] as? Int == 3 && body?["made_utc"] != nil, "the phone still gets all of it")
}

test("phone link: answers no phone took are cleared after three days (23 Dec, the audit)") {
    // a phone takes out only its own now, so a phone since gone would leave its own behind
    let (link, store, friday) = linked()
    var now = Date(timeIntervalSince1970: 1_800_000_000)
    link.clock = { now }
    store.phoneSends("a", "add")
    waited { await link.round(); await link.round() }
    check(store.records["result/a"] != nil, "answered, not yet heard")
    now += 2 * 86_400
    waited { await link.round() }
    check(store.records["result/a"] != nil, "a phone off for the weekend")
    now += 86_400 + 60
    store.phoneSends("b", "add")
    waited { await link.round() }
    check(store.records["result/a"] == nil && store.records["result/b"] != nil && friday.sent.count == 2, "three days on: cleared")
    let old = LinkRecord(type: "Result", name: "result/old", fields: ["ok": "true"], at: now - 4 * 86_400)
    _ = waited { try? await store.save(old) }
    let restarted = PhoneLink(store: store, api: friday, mac: "mac-1")
    restarted.clock = { now }
    waited { await restarted.round() }
    check(store.records["result/old"] == nil, "by when iCloud got it, after a restart too")
}

test("phone link: Friday's data deleted from iCloud: the Mac waits for the phone to make its zone again (23 Dec, the audit)") {
    // both said iCloud couldn't be reached until Friday was started again
    let (link, store, friday) = linked()
    waited { await link.round() }
    let saves = store.saved.count
    store.dropped = true
    store.zone = false
    waited { await link.round() }
    waited { await link.round() }
    check(store.saved.count == saves, "nothing saved, which would make it here: \(store.saved.count - saves)")
    check(!link.phoneHere && link.report == nil, "as before any phone")
    store.dropped = false
    store.zone = true
    store.records = [:]
    store.phoneSends("a", "add")
    waited { await link.round() }
    check(link.phoneHere && store.records["snapshot/mac-1"] != nil, "made again: the plan in it at once, though unchanged")
    check(friday.sent.map(\.once) == ["a"] && link.report == .linked, "and changes made")
    for code in [CKError.Code.zoneNotFound, .userDeletedZone] {
        check(CloudStore.gone(CKError(code)), "\(code.rawValue): the zone is gone")
    }
    for code in [CKError.Code.changeTokenExpired, .networkFailure, .unknownItem, .notAuthenticated] {
        check(!CloudStore.gone(CKError(code)), "\(code.rawValue): it isn't")
    }
    check(!CloudStore.gone(URLError(.timedOut)), "nor out of reach")
}

test("phone link: a new Mac set up from an old one has a name of its own in the zone (23 Dec, the audit)") {
    // Migration Assistant copies Friday's settings: both Macs answered to one name, and each saved its plan over the other's
    let defaults = UserDefaults(suiteName: "phone-link-test-\(UUID().uuidString)")!
    let id = PhoneLinkService.macID(defaults, hardware: "A")
    check(PhoneLinkService.macID(defaults, hardware: "A") == id, "this Mac's, kept")
    let moved = PhoneLinkService.macID(defaults, hardware: "B")
    check(moved != id && moved.hasPrefix("mac-") && moved.count == 12, "copied to another: its own")
    check(PhoneLinkService.macID(defaults, hardware: "B") == moved, "kept from then on")
    check(PhoneLinkService.macID(defaults, hardware: nil) == moved, "a Mac that doesn't say which it is: as it was")
    let before = UserDefaults(suiteName: "phone-link-test-\(UUID().uuidString)")!
    before.set("mac-0ld0ne00", forKey: "phoneLinkMac")  // from a Friday before this
    check(PhoneLinkService.macID(before, hardware: "A") == "mac-0ld0ne00", "an older Friday's name stays: the phone knows it")
    check(PhoneLinkService.macID(before, hardware: "B") != "mac-0ld0ne00", "and is this Mac's from then on")
    check(PhoneLinkService.hardware()?.isEmpty == false, "a Mac says which it is")
}

test("phone link: a change this Friday doesn't know yet says to update it (23 Dec, the audit)") {
    // a newer phone's Start with an older Mac: "Friday on your Mac couldn't do that", every time, with no way on
    let unknown = ["detail": [["type": "extra_forbidden", "loc": ["body", "at"], "msg": "Extra inputs are not permitted"]]]
    let (link, store, friday) = linked()
    friday.answers["start"] = (422, unknown)
    friday.answers["done"] = (409, nil)  // (a 500 until 24 Dec: that one is asked again now)
    store.phoneSends("a", "start", #"{"id": 4, "at": "2026-10-20T20:10:00"}"#)
    store.phoneSends("b", "done", #"{"id": 4}"#)
    waited { await link.apply() }
    check(store.records["result/a"]?.record.fields["message"] == "Update Friday on your Mac to do that from your iPhone",
          "\(String(describing: store.records["result/a"]?.record.fields))")
    check(store.records["result/b"]?.record.fields["message"] == "Friday on your Mac couldn't do that", "anything else: as before")
}

test("what's asked before the page has loaded waits for it, in order, once (23 Dec)") {
    var asked = EarlyActions()
    check(asked.now(.go("/inbox")).isEmpty && asked.now(.newEvent).isEmpty, "a friday:// link that started Friday: nothing there to hear it")
    check(asked.loaded() == [.go("/inbox"), .newEvent], "told once it's there")
    check(asked.loaded().isEmpty, "not again when the page is loaded again")
    check(asked.now(.today) == [.today], "from then on, at once")
}

// MARK: - the second audit, 24 Dec: the Mac's side of the link

test("phone link: a new Mac set up from an old one makes what waits for that one, till it's heard again (24 Dec, the audit)") {
    // moved to a new Mac: what was added on the phone meanwhile was named for the old one, and nothing ever made it
    let defaults = UserDefaults(suiteName: "phone-link-test-\(UUID().uuidString)")!
    let old = PhoneLinkService.macID(defaults, hardware: "A")
    check(PhoneLinkService.movedFrom(defaults) == nil, "never moved")
    let before = Date()
    let mine = PhoneLinkService.macID(defaults, hardware: "B")
    let from = PhoneLinkService.movedFrom(defaults)
    check(from?.mac == old && (from.map { $0.at >= before.addingTimeInterval(-1) && $0.at <= Date() } ?? false), "the old name, and when: \(String(describing: from))")
    _ = PhoneLinkService.macID(defaults, hardware: "B")
    check(PhoneLinkService.movedFrom(defaults)?.at == from?.at, "kept from then on")

    let moved = Date(timeIntervalSince1970: 1_797_000_000)
    let plan = { (mac: String, at: Date) in LinkRecord(type: "Snapshot", name: "snapshot/\(mac)", fields: ["mac": mac], at: at) }
    let (store, friday) = (MemoryStore(), FakeFriday())
    _ = waited { try? await store.save(plan("mac-old", moved - 3600)) }
    store.phoneSends("a-1@mac-old", "add", #"{"text": "Milk"}"#)
    store.phoneSends("a-2@mac-other", "done", #"{"id": 3}"#)
    let link = PhoneLink(store: store, api: friday, mac: "mac-new", was: (mac: "mac-old", at: moved))
    waited { await link.round() }
    check(friday.sent.map(\.once) == ["a-1@mac-old"], "the old one's made here, the same data and numbers; another's isn't: \(friday.sent.map(\.once))")
    check(store.records["result/a-1@mac-old"] != nil && store.records["command/a-1@mac-old"] == nil, "answered")
    store.phoneSends("a-3@mac-old", "add", #"{"text": "Bread"}"#)
    waited { await link.round() }
    check(friday.sent.count == 2, "until the phone has the new plan too")
    // the old one used again: its numbers are its own now
    _ = waited { try? await store.save(plan("mac-old", moved + 60)) }
    store.phoneSends("a-4@mac-old", "done", #"{"id": 3}"#)
    waited { await link.round() }
    store.phoneSends("a-5@mac-old", "done", #"{"id": 4}"#)
    waited { await link.round() }
    check(friday.sent.count == 2, "the old Mac is heard again: its changes are its own: \(friday.sent.map(\.once))")
    let again = PhoneLink(store: store, api: friday, mac: "mac-new", was: (mac: "mac-old", at: moved))
    waited { await again.round() }
    check(friday.sent.count == 2, "after a restart too")
    // a plan of the old one's that doesn't say when it was saved: left alone, as before
    let quiet = MemoryStore()
    _ = waited { try? await quiet.save(LinkRecord(type: "Snapshot", name: "snapshot/mac-old", fields: [:])) }
    quiet.phoneSends("a-1@mac-old", "add")
    let unsure = PhoneLink(store: quiet, api: friday, mac: "mac-new", was: (mac: "mac-old", at: moved))
    waited { await unsure.round() }
    check(friday.sent.count == 2 && quiet.records["command/a-1@mac-old"] != nil, "not known when: left for it")
}

test("phone link: a server that trips for a moment is asked again, in order, and not for ever (24 Dec, the audit)") {
    // another write held Friday's data for a few seconds: the phone's change was undone, with words about a Settings page
    // the phone doesn't have
    let (link, store, friday) = linked()
    let tripped = ["message": "Something went wrong inside Friday (OperationalError). Try again; if it keeps happening, the details are in Settings → Advanced → Diagnose."]
    friday.answers["done"] = (500, tripped)
    store.phoneSends("a", "done", #"{"id": 4}"#)
    store.phoneSends("b", "add", #"{"text": "Milk"}"#)
    waited { await link.round() }
    check(store.records["command/a"] != nil && store.records["result/a"] == nil && store.records["command/b"] != nil,
          "left in the zone, the later one behind it")
    friday.answers["done"] = nil
    waited { await link.round() }
    check(friday.sent.map(\.once) == ["a", "a", "b"], "asked again with the same key, then the next: \(friday.sent.map(\.once))")
    check(store.records["result/a"]?.record.fields["ok"] == "true", "made")
    // one that trips every time doesn't hold up the rest for good
    friday.answers["drop"] = (500, tripped)
    store.phoneSends("c", "drop", #"{"id": 5}"#)
    store.phoneSends("d", "add", #"{"text": "Bread"}"#)
    for _ in 1..<PhoneLink.tries { waited { await link.round() } }
    check(store.records["result/c"] == nil, "still asked")
    waited { await link.round() }
    let said = store.records["result/c"]?.record.fields ?? [:]
    check(said["ok"] == "false" && said["message"] == PhoneLink.tripped, "then refused: \(said)")
    check(!PhoneLink.tripped.contains("Settings"), "in words the phone can use: \(PhoneLink.tripped)")
    check(store.records["result/d"]?.record.fields["ok"] == "true", "and the next made")
    // a question's too: whoever asks is waiting, so it's answered at once, in the same words
    friday.replies["why_not"] = (500, tripped)
    store.phoneSends("q", "why_not", #"{"key": "x"}"#)
    waited { await link.round(); await link.answered() }
    check(store.records["result/q"]?.record.fields["message"] == PhoneLink.tripped, "\(store.records["result/q"]?.record.fields ?? [:])")
}

test("cloud store: which of iCloud's refusals are of the record itself (24 Dec, the audit)") {
    // anything but offline or busy was taken for one: a change lost on the way let the next go before it
    for code in [CKError.Code.invalidArguments, .limitExceeded, .serverRejectedRequest, .permissionFailure, .constraintViolation,
                 .incompatibleVersion] {
        check(CloudStore.refuses(CKError(code)), "\(code.rawValue): never taken")
    }
    for code in [CKError.Code.networkFailure, .quotaExceeded, .zoneNotFound, .userDeletedZone, .internalError, .serverResponseLost,
                 .accountTemporarilyUnavailable, .notAuthenticated, .zoneBusy, .partialFailure] {
        check(!CloudStore.refuses(CKError(code)), "\(code.rawValue): may go yet")
    }
    check(!CloudStore.refuses(URLError(.timedOut)), "nor out of reach")
}

calendarTests()
planCalendarTests()
reminderAndThingsTests()
tellingTests()
appTests()
MainActor.assumeIsolated { comebackTests() }

print(failures == 0 ? "All passed" : "\(failures) failed")
exit(failures == 0 ? 0 : 1)
