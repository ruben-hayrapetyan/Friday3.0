import Foundation

// The iPhone app's logic (iPhone/test.sh). Glass box: the words against the Mac's (web/src/lib/format.ts), the
// snapshot read from a real one, a day's blocks by your planning day. Black box: the phone driven as you'd drive it,
// over a zone kept in memory as iCloud keeps it, the Mac played by the test.

setvbuf(stdout, nil, _IOLBF, 0)  // each line as it goes, so a crash shows where
var failures = 0
var current = ""

func check(_ ok: Bool, _ what: String, line: Int = #line) {
    if !ok {
        failures += 1
        print("✘ \(current): \(what) (line \(line))")
    }
}

@MainActor
func test(_ name: String, _ body: () async throws -> Void) async {
    current = name
    do { try await body() } catch { check(false, "threw \(error)") }
    print("• \(name)")
}

/// The zone in memory, as iCloud keeps it: records replaced whole, changes after a token, oldest first.
final class MemoryZone: RecordStore {
    var records: [String: (record: LinkRecord, change: Int)] = [:]
    var change = 0
    var offline = false

    func save(_ record: LinkRecord) async throws {
        if offline { throw URLError(.notConnectedToInternet) }
        change += 1
        records[record.name] = (record, change)
    }

    func delete(_ name: String) async throws {
        if offline { throw URLError(.notConnectedToInternet) }
        records[name] = nil
    }

    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        if offline { throw URLError(.notConnectedToInternet) }
        let after = Int(token ?? "0") ?? 0
        let found = records.values.filter { $0.change > after }.sorted { $0.change < $1.change }.map(\.record)
        return (found, [], String(change))
    }

    var commands: [LinkRecord] { records.values.map(\.record).filter { $0.type == "Command" }.sorted { $0.name < $1.name } }

    /// The Mac saving what the phone shows.
    func macSaves(_ json: [String: Any], mac: String = "mac-1") {
        let data = try! JSONSerialization.data(withJSONObject: json)
        let fields = ["version": "\(json["version"] ?? 1)", "made": json["made"] as? String ?? "", "mac": mac,
                      "body": LinkZone.packed(data)!]
        change += 1
        records["snapshot/\(mac)"] = (LinkRecord(type: "Snapshot", name: "snapshot/\(mac)", fields: fields), change)
    }

    /// The Mac answering a command, as PhoneLink.run does: a Result, the command gone.
    func macAnswers(_ command: LinkRecord, ok: Bool, message: String, id: Int? = nil) {
        let key = LinkZone.id(of: command.name)
        var fields = ["ok": ok ? "true" : "false", "message": message, "command": command.fields["name"] ?? ""]
        if let id { fields["command_id"] = String(id) }
        change += 1
        records["result/\(key)"] = (LinkRecord(type: "Result", name: "result/\(key)", fields: fields), change)
        records[command.name] = nil
    }
}

let fixture: [String: Any] = {
    let path = ProcessInfo.processInfo.environment["FIXTURE"] ?? "Tests/snapshot.json"
    return try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: path))) as! [String: Any]
}()

func changed(_ edit: (inout [String: Any]) -> Void) -> [String: Any] {
    var copy = fixture
    edit(&copy)
    return copy
}

@MainActor
func linked() async -> (Phone, MemoryZone) {
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let phone = Phone(store: zone)
    await phone.refresh()
    return (phone, zone)
}

func input(_ record: LinkRecord) -> [String: Any] {
    (try? JSONSerialization.jsonObject(with: Data((record.fields["input"] ?? "{}").utf8))) as? [String: Any] ?? [:]
}

// MARK: - glass box: the Mac's words

await test("words: times on your clock, as the Mac writes them") {
    let twelve = Words(), day = Words(clock: "24h")
    check(twelve.clockTime("2026-10-19T14:30") == "2:30pm" && twelve.clockTime("2026-10-19T09:00") == "9am", "12-hour")
    check(twelve.clockTime("2026-10-19T00:05") == "12:05am" && twelve.clockTime("2026-10-19T12:00") == "12pm", "midnight, noon")
    check(day.clockTime("2026-10-19T09:05") == "09:05" && day.clockTime("2026-10-19T14:30") == "14:30", "24-hour")
    check(twelve.span("2026-10-19T14:00", "2026-10-19T15:30") == "2–3:30pm", "a span within the afternoon")
    check(twelve.span("2026-10-19T11:00", "2026-10-19T13:00") == "11am–1pm", "across noon")
    check(day.span("2026-10-19T11:00", "2026-10-19T13:00") == "11:00–13:00", "24-hour span")
}

await test("words: when, near and far, and the end of a day at your day start") {
    let w = Words()
    check(w.when("2026-10-19T14:00", today: "2026-10-19") == "2pm", "today: the time")
    check(w.when("2026-10-21T17:00", today: "2026-10-19") == "Wed 5pm", "this week: the weekday")
    check(w.when("2026-11-06T17:00", today: "2026-10-19") == "Fri 6 Nov 5pm", "further: the date")
    check(w.when("2026-10-12T17:00", today: "2026-10-19") == "Mon 12 Oct 5pm", "a day gone: the date, not 'Mon'")
    check(w.when("2026-10-22", today: "2026-10-19") == "Thu", "a bare date")
    check(w.when("2026-10-22T04:00", today: "2026-10-19") == "Wed, end of day", "your day start: the day before's end")
}

await test("words: lengths and lateness, as the Mac rounds them") {
    check(Words.dur(150) == "2h 30m" && Words.dur(45) == "45m" && Words.dur(120) == "2h" && Words.dur(0) == "0m", "lengths")
    check(Words.lateBy(0.1) == "15m" && Words.lateBy(2.6) == "2h 30m" && Words.lateBy(30) == "1 day", "lateness")
    check(Words.lateBy(60) == "3 days" && Words.lateBy(23.9) == "24h", "days from a day on")
}

await test("words: your planning day turns at your day start, and dates add across months") {
    let w = Words()
    check(w.planningDay("2026-10-20T01:30") == "2026-10-19", "1:30am is still the day before")
    check(w.planningDay("2026-10-20T04:00") == "2026-10-20", "4am starts the day")
    check(Words(dayStart: "00:00").planningDay("2026-10-20T01:30") == "2026-10-20", "a day turning at midnight")
    check(Words.adding(1, to: "2026-10-31") == "2026-11-01" && Words.adding(-1, to: "2027-01-01") == "2026-12-31", "across")
    check(Words.adding(1, to: "2026-11-01") == "2026-11-02", "the night the clocks go back is still one day")
    check(Words.dayLabel("2026-10-19") == "Mon 19 Oct" && Words.weekday("2026-10-25") == "Sun", "day names")
    check(Words.minutes(from: "2026-10-19T23:30", to: "2026-10-20T01:00") == 90, "minutes across midnight")
    let ny = Words.localNow("America/New_York", at: Date(timeIntervalSince1970: 1_792_418_400))  // 2026-10-19 14:00Z
    check(ny == "2026-10-19T10:00", "now in the Mac's zone: \(ny)")
}

// MARK: - glass box: the snapshot

await test("snapshot: a real one reads, with what each screen needs") {
    let packed = LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!
    guard let s = Snapshot.read(packed) else { return check(false, "didn't read") }
    check(s.version == 1 && s.today == "2026-10-19" && s.clock == "12h" && s.dayStart == "04:00", "its settings")
    check(s.timer?.title == "History essay" && s.timer?.started == "2026-10-19T09:00", "the timer")
    check(s.badge == s.decisions.count && s.decisions.first?.kind == "late", "the Inbox and its count")
    check(s.decisions.first?.late.contains { $0.title == "Huge report" } == true, "what will be late")
    check(s.now.current?.title == "History essay", "now")
    check(s.openTodos.map(\.title).sorted() == ["Call the bank", "History essay", "Huge report"], "open to-dos")
}

await test("snapshot: what isn't a snapshot this phone reads is none") {
    check(Snapshot.read("not base64!") == nil, "not packed")
    check(Snapshot.read(LinkZone.packed(Data("{\"version\": 1}".utf8))!) == nil, "missing what it needs")
    let more = changed { $0["something_new"] = ["the Mac", "added"] }
    check(Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: more))!) != nil, "more is fine")
}

await test("snapshot: a day is your planning day's work and events, in order; the week is seven days") {
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let monday = s.day("2026-10-19")
    check(monday.map(\.title) == ["History essay", "Call the bank", "Chem lab", "Late show"], "\(monday.map(\.title))")
    check(monday.last?.isFixed == true, "the 12:30am show is Monday's night, an event")
    check(s.day("2026-10-20").allSatisfy { $0.title != "Late show" }, "not Tuesday's")
    check(s.week.count == 7 && s.week.first == "2026-10-19" && s.week.last == "2026-10-25", "the week")
}

await test("snapshot: each block wears the Mac's paint: work its kind's, an event its own") {
    let work = { (preset: String?) in Snapshot.Block(key: "T1@x", itemId: 1, title: "", preset: preset, start: "", end: "") }
    check(Snapshot.paint(of: work("Assignment")) == "green" && Snapshot.paint(of: work("Exam prep")) == "green", "schoolwork")
    check(Snapshot.paint(of: work("Routine")) == "yellow", "meals yellow")
    check(Snapshot.paint(of: work("Task")) == "manganese" && Snapshot.paint(of: work("Errand")) == "manganese", "errands")
    check(Snapshot.paint(of: work(nil)) == "graphite" && Snapshot.paint(of: work("Something new")) == "graphite", "else")
    check(work("Assignment").isWork && work("Habit").isWork && !work("Routine").isWork, "meals aren't ticked")
    var event = work("Class")
    event.fixed = true
    check(!event.isWork, "nor events")
    check(Snapshot.paint(of: event) == "graphite", "an event with no paint of its own")
    event.paint = "sapgreen"
    check(Snapshot.paint(of: event) == "sapgreen", "an event's own")
    let e = Snapshot.Event(id: 1, title: "", start: nil, end: nil, preset: nil, color: nil, chromaColor: "pink",
                           categoryColor: "blue", calendarColor: "orange")
    check(e.paint == "pink", "Chroma's before its category's and calendar's")
    check(Snapshot.Event(id: 1, title: "", categoryColor: "blue", calendarColor: "orange").paint == "blue", "category")
}

await test("snapshot: To-do lists a repeat once, at its next, in the order work happens; just added first") {
    let todo = { (id: Int, series: Int?, due: String?) in
        Snapshot.Todo(id: id, title: "T\(id)", when: "window", due: due, seriesId: series)
    }
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.plan.blocks = [Snapshot.Block(key: "T5@a", itemId: 5, title: "", start: "2026-10-19T10:00", end: "2026-10-19T11:00"),
                     Snapshot.Block(key: "T5@b", itemId: 5, title: "", start: "2026-10-19T09:00", end: "2026-10-19T09:30")]
    s.todos = [todo(1, nil, "2026-10-22T17:00"), todo(2, 7, "2026-10-27T09:00"), todo(3, 7, "2026-10-20T09:00"),
               todo(4, nil, nil), todo(5, nil, "2026-10-30T17:00"), todo(-1, nil, nil),
               Snapshot.Todo(id: 6, title: "Done one", due: "2026-10-19T12:00", status: "done"),
               Snapshot.Todo(id: 7, title: "Lunch", preset: "Routine", due: "2026-10-19T13:30"),
               Snapshot.Todo(id: 8, title: "Gym", preset: "Habit", due: "2026-10-19T20:00"),
               Snapshot.Todo(id: 9, title: "Learn Italian", due: nil, longTerm: true)]
    check(s.todoList.map(\.id) == [-1, 5, 3, 1, 4], "\(s.todoList.map(\.id)): meals, habits, long term aside")
}

await test("day: blocks on the timeline from your day start, side by side where they overlap") {
    let b = { (key: String, start: String, end: String) in
        Snapshot.Block(key: key, itemId: 1, title: key, start: "2026-10-19T\(start)", end: "2026-10-19T\(end)")
    }
    let placed = Day.layout([b("lab", "13:00", "15:00"), b("meeting", "14:00", "14:30"), b("call", "14:15", "14:45"),
                             b("dinner", "18:00", "19:00"), b("early", "02:00", "03:00")], on: "2026-10-19",
                            dayStart: "04:00")
    let by = Dictionary(uniqueKeysWithValues: placed.map { ($0.block.key, $0) })
    check(by["lab"]?.top == 540 && by["lab"]?.length == 120, "1pm is 9 hours after 4am")
    check(by["lab"]?.column == 0 && by["meeting"]?.column == 1 && by["call"]?.column == 2, "three across")
    check([by["lab"], by["meeting"], by["call"]].allSatisfy { $0?.columns == 3 }, "the cluster shares the width")
    check(by["dinner"]?.columns == 1 && by["dinner"]?.column == 0, "alone again after")
    check(by["early"] == nil, "2am that morning was the day before's")
    let night = Day.layout([Snapshot.Block(key: "show", itemId: 2, title: "", start: "2026-10-20T00:30",
                                           end: "2026-10-20T02:00")], on: "2026-10-19", dayStart: "04:00")
    check(night.first?.top == 1230 && night.first?.length == 90, "12:30am is still Monday's, near its end")
    let late = Day.layout([Snapshot.Block(key: "late", itemId: 3, title: "", start: "2026-10-20T03:30",
                                          end: "2026-10-20T05:00")], on: "2026-10-19", dayStart: "04:00")
    check(late.first?.length == 30, "clipped at the day's end: \(late.first?.length ?? -1)")
    let lone = Day.layout([b("a", "09:00", "10:00"), b("b", "10:00", "11:00")], on: "2026-10-19", dayStart: "04:00")
    check(lone.allSatisfy { $0.columns == 1 }, "one after another isn't overlapping")
}

await test("day: what's on now: the timer, else work at this time, else an event, else free until the next") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    guard case .timing(_, "History essay", "2026-10-19T09:00", let block) = Day.now(s, at: "2026-10-19T09:30")
    else { return check(false, "timing: \(Day.now(s, at: "2026-10-19T09:30"))") }
    check(block?.title == "History essay", "its block now")
    s.timer = nil
    check(Day.now(s, at: "2026-10-19T09:30") == .on(s.plan.blocks.first { $0.title == "History essay" }!), "work")
    if case .on(let b) = Day.now(s, at: "2026-10-19T13:30") { check(b.title == "Chem lab", "the event") }
    else { check(false, "an event on now") }
    if case .free(let next) = Day.now(s, at: "2026-10-19T12:00") { check(next?.title == "Chem lab", "free until") }
    else { check(false, "free") }
    check(Day.now(s, at: "2026-10-20T03:00") == .free(next: nil), "nothing more today")
    let lab = s.day("2026-10-19").first { $0.title == "Chem lab" }!
    check(Day.progress(lab, at: "2026-10-19T14:00") == 0.5 && Day.progress(lab, at: "2026-10-19T12:00") == 0
          && Day.progress(lab, at: "2026-10-19T16:00") == 1, "how far through it")
}

await test("to-do: the Mac's sections by when, and a search by words in the title or kind") {
    let t = { (id: Int, due: String?) in Snapshot.Todo(id: id, title: "T\(id)", when: "window", due: due) }
    let today = "2026-10-19"
    check(Day.section(of: t(1, "2026-10-19T23:00"), next: nil, today: today) == "Today", "due today")
    check(Day.section(of: t(1, "2026-10-17T23:00"), next: nil, today: today) == "Today", "overdue")
    check(Day.section(of: t(1, "2026-10-30T23:00"), next: "2026-10-21T09:00", today: today) == "This week", "next")
    check(Day.section(of: t(1, "2026-10-26T09:00"), next: nil, today: today) == "Later", "a week on")
    check(Day.section(of: t(1, "2026-10-25T09:00"), next: nil, today: today) == "This week", "six days on")
    check(Day.section(of: t(1, nil), next: nil, today: today) == "Someday", "no due, no block")
    var open = t(1, nil)
    open.amount = "open"
    check(Day.section(of: open, next: nil, today: today) == "Ongoing", "ongoing")
    var waits = t(1, "2026-10-19T23:00")
    waits.waitingOn = [7]
    check(Day.section(of: waits, next: nil, today: today) == "Waiting on", "waiting first")
    let essay = Snapshot.Todo(id: 1, title: "History essay draft", preset: "Assignment")
    check(Day.matches(essay, "") && Day.matches(essay, "ESSAY") && Day.matches(essay, "draft hist"), "words, any case")
    check(Day.matches(essay, "assignment") && !Day.matches(essay, "essay lab"), "its kind; every word")
    check(Day.matches(Snapshot.Todo(id: 2, title: "Café notes"), "cafe"), "accents aside")
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.todos.append(Snapshot.Todo(id: -1, title: "Buy milk", when: nil))
    let sections = s.todoSections(today: today)
    check(sections.first?.name == "" && sections.first?.todos.map(\.title) == ["Buy milk"], "just added, first")
    check(sections.dropFirst().map(\.name) == ["Today", "This week"], "\(sections.map(\.name))")
    check(s.todoSections(today: today, query: "bank").flatMap(\.todos).map(\.title) == ["Call the bank"], "found")
    check(s.todoSections(today: today, query: "zzz").isEmpty, "nothing found: no sections")
}

await test("words: the month over the calendar, and a day named in full") {
    check(Words.monthTitle("2026-11-12", today: "2026-11-12") == "November", "this year: the month")
    check(Words.monthTitle("2027-01-02", today: "2026-12-30") == "January 2027", "another year: with it")
    check(Words.longDay("2026-11-12") == "Thursday 12 Nov", Words.longDay("2026-11-12"))
}

await test("showing: each calendar as the Mac shows it until switched here; Friday's plan, its past, the filter") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let event = { (id: Int, title: String, calendar: String?, hidden: String?, filtered: Bool?) in
        Snapshot.Event(id: id, title: title, start: "2026-10-19T17:00", end: "2026-10-19T18:00", preset: "Event",
                       calendar: calendar, hiddenCalendar: hidden, filtered: filtered)
    }
    s.plan.fixed += [event(90, "Rocketry meeting", "Clubs", "Clubs", nil), event(91, "Dentist", "Home", nil, nil),
                     event(92, "Office hours", "Home", nil, true), event(93, "Dentist", "Work", nil, nil)]
    s.plan.blocks[0].state = "done"  // the essay's 9am block, gone by
    let titles = { (showing: Showing) in Set(s.day("2026-10-19", showing: showing).map(\.title)) }
    var showing = Showing()
    check(!titles(showing).contains("Rocketry meeting"), "hidden on the Mac: off at first")
    check(titles(showing).contains("Dentist") && titles(showing).contains("Chem lab"), "the rest on")
    check(s.day("2026-10-19", showing: showing).filter { $0.title == "Dentist" }.count == 1, "on two calendars: once")
    check(!titles(showing).contains("Office hours"), "what the filter hides: off")
    showing.calendars["Clubs"] = true
    showing.filtered = true
    check(titles(showing).isSuperset(of: ["Rocketry meeting", "Office hours"]), "switched on")
    showing.calendars["Home"] = false
    check(!titles(showing).contains("Office hours") && titles(showing).contains("Dentist"), "Home off; Work's still")
    showing.calendars[""] = false
    check(!titles(showing).contains("Chem lab"), "Only Friday off: events made in Friday")
    check(titles(showing).contains("History essay"), "Friday's plan on")
    showing.plan = false
    check(!titles(showing).contains("History essay") && !titles(showing).contains("Call the bank"), "plan off")
    showing.plan = true
    check(s.day("2026-10-19", showing: showing).filter { $0.title == "History essay" }.count == 1, "past plan on")
    s.showPastPlan = false
    check(!s.day("2026-10-19", showing: Showing()).contains { $0.state != nil }, "the Mac's: off")
    showing.pastPlan = true
    check(s.day("2026-10-19", showing: showing).contains { $0.state != nil }, "switched on here")
    check(!Set(s.day("2026-10-19").map(\.title)).contains("Rocketry meeting"), "now never reads a hidden calendar")
    let clubs = Snapshot.Calendar(name: "Clubs", color: "pink", hidden: true)
    check(!Showing().isOn(clubs) && Showing(calendars: ["Clubs": true]).isOn(clubs) && Showing().onlyFriday, "isOn")
}

await test("events: a new one at the next hour, an hour long; all day midnight to midnight; moved, its length kept") {
    var draft = EventDraft.on("2026-11-12", now: "2026-11-12T14:20")
    check(draft.start == "2026-11-12T15:00" && draft.end == "2026-11-12T16:00", "the next hour: \(draft.start)")
    check(EventDraft.on("2026-11-13", now: "2026-11-12T14:20").start == "2026-11-13T09:00", "another day: 9am")
    check(EventDraft.on("2026-11-12", now: "2026-11-12T23:40").end == "2026-11-13T00:00", "11pm runs to midnight")
    draft.move(to: "2026-11-12T23:30")
    check(draft.end == "2026-11-13T00:30", "moved past midnight, an hour still")
    draft.setAllDay(true)
    check(draft.start == "2026-11-12T00:00" && draft.end == "2026-11-13T00:00", "all day")
    check(Words.shifted("2026-10-31T23:30", by: 60) == "2026-11-01T00:30", "across a month")
    check(draft.input == nil, "no title: nothing to send")
    draft.title = "  Hackathon "
    draft.location = " Duffield "
    let sent = draft.input!
    check(sent["title"] as? String == "Hackathon" && sent["when"] as? String == "fixed", "an event, its title trimmed")
    check(sent["blocks_time"] as? Bool == false && sent["location"] as? String == "Duffield", "all day: no time held")
    check(sent["every"] == nil && sent["notes"] == nil, "nothing not given")
    draft.setAllDay(false)
    draft.every = "rrule:FREQ=DAILY"
    check(draft.input?["blocks_time"] as? Bool == true && draft.input?["every"] as? String == "rrule:FREQ=DAILY", "timed")
    draft.end = draft.start
    check(!draft.valid, "ends before it starts: not yet")
}

await test("events: the Mac's repeat choices, in its words, for the event's day") {
    let thursday = EventDraft(start: "2026-11-12T15:00", end: "2026-11-12T16:00")
    check(thursday.repeatChoices.map(\.label) == ["Doesn't repeat", "Every day", "Every week on Thursday",
                                                   "Every other Thursday", "Every weekday (Mon–Fri)",
                                                   "Every month on the 12th"], "\(thursday.repeatChoices.map(\.label))")
    check(thursday.repeatChoices[2].value == "rrule:FREQ=WEEKLY;BYDAY=TH", "the rule")
    let ends = { (d: String) in EventDraft(start: "\(d)T09:00", end: "\(d)T10:00").repeatChoices.last!.label }
    check(ends("2026-11-01") == "Every month on the 1st" && ends("2026-11-02") == "Every month on the 2nd"
          && ends("2026-11-03") == "Every month on the 3rd" && ends("2026-11-11") == "Every month on the 11th"
          && ends("2026-11-22") == "Every month on the 22nd" && ends("2026-11-15").hasPrefix("Every month on the 15th"),
          "ordinals")
    check(EventDraft(start: "2026-11-15T09:00", end: "2026-11-15T10:00").repeatChoices[3].label == "Every other Sunday",
          "Sunday")
}

await test("events: all day shows in the day's all-day row, not on its hours, each day it covers") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.plan.fixed.append(Snapshot.Event(id: 70, title: "Fall break", start: "2026-10-19T00:00", end: "2026-10-21T00:00"))
    check(s.plan.fixed.last!.isAllDay && !s.plan.fixed.first!.isAllDay, "midnight to midnight")
    check(s.allDay("2026-10-19").map(\.title) == ["Fall break"] && s.allDay("2026-10-20").count == 1, "both days")
    check(s.allDay("2026-10-21").isEmpty, "not the day it ends")
    check(!s.day("2026-10-18").contains { $0.title == "Fall break" }, "never on the night before's hours")
    check(!s.day("2026-10-19").contains { $0.title == "Fall break" }, "nor on its own day's")
}

await test("phone: an event added shows on the calendar at once, and is sent as the Mac's pane sends it") {
    let (phone, zone) = await linked()
    var draft = EventDraft(start: "2026-10-19T17:00", end: "2026-10-19T18:00")
    draft.title = "Study group"
    await phone.addEvent(draft)
    let shown = phone.shown!.day("2026-10-19").first { $0.title == "Study group" }
    check(shown != nil && shown!.isFixed && shown!.itemId < 0, "on the calendar, as sending")
    check(zone.commands.count == 1 && input(zone.commands[0])["when"] as? String == "fixed", "one add, an event")
    await phone.addEvent(EventDraft(start: "2026-10-19T17:00", end: "2026-10-19T18:00"))
    check(zone.commands.count == 1, "no title: nothing sent")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added", id: 51)
    await phone.refresh()
    check(phone.said == Said(message: "Added Study group", ok: true, undo: 51), "as the Mac's pane says it")
}

await test("Friday's ring: as far round the week as the Mac's icon, closed on Friday") {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "America/New_York")!
    let at = { (y: Int, m: Int, d: Int, h: Int) in
        FridayCountdown(at: calendar.date(from: DateComponents(year: y, month: m, day: d, hour: h))!, calendar: calendar)
    }
    check(at(2026, 11, 14, 0).ringLevel == 0.02, "Saturday's start: where the ring begins")
    let thursday = at(2026, 11, 19, 12).ringLevel
    check(abs(thursday - 5.5 / 6) < 0.001, "Thursday noon: five and a half of the week's six days: \(thursday)")
    check(abs(at(2026, 11, 17, 0).ringLevel - 0.5) < 0.001, "Tuesday's start: half way")
    check(at(2026, 11, 20, 9).ringLevel == 1 && at(2026, 11, 20, 9).isFriday, "Friday: closed")
    check(at(2026, 11, 19, 23).ringLevel <= 0.995, "never closed before Friday")
}

// MARK: - black box: the phone, driven

await test("phone: no Mac yet says so once the zone's been read; a Mac's snapshot shows") {
    let zone = MemoryZone()
    let phone = Phone(store: zone)
    check(!phone.looked, "not read yet: not 'no Mac'")
    await phone.refresh()
    check(phone.looked && phone.snapshot == nil, "read, nothing there: no Mac yet")
    zone.macSaves(fixture)
    await phone.refresh()
    check(phone.shown?.timer?.title == "History essay", "the Mac's snapshot")
}

await test("phone: the newest snapshot of your Macs shows; a newer Friday's is noticed, not misread") {
    let (phone, zone) = await linked()
    zone.macSaves(changed { $0["made"] = "2026-10-19T08:00"; $0["badge"] = 9 }, mac: "old-mac")
    await phone.refresh()
    check(phone.snapshot?.made == "2026-10-19T09:00", "an older snapshot from another Mac doesn't replace it")
    zone.macSaves(changed { $0["version"] = 2; $0["made"] = "2026-10-19T10:00" })
    await phone.refresh()
    check(phone.newerMac && phone.snapshot?.made == "2026-10-19T09:00", "version 2: update the phone")
}

await test("phone: added shows at once, is sent once, and goes when the Mac's snapshot has it") {
    let (phone, zone) = await linked()
    await phone.add("  Buy milk ~20m due tue  ")
    let added = phone.shown!.openTodos.last!
    check(added.title == "Buy milk ~20m due tue" && Phone.isSending(added), "shown at once, as sending")
    check(zone.commands.count == 1 && zone.commands[0].fields["name"] == "add", "one command")
    check(input(zone.commands[0])["text"] as? String == "Buy milk ~20m due tue", "the words as typed")
    await phone.add("   ")
    check(zone.commands.count == 1, "nothing typed: nothing sent")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added Buy milk", id: 41)
    await phone.refresh()
    check(phone.said == Said(message: "Added Buy milk", ok: true, undo: 41), "the Mac's words, with Undo")
    check(phone.shown!.openTodos.contains { Phone.isSending($0) }, "still shown until the snapshot has it")
    zone.macSaves(changed {
        var todos = $0["todos"] as! [[String: Any]]
        todos.append(["id": 99, "title": "Buy milk", "when": "window", "status": "todo"])
        $0["todos"] = todos
        $0["made"] = "2026-10-19T09:01"
    })
    await phone.refresh()
    let titles = phone.shown!.openTodos.map(\.title)
    check(titles.filter { $0.hasPrefix("Buy milk") } == ["Buy milk"] && phone.sent.isEmpty, "once, the Mac's: \(titles)")
}

await test("phone: what the Mac refuses goes back as it was, in the Mac's words, without Undo") {
    let (phone, zone) = await linked()
    let essay = phone.shown!.timer!.itemId!
    await phone.done(essay)
    check(!phone.shown!.openTodos.contains { $0.id == essay } && phone.shown!.timer == nil, "done at once")
    zone.macAnswers(zone.commands[0], ok: false, message: "That's done in Friday on your Mac, not on your phone")
    await phone.refresh()
    check(phone.shown!.openTodos.contains { $0.id == essay }, "back as it was")
    check(phone.said == Said(message: "That's done in Friday on your Mac, not on your phone", ok: false, undo: nil),
          "the words")
}

await test("phone: offline, a change still shows and is sent when the zone answers again") {
    let (phone, zone) = await linked()
    zone.offline = true
    await phone.add("Water plants")
    check(phone.shown!.openTodos.contains { $0.title == "Water plants" }, "shown offline")
    check(zone.commands.isEmpty && !(phone.sent[0].saved), "not sent yet")
    await phone.refresh()
    check(!phone.reachable, "says it can't reach iCloud")
    zone.offline = false
    await phone.refresh()
    check(zone.commands.count == 1 && (phone.sent[0].saved) && (phone.reachable), "sent once back")
    await phone.refresh()
    check(zone.commands.count == 1, "not again")
}

await test("phone: the timer, done, skipping a block and the Inbox each show at once with the Mac's commands") {
    let (phone, zone) = await linked()
    let bank = phone.shown!.openTodos.first { $0.title == "Call the bank" }!
    await phone.stop(done: false)
    check(phone.shown!.timer == nil, "stopped")
    await phone.start(bank.id, bank.title)
    check(phone.shown!.timer?.title == "Call the bank", "started")
    await phone.stop(done: true)
    check(phone.shown!.timer == nil && !phone.shown!.openTodos.contains { $0.id == bank.id }, "stopped and done")
    let block = phone.shown!.plan.blocks.first { $0.title == "History essay" }!
    await phone.skip(block)
    check(!phone.shown!.plan.blocks.contains { $0.key == block.key }, "skipped")
    let late = phone.shown!.decisions.first!
    await phone.leaveLate(late)
    check(phone.shown!.decisions.isEmpty && phone.shown!.badge == 0, "answered: the badge goes down")
    let sent = zone.commands.map { ($0.fields["name"]!, input($0)) }
    check(sent.map(\.0).sorted() == ["late_accept", "skip", "start", "stop", "stop"], "\(sent.map(\.0))")
    check(sent.contains { $0.0 == "stop" && $0.1["done"] as? Bool == true }, "stop and done: done")
    check(sent.contains { $0.0 == "skip" && $0.1["key"] as? String == block.key }, "skip: the block's key")
    check(sent.contains { $0.0 == "late_accept" && ($0.1["item_ids"] as? [Int]) == late.late.map(\.itemId) }, "the items")
}

await test("phone: a lock is kept or let move, by its pin") {
    let lock: [String: Any] = ["key": "lock:12", "kind": "lock", "title": "Gym is locked", "detail": "", "pin_id": 12]
    let zone = MemoryZone()
    zone.macSaves(changed { $0["decisions"] = [lock, lock.merging(["key": "lock:13", "pin_id": 13]) { $1 }]; $0["badge"] = 2 })
    let phone = Phone(store: zone)
    await phone.refresh()
    let (first, second) = (phone.shown!.decisions[0], phone.shown!.decisions[1])
    await phone.keepLock(first)
    await phone.letMove(second)
    check(phone.shown!.badge == 0, "both answered")
    let sent = Dictionary(uniqueKeysWithValues: zone.commands.map { ($0.fields["name"]!, input($0)) })
    check(sent["lock_keep"]?["pin_ids"] as? [Int] == [12] && sent["resolve"]?["unlock_pin_ids"] as? [Int] == [13], "\(sent)")
}

await test("phone: Undo undoes the Mac's command; an undo has no Undo of its own") {
    let (phone, zone) = await linked()
    await phone.add("Buy milk")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added Buy milk", id: 41)
    await phone.refresh()
    await phone.undo(phone.said!)
    let undo = zone.commands.first { $0.fields["name"] == "undo" }
    check(undo.map(input)?["command_id"] as? Int == 41, "undo 41")
    zone.macAnswers(undo!, ok: true, message: "Undid: Added Buy milk", id: 42)
    await phone.refresh()
    check(phone.said == Said(message: "Undid: Added Buy milk", ok: true, undo: nil), "no Undo of an undo")
}

print(failures == 0 ? "All passed" : "\(failures) failed")
exit(failures == 0 ? 0 : 1)
