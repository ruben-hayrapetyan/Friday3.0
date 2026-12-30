import CoreText
import Combine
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
    var refusing: Set<String> = []  // tokens refused, as iCloud refuses one from its other side or an older zone
    var asked: [String?] = []  // the token each read asked with
    var never: Set<String> = []  // commands (by name) iCloud won't take, however often they're asked
    var failing: [Error] = []  // the next saves' errors, one each; then they go in
    struct Refused: Error {}
    struct Lost: Error {}  // passing or not, iCloud can't say ("server response lost")
    struct Gone: Error {}  // the zone isn't there: the save after makes it again

    func passing(_ error: Error) -> Bool { !(error is Refused || error is Lost || error is Gone) }
    func gone(_ error: Error) -> Bool { error is Gone }
    func refuses(_ error: Error) -> Bool { error is Refused }

    func save(_ record: LinkRecord) async throws {
        if offline { throw URLError(.notConnectedToInternet) }
        if !failing.isEmpty { throw failing.removeFirst() }
        if never.contains(record.fields["name"] ?? "") { throw Refused() }
        change += 1
        records[record.name] = (record, change)
    }

    func delete(_ name: String) async throws {
        if offline { throw URLError(.notConnectedToInternet) }
        records[name] = nil
    }

    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        if offline { throw URLError(.notConnectedToInternet) }
        asked.append(token)
        if let token, refusing.contains(token) { throw Refused() }
        let after = Int(token ?? "0") ?? 0
        let found = records.values.filter { $0.change > after }.sorted { $0.change < $1.change }.map(\.record)
        return (found, [], String(change))
    }

    var commands: [LinkRecord] { records.values.map(\.record).filter { $0.type == "Command" }.sorted { $0.name < $1.name } }

    /// The commands in the order the zone has them, as the Mac runs them.
    var inOrder: [LinkRecord] {
        records.values.filter { $0.record.type == "Command" }.sorted { $0.change < $1.change }.map(\.record)
    }

    /// The Mac saving what the phone shows.
    func macSaves(_ json: [String: Any], mac: String = "mac-1") {
        let data = try! JSONSerialization.data(withJSONObject: json)
        let fields = ["version": "\(json["version"] ?? 1)", "made": json["made"] as? String ?? "", "mac": mac,
                      "body": LinkZone.packed(data)!]
        change += 1
        records["snapshot/\(mac)"] = (LinkRecord(type: "Snapshot", name: "snapshot/\(mac)", fields: fields), change)
    }

    /// The Mac answering a question, as PhoneLink.answer does: its answer packed in the Result's message, the
    /// question gone.
    func macAnswers(_ question: LinkRecord, answer: [String: Any]) {
        let key = LinkZone.id(of: question.name)
        let packed = LinkZone.packed(try! JSONSerialization.data(withJSONObject: answer))!
        change += 1
        records["result/\(key)"] = (LinkRecord(type: "Result", name: "result/\(key)",
            fields: ["ok": "true", "message": packed, "command": question.fields["name"] ?? ""]), change)
        records[question.name] = nil
    }

    /// The Mac answering a command, as PhoneLink.run does: a Result, the command gone.
    func macAnswers(_ command: LinkRecord, ok: Bool, message: String, id: Int? = nil, generation: Int? = nil) {
        let key = LinkZone.id(of: command.name)
        var fields = ["ok": ok ? "true" : "false", "message": message, "command": command.fields["name"] ?? ""]
        if let id { fields["command_id"] = String(id) }
        if let generation { fields["generation"] = String(generation) }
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
    if copy["made_utc"] as? String == fixture["made_utc"] as? String,  // as the server says both: one moment
       let at = Words.date(copy["made"] as? String ?? "", in: copy["timezone"] as? String ?? "") {
        copy["made_utc"] = Words.localNow("UTC", at: at) + "Z"
    }
    return copy
}

/// The phone's clock at the fixture's moment (it was made at 9am on Monday 19 October): what's after it is ahead, as
/// it was for the Mac (18 Dec: done keeps what's behind you of it, so a test of done needs its now). Put back after.
func atFixture() {
    let made = fixture["made"] as! String, zone = fixture["timezone"] as! String
    Clock.hold(Words.date(made, in: zone))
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
    check(w.when("2026-11-06T17:00", today: "2026-10-19") == "Fri, Nov 6, 5pm", "further: the date")
    check(w.when("2026-10-12T17:00", today: "2026-10-19") == "Mon, Oct 12, 5pm", "a day gone: the date, not 'Mon'")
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
    check(Words.dayLabel("2026-10-19") == "Mon, Oct 19" && Words.weekday("2026-10-25") == "Sun", "day names")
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

await test("snapshot: a day is the calendar's day's work and events, in order; the week is seven days") {
    // 17 Dec: days run midnight to midnight, as the Mac's Plan page draws them (they followed the 4am planning day)
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let monday = s.day("2026-10-19")
    check(monday.map(\.title) == ["History essay", "Call the bank", "Chem lab"], "\(monday.map(\.title))")
    let show = s.day("2026-10-20").first { $0.title == "Late show" }
    check(show?.isFixed == true, "the 12:30am show is Tuesday's, an event")
    check(s.week.count == 7 && s.week.first == "2026-10-19" && s.week.last == "2026-10-25", "the week")
}

await test("snapshot: each block wears the Mac's paint: its tag's, else its kind's, else Friday's ink; an event its own") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let work = { (preset: String?, area: String?) in
        Snapshot.Block(key: "T1@x", itemId: 1, title: "", preset: preset, start: "", end: "", area: area)
    }
    // a Mac from before it sent paints: the kinds' own, no tags
    s.paints = nil
    check(s.shade(of: work("Assignment", nil)) == .pigment("green") && s.shade(of: work("Exam prep", nil)) == .pigment("green"), "schoolwork")
    check(s.shade(of: work("Routine", nil)) == .pigment("yellow"), "meals yellow")
    check(s.shade(of: work("Task", nil)) == .pigment("manganese") && s.shade(of: work("Errand", nil)) == .pigment("manganese"), "errands")
    check(s.shade(of: work(nil, nil)) == .ink && s.shade(of: work("Something new", nil)) == .ink, "neither: Friday's ink")
    // as the Mac decides them (src/friday/core/paints.py): a tag's paint first, a kind's moved off your events'
    s.paints = Snapshot.Paints(tags: [.init(name: "CHEM 2090", paint: .id("orange")), .init(name: "Old tag", paint: .hue(200)),
                                      .init(name: "Gray", paint: .id("n"))],
                               kinds: [.init(name: "Assignment", paint: .id("green")), .init(name: "Habit", paint: .id("graphite")),
                                       .init(name: "Routine", paint: .id("yellow"))])
    check(s.shade(of: work("Assignment", "CHEM 2090")) == .pigment("orange"), "its tag's, before its kind's")
    check(s.shade(of: work("Assignment", "Old tag")) == .hue(200) && s.shade(of: work(nil, "Gray")) == .neutral, "a hue; gray")
    check(s.shade(of: work("Habit", nil)) == .pigment("graphite"), "a kind moved off your events' paint")
    check(s.shade(of: work("Something new", "No such tag")) == .neutral, "a tag with no paint: as the Mac, the gray")
    check(s.shade(of: work("Something new", nil)) == .ink, "no tag, no kind's paint: Friday's ink")
    check(s.shade(of: work("Routine", nil)) == .pigment("yellow"), "a routine: its kind's")
    check(s.shade(area: nil, preset: "Something new") == .neutral, "a to-do's dot: the gray, never the ink")
    check(s.shade(area: "CHEM 2090", preset: nil) == .pigment("orange"), "a to-do's dot: its tag's")
    check(work("Assignment", nil).isWork && work("Habit", nil).isWork && !work("Routine", nil).isWork, "meals aren't ticked")
    var event = work("Class", "CHEM 2090")
    event.fixed = true
    check(!event.isWork, "nor events")
    check(s.shade(of: event) == .pigment("graphite"), "an event with no paint of its own: never its tag's")
    event.paint = "sapgreen"
    check(s.shade(of: event) == .pigment("sapgreen"), "an event's own")
    let e = Snapshot.Event(id: 1, title: "", start: nil, end: nil, preset: nil, color: nil, chromaColor: "pink",
                           categoryColor: "blue", calendarColor: "orange")
    check(e.paint == "pink", "Chroma's before its category's and calendar's")
    check(Snapshot.Event(id: 1, title: "", categoryColor: "blue", calendarColor: "orange").paint == "blue", "category")
}

await test("day: what you timed, ate and are timing, each beside the rest of its hours, never over them (11 Dec)") {
    // the user: "i'm timing laundry now and i did some chem prep, then got breakfast, then did more chem prep but none of
    // that shows cuz the current timinig is overshadowwing all of that"
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let day = "2026-10-19", now = "2026-10-19T10:00"
    let sitting = { (a: String, b: String) in
        Snapshot.Block(key: "S7@\(day)T\(a)", itemId: 7, title: "CHEM 2090 prep", preset: "Exam prep", start: "\(day)T\(a)", end: "\(day)T\(b)")
    }
    s.timer = Snapshot.Timer(itemId: 50, title: "Laundry", started: "\(day)T08:00", minutes: 0)
    s.alongside = [Snapshot.Timer(itemId: 61, title: "Reading", started: "\(day)T09:15", minutes: 0)]
    s.plan.sessions = [sitting("08:30", "09:00"), sitting("09:30", "09:50")]
    s.plan.blocks.append(Snapshot.Block(key: "T70@\(day)T09:00", itemId: 70, title: "Breakfast", preset: "Routine",
                                        start: "\(day)T09:00", end: "\(day)T09:30"))  // the routine the meal ticks off
    s.plan.blocks.append(Snapshot.Block(key: "T7@\(day)T08:30", itemId: 7, title: "CHEM 2090 prep", preset: "Exam prep",
                                        start: "\(day)T08:30", end: "\(day)T09:00", state: "timed"))  // the sitting's plan
    s.meals = Snapshot.Meals(on: true, days: [.init(date: day, meals: [
        .init(id: 1, kind: "breakfast", date: day, start: "\(day)T09:00", end: "\(day)T09:20", itemId: 70, nth: 1)])])
    let drawn = s.day(day, showing: Showing(), now: now)
    check(drawn.filter { $0.look == "running" }.map(\.title) == ["Laundry", "Reading"], "both timers: \(drawn.map(\.title))")
    check(drawn.filter { $0.look == "sitting" }.count == 2, "both sittings")
    check(drawn.first { $0.look == "meal" }.map { ($0.title, $0.state) } ?? ("", nil) == ("Breakfast", "done"), "breakfast, done")
    check(!drawn.contains { $0.key == "T70@\(day)T09:00" }, "the routine the meal ticked off gives way to it")
    check(!drawn.contains { $0.key == "T7@\(day)T08:30" }, "the planned block a sitting covered gives way to it")
    let laundry = drawn.first { $0.title == "Laundry" }!
    check((laundry.start, laundry.end) == ("\(day)T08:00", now), "from when it began to now")
    let placed = Day.layout(drawn, on: day)
    let at = { (b: Snapshot.Block) in placed.first { $0.block.key == b.key }! }
    for other in placed where other.block.key != laundry.key && other.block.start < now && other.block.end > laundry.start {
        check(at(laundry).column != other.column && at(laundry).columns > 1, "\(other.block.title) beside Laundry, not under it")
    }
    let reading = at(drawn.first { $0.title == "Reading" }!)
    check(reading.column != at(drawn.first { $0.key == "S7@\(day)T09:30" }!).column, "the 9:30 sitting beside Reading too")
    // what you did shows whatever Friday's plan switch says; the timer begun before midnight, in both days
    var off = Showing()
    off.plan = false
    let without = s.day(day, showing: off, now: now)
    check(without.filter { $0.look != nil }.count == 5 && !without.contains { $0.look == nil && !$0.isFixed }, "only what you did")
    s.timer = Snapshot.Timer(itemId: 50, title: "Laundry", started: "2026-10-18T23:30", minutes: 0)
    check(s.day("2026-10-18", showing: Showing(), now: now).contains { $0.title == "Laundry" }
          && s.day(day, showing: Showing(), now: now).contains { $0.title == "Laundry" }, "over midnight: both days")
    s.timer = Snapshot.Timer(itemId: 50, title: "Laundry", started: now, minutes: 0)
    check(s.day(day, showing: Showing(), now: now).first { $0.title == "Laundry" }?.end == "\(day)T10:01", "just begun: a minute")
    s.timer = Snapshot.Timer(itemId: 50, title: "Laundry", started: nil, minutes: 0, elapsedS: 45 * 60)
    check(s.day(day, showing: Showing(), now: now).first { $0.title == "Laundry" }?.start == "\(day)T09:15", "from what's elapsed")
    check(s.day(day, showing: Showing(), now: nil).allSatisfy { $0.look != "running" }, "no time given: no timer drawn")
}

await test("day: meals as Insights has them: being eaten runs to now, a second dinner by its own name, skipped draws nothing") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let day = "2026-10-19"
    s.meals = Snapshot.Meals(on: true, eating: .init(id: 4, kind: "snack", date: day, start: "\(day)T09:50", end: nil),
                             days: [.init(date: day, meals: [
                                .init(id: 1, kind: "dinner", date: day, start: "\(day)T07:00", end: "\(day)T07:30", nth: 1),
                                .init(id: 2, kind: "dinner", date: day, start: "\(day)T08:00", end: "\(day)T08:30", nth: 2),
                                .init(id: 3, kind: "lunch", date: day, start: nil, end: nil, skipped: true),
                                .init(id: 4, kind: "snack", date: day, start: "\(day)T09:50", end: nil)])])
    let meals = s.eaten(now: "\(day)T10:00")
    check(meals.map(\.title) == ["Dinner", "Second dinner", "Snack"], "\(meals.map(\.title))")
    check(meals.last.map { ($0.end, $0.look, $0.state) } ?? ("", nil, nil) == ("\(day)T10:00", "eating", nil), "eating: to now")
    check(meals.allSatisfy { $0.itemId < 0 && $0.preset == "Routine" }, "no routine of its own: its own id, a routine's kind")
    check(Snapshot.mealLabel("dinner", nth: 6) == "Dinner 6" && Snapshot.mealLabel("snack", nth: 2) == "Snack", "names")
    s.meals?.on = false
    check(s.eaten(now: "\(day)T10:00").isEmpty, "meals not tracked: none")
}

await test("phone: Stop and Done for what's timed alongside show at once; the main timer goes on") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.alongside = [Snapshot.Timer(itemId: 5, title: "Call the bank", started: "2026-10-19T09:10", minutes: 0)]
    let stopped = Phone.apply(.stopped(itemId: 5, done: false), to: s, local: -1)
    check(stopped.alongside?.isEmpty == true && stopped.timer?.itemId == 1, "stopped alongside: the main goes on")
    check(stopped.todos.contains { $0.id == 5 }, "stopped: still to do")
    let done = Phone.apply(.stopped(itemId: 5, done: true), to: s, local: -1)
    check(done.alongside?.isEmpty == true && !done.todos.contains { $0.id == 5 } && done.timer?.itemId == 1, "done: gone")
    let main = Phone.apply(.stopped(itemId: nil, done: false), to: s, local: -1)
    check(main.timer?.itemId == 5 && main.alongside?.isEmpty == true,
          "the main stopped: the one alongside goes on as the main one, as the Mac's (18 Dec)")
    check(Phone.apply(.done(itemId: 5), to: s, local: -1).alongside?.isEmpty == true, "marked done: its timer goes")
}

await test("to-do: grouped and sorted as the Mac lists it, every grouping and sort and the Due view (tests/phone/todo_views.json)") {
    // the user: "what if you don't want to see it in sorted order but rather the order that you see it on the mac"
    let path = ProcessInfo.processInfo.environment["TODO_VIEWS"] ?? "../tests/phone/todo_views.json"
    let data = try Data(contentsOf: URL(fileURLWithPath: path))
    let shared = try JSONSerialization.jsonObject(with: data) as! [String: Any]
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let todos = { (key: String) in try decoder.decode([Snapshot.Todo].self, from: JSONSerialization.data(withJSONObject: shared[key]!)) }
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.todos = try todos("items")
    s.doneToday = try todos("done")
    s.next = shared["next"] as? [String: String]
    s.plan.blocks = []
    let today = shared["today"] as! String, now = shared["now"] as! String
    let expected = shared["expected"] as! [String: [[Any]]]
    check(expected.count == 13, "every grouping and sort, and Due: \(expected.count)")
    for (key, groups) in expected {
        let parts = key.split(separator: "/").map(String.init)
        let view = ListView(sameAsMac: false, group: parts[0], sort: parts.count > 1 ? parts[1] : "Next up", showDone: parts[0] != "Due")
        let made = s.todoGroups(view, today: today, now: now).map { "\($0.name): \($0.todos.map(\.id))" }
        let want = groups.map { "\($0[0] as! String): \($0[1] as! [Int])" }
        check(made == want, "\(key):\n   phone \(made)\n   web   \(want)")
    }
    // 24 Dec, the audit: work due at the end of a day, kept as the next day's start, is under the day its row says; by
    // your own day start; and past midnight, while it isn't due yet, still today's
    let due = { (now: String) in s.todoGroups(ListView(sameAsMac: false, group: "Due"), today: String(now.prefix(10)), now: now) }
    let under = { (id: Int, now: String) in due(now).first { $0.todos.contains { $0.id == id } }?.name }
    check(under(19, "2026-10-21T14:00") == "Fri 23" && under(19, "2026-10-22T14:00") == "Tomorrow" && under(19, "2026-10-23T14:00") == "Today",
          "due Fri, end of day: \(under(19, "2026-10-21T14:00") ?? "nowhere")")
    check(under(19, "2026-10-24T01:30") == "Today" && under(19, "2026-10-24T04:30") == "Overdue", "in the small hours before it's due, and after")
    s.dayStart = "09:00"  // 8 is due Thu 22 at 9am: the end of Wednesday for a day that turns then
    check(under(8, "2026-10-19T14:00") == "Wed 21" && under(19, "2026-10-19T14:00") == "Sat 24", "your own day start")
    s.dayStart = "04:00"
    // the phone's own: overdue work hidden, everywhere; the Mac's choice followed, or not
    var hide = ListView(sameAsMac: false, group: "Due", sort: "Next up", hideOverdue: true)
    check(!s.todoGroups(hide, today: today, now: now).contains { $0.name == "Overdue" }, "no Overdue group")
    hide.group = "When"
    check(!s.todoGroups(hide, today: today, now: now).flatMap(\.todos).contains { [4, 5].contains($0.id) }, "nor overdue rows")
    let mac = Snapshot.TodoView(group: "Tag", sort: "Title", showDone: true)
    check(ListView(sameAsMac: true, group: "Due", hideOverdue: true).effective(mac) == ListView(sameAsMac: true, group: "Tag", sort: "Title", showDone: true, hideOverdue: true),
          "same as my Mac: its grouping, sort and Show done; hiding overdue stays the phone's")
    check(ListView(sameAsMac: false, group: "Due").effective(mac).group == "Due" && ListView().effective(nil) == ListView(), "else the phone's own")
    check(s.todoGroups(ListView(sameAsMac: false, group: "When"), today: today, now: now, query: "quiz").flatMap(\.todos).map(\.id) == [15],
          "a search: within the groups")
}

await test("month: pages, one a month, twenty years either way of today's, each in six rows or fewer (22 Dec)") {
    let today = "2026-11-12"
    let at = MonthGrid.index(of: today, around: today) ?? -1
    check(MonthGrid.month(at: at, around: today) == "2026-11-01", "today's month: \(at)")
    check(MonthGrid.index(of: "2026-11-30", around: today) == at && MonthGrid.index(of: "2026-12-01", around: today) == at + 1
          && MonthGrid.index(of: "2026-10-31", around: today) == at - 1, "a day's page is its month's")
    check(MonthGrid.month(at: at + 1, around: today) == "2026-12-01" && MonthGrid.month(at: at + 2, around: today) == "2027-01-01"
          && MonthGrid.month(at: at - 11, around: today) == "2025-12-01", "over the years' ends")
    check(MonthGrid.month(at: 0, around: today) == "2006-11-01" && MonthGrid.month(at: MonthGrid.pages - 1, around: today) == "2046-11-01",
          "the first and the last")
    check(MonthGrid.month(at: -1, around: today) == nil && MonthGrid.month(at: MonthGrid.pages, around: today) == nil
          && MonthGrid.index(of: "2046-12-01", around: today) == nil && MonthGrid.index(of: "2006-10-31", around: today) == nil, "none past them")
    for i in 0..<MonthGrid.pages {
        guard let first = MonthGrid.month(at: i, around: today) else { check(false, "no month at \(i)"); break }
        let there = MonthGrid.index(of: first, around: today)
        if there != i { check(false, "\(first) is page \(i), found at \(there ?? -1)") }
        for start in ["sun", "mon", "sat"] where MonthGrid(of: first, weekStart: start).weeks.count > MonthGrid.rows {
            check(false, "\(first) from \(start) needs more than \(MonthGrid.rows) rows")
        }
    }
}

await test("month: its dots are each day's own, kept while nothing changes, and quick on a full calendar (22 Dec)") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let (event, block) = (s.plan.fixed.first { !$0.isAllDay }!, s.plan.blocks[0])
    s.plan.fixed = []
    s.plan.blocks = []
    let paints = ["sage", "ochre", "plum", "teal", "brick"]
    for i in 0..<365 {  // a year of three events a day, one of them past midnight, and sixteen weeks of six blocks
        let day = Words.adding(i, to: "2026-10-15")!, next = Words.adding(i + 1, to: "2026-10-15")!
        for (n, times) in [("\(day)T09:00", "\(day)T10:00"), ("\(day)T13:00", "\(day)T14:30"), ("\(day)T23:00", "\(next)T01:00")].enumerated() {
            var e = event
            (e.id, e.title, e.start, e.end, e.chromaColor) = (90_000 + i * 10 + n, "Event \(i) \(n)", times.0, times.1, paints[(i + n) % 5])
            s.plan.fixed.append(e)
        }
        for n in 0..<(i < 112 ? 6 : 0) {
            var b = block
            (b.key, b.itemId, b.start, b.end) = ("B\(i)-\(n)", 80_000 + n, "\(day)T\(10 + n):00", "\(day)T\(10 + n):45")
            s.plan.blocks.append(b)
        }
    }
    s.repeats = (0..<12).map { n in
        Repeat(title: "Club \(n)", calendar: "Personal", start: "2026-09-01T19:00", minutes: 60, after: "2026-09-01T00:00",
               rule: .init(freq: "WEEKLY", interval: 1, byDay: ["TU", "TH"], byMonthDay: [], byMonth: [], until: nil, wkst: "MO"))
    }
    let days = MonthGrid(of: "2026-11-12").weeks.flatMap { $0 }.compactMap { $0 }
    let marks = MonthMarks()
    for day in days {
        let things = s.day(day, showing: Showing())
        var seen = Set<Shade>()
        let shades = (s.allDay(day).map { Shade.pigment($0.paint ?? "graphite") } + things.map(s.shade(of:))).filter { seen.insert($0).inserted }
        let mark = marks.of(s, Showing()).day(day)
        if mark != MonthMarks.Mark(things: things.count, shades: Array(shades.prefix(3))) { check(false, "\(day): \(mark)") }
    }
    check(marks.of(s, Showing()).day("2026-11-10").things > marks.of(s, Showing()).day("2026-11-11").things, "Tuesday has its clubs")
    let before = marks.of(s, Showing()).day("2026-11-11").things
    s.plan.fixed.removeAll { $0.start == "2026-11-11T09:00" }
    check(marks.of(s, Showing()).day("2026-11-11").things == before - 1, "a change on the calendar shows")
    var none = Showing()
    none.plan = false
    check(marks.of(s, none).day("2026-11-11").things < before - 1, "and what Show hides")
    let drawing = marks.of(s, none).drawing
    check(marks.of(s, none).drawing == drawing && marks.of(s, Showing()).drawing != drawing, "a drawing's number changes with it")
    // it was 360 ms here (75 now), and every page asked for it twice
    let took = (0..<5).map { _ -> Double in
        let began = Date(), fresh = MonthMarks().of(s, Showing())
        for day in days { _ = fresh.day(day) }
        return Date().timeIntervalSince(began) * 1000
    }.min()!
    print(String(format: "  a full month's dots: %.0f ms", took))
    check(took < 180, "a month's dots took \(Int(took)) ms")
}

await test("month: its days in weeks from the Mac's first weekday, the months either side; why a day lists nothing") {
    // 17 Dec: the Mac's week start (Settings → Schedule), as its month starts its rows (MonthView.tsx); Monday if unsaid
    let november = MonthGrid(of: "2026-11-12", weekStart: "sun")  // 1 November 2026 is a Sunday
    check(november.weeks.first?.first == "2026-11-01" && november.weeks.count == 5, "\(november.weeks.first ?? [])")
    check(november.weeks.last == ["2026-11-29", "2026-11-30", nil, nil, nil, nil, nil], "the last week, filled out")
    check(november.weeks.allSatisfy { $0.count == 7 } && november.weeks.flatMap { $0 }.compactMap { $0 }.count == 30, "30 days")
    check((november.before, november.after) == ("2026-10-01", "2026-12-01"), "\(november.before ?? "") \(november.after ?? "")")
    let february = MonthGrid(of: "2027-02-14", weekStart: "sun")  // a Monday first; 28 days
    check(february.weeks.first == [nil, "2027-02-01", "2027-02-02", "2027-02-03", "2027-02-04", "2027-02-05", "2027-02-06"], "Monday the 1st")
    check(february.after == "2027-03-01" && MonthGrid(of: "2027-01-31").before == "2026-12-01", "across a year")
    let mondays = MonthGrid(of: "2026-11-12")  // the Mac's own default
    check(mondays.weeks.first == [nil, nil, nil, nil, nil, nil, "2026-11-01"] && mondays.weeks.count == 6,
          "Monday first: Sunday the 1st, last: \(mondays.weeks.first ?? [])")
    check(MonthGrid(of: "2027-02-14", weekStart: "mon").weeks.first?.first == "2027-02-01", "Monday the 1st, first")
    check(MonthGrid(of: "2026-11-12", weekStart: "sat").weeks.first?.prefix(2) == [nil, "2026-11-01"], "Saturday first")
    check(MonthGrid.letters("mon") == ["M", "T", "W", "T", "F", "S", "S"] && MonthGrid.letters("sun").first == "S"
          && MonthGrid.letters("wed") == ["W", "T", "F", "S", "S", "M", "T"], "the letters over it")
    check(Lists.empty("2026-11-11", today: "2026-11-12") == "Before today: Friday on your Mac has the past.", "before")
    // 17 Dec: the phone has the four weeks before today (past_from): a day there with nothing in it had nothing, and
    // only what's before them is the Mac's alone
    check(Lists.empty("2026-11-11", today: "2026-11-12", pastFrom: "2026-10-15") == "Nothing planned.", "a day it has")
    check(Lists.empty("2026-10-15", today: "2026-11-12", pastFrom: "2026-10-15") == "Nothing planned.", "its first day")
    check(Lists.empty("2026-10-14", today: "2026-11-12", pastFrom: "2026-10-15")
          == "Before Thu, Oct 15: Friday on your Mac has the past.", "further back")
    check(Lists.empty("2026-11-19", today: "2026-11-12") == "Nothing on your calendar.", "past the week: the calendar's")
    check(Lists.empty("2027-11-13", today: "2026-11-12") == "Friday reads your calendars a year ahead.", "past the year")
    check(Lists.empty("2027-11-12", today: "2026-11-12") == "Nothing on your calendar.", "a year on: still read")
    check(Lists.empty("2026-11-18", today: "2026-11-12") == "Nothing planned.", "in the week")
}

await test("repeats: every day of every case falls as dateutil expands it (tests/phone/repeats.json)") {
    // 11 Dec, the user: "do the proper fix" for the calendar years ahead: repeats drawn here from their rules
    let path = ProcessInfo.processInfo.environment["REPEATS"] ?? "../tests/phone/repeats.json"
    let data = try Data(contentsOf: URL(fileURLWithPath: path))
    let file = try JSONSerialization.jsonObject(with: data) as! [String: Any]
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    var checked = 0
    for c in file["cases"] as! [[String: Any]] {
        let name = c["name"] as! String
        guard let rule = c["repeat"] as? [String: Any] else { continue }
        let sent: [String: Any] = ["title": name, "start": c["start"]!, "minutes": c["minutes"]!, "all_day": c["all_day"]!,
                                   "gone": c["except"]!, "after": c["after"]!, "rule": rule]
        let r = try decoder.decode(Repeat.self, from: JSONSerialization.data(withJSONObject: sent))
        var wrong: [String] = []
        for (day, starts) in c["starts"] as! [String: [String]] {
            let got = r.starts(on: day).map { [$0] } ?? []
            if got != starts { wrong.append("\(day): \(got) not \(starts)") }
            checked += 1
        }
        check(wrong.isEmpty, "\(name): \(wrong.sorted().prefix(4))")
    }
    check(checked >= 4800, "every day of every case: \(checked)")
}

await test("repeats: drawn on their days among the calendar's events, from where what was read ends (11 Dec)") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let rule = Repeat.Rule(freq: "WEEKLY", interval: 1, byDay: ["TU", "TH"], byMonthDay: [], byMonth: [], until: nil, wkst: "MO")
    s.repeats = [Repeat(title: "Climbing Club", calendar: "Personal", calendarColor: "orange", start: "2026-09-01T19:00",
                        minutes: 120, after: "2027-12-01T00:00", rule: rule),
                 Repeat(title: "Mom's birthday", start: "2000-03-14T00:00", minutes: 1440, allDay: true, after: "2027-12-01T00:00",
                        rule: Repeat.Rule(freq: "YEARLY", interval: 1, byDay: [], byMonthDay: [], byMonth: [], until: nil, wkst: "MO"))]
    let club = s.day("2036-03-04").first { $0.title == "Climbing Club" }  // a Tuesday, ten years on
    check(club?.start == "2036-03-04T19:00" && club?.end == "2036-03-04T21:00", "ten years on: \(String(describing: club))")
    check(s.day("2036-03-05").allSatisfy { $0.title != "Climbing Club" }, "not on a Wednesday")
    check(s.day("2027-11-30").allSatisfy { $0.title != "Climbing Club" }, "before where it's drawn from: what was read shows")
    check(s.allDay("2031-03-14").map(\.title) == ["Mom's birthday"], "a birthday, any year")
    let drawn = s.repeating(around: "2036-03-04").first { $0.title == "Climbing Club" }
    check(drawn?.ahead == true && drawn?.calendarColor == "orange" && drawn!.id >= Repeat.ids, "as an event of your calendar's")
    let ids = (0..<40).compactMap { Words.adding($0, to: "2036-03-01") }.flatMap { s.repeating(around: $0) }.map(\.id)
    check(Set(ids).count == Set(ids.map { $0 }).count, "an id each")
}

await test("paint: a hue's and the gray's color as the Mac's pages mix them (tests/phone/paints.json, the web's areaHex)") {
    let path = ProcessInfo.processInfo.environment["PAINTS"] ?? "../tests/phone/paints.json"
    let shared = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: path))) as! [String: Any]
    let hexes = shared["area_hexes"] as! [String: [String]]
    check(hexes.count >= 9, "the shared colors: \(hexes.count)")
    for (key, pair) in hexes {
        let shade: Shade = key == "n" ? .neutral : .hue(Int(key)!)
        let mixed = [false, true].map { String(format: "#%06x", shade.hex(dark: $0)!) }
        check(mixed == pair, "\(key): \(mixed) as the web's \(pair)")
    }
    check(Shade.pigment("green").hex(dark: false) == nil && Shade.ink.hex(dark: true) == nil, "a pigment's and the ink's: their own")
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
    s.next = nil  // a Mac from before it sent each one's next start: the week's blocks
    check(s.todoList.map(\.id) == [-1, 5, 3, 1, 4], "\(s.todoList.map(\.id)): meals, habits, long term aside")
    s.next = ["1": "2026-10-19T08:00", "5": "2026-10-19T10:00", "2": "2026-10-19T07:00"]  // the Mac's, past the week too
    check(s.todoList.map(\.id) == [-1, 2, 1, 5, 4], "\(s.todoList.map(\.id)): by the Mac's next starts, a repeat once at its next")
}

await test("day: blocks on the timeline from midnight, as the Mac's Plan page draws a day, side by side where they overlap") {
    // 17 Dec, a test user: the phone's day began at 4am (Friday's planning day), the Mac's at midnight
    let b = { (key: String, start: String, end: String) in
        Snapshot.Block(key: key, itemId: 1, title: key, start: "2026-10-19T\(start)", end: "2026-10-19T\(end)")
    }
    let placed = Day.layout([b("lab", "13:00", "15:00"), b("meeting", "14:00", "14:30"), b("call", "14:15", "14:45"),
                             b("dinner", "18:00", "19:00"), b("early", "02:00", "03:00")], on: "2026-10-19")
    let by = Dictionary(uniqueKeysWithValues: placed.map { ($0.block.key, $0) })
    check(by["lab"]?.top == 780 && by["lab"]?.length == 120, "1pm is 13 hours after midnight")
    check(by["lab"]?.column == 0 && by["meeting"]?.column == 1 && by["call"]?.column == 2, "three across")
    check([by["lab"], by["meeting"], by["call"]].allSatisfy { $0?.columns == 3 }, "the cluster shares the width")
    check(by["dinner"]?.columns == 1 && by["dinner"]?.column == 0, "alone again after")
    check(by["early"]?.top == 120 && by["early"]?.length == 60, "2am that morning is that day's, as on the Mac")
    let show = [Snapshot.Block(key: "show", itemId: 2, title: "", start: "2026-10-20T00:30", end: "2026-10-20T02:00")]
    check(Day.layout(show, on: "2026-10-19").isEmpty, "12:30am Tuesday is Tuesday's, not Monday's")
    check(Day.layout(show, on: "2026-10-20").first.map { $0.top == 30 && $0.length == 90 } == true, "Tuesday's, near its start")
    let over = [Snapshot.Block(key: "late", itemId: 3, title: "", start: "2026-10-19T23:30", end: "2026-10-20T01:00")]
    check(Day.layout(over, on: "2026-10-19").first.map { $0.top == 1410 && $0.length == 30 } == true, "clipped at midnight")
    check(Day.layout(over, on: "2026-10-20").first.map { $0.top == 0 && $0.length == 60 } == true, "and its rest the next day")
    let lone = Day.layout([b("a", "09:00", "10:00"), b("b", "10:00", "11:00")], on: "2026-10-19")
    check(lone.allSatisfy { $0.columns == 1 }, "one after another isn't overlapping")
    check(Day.minutes("2026-10-20T01:30", on: "2026-10-20") == 90, "the now line at 1:30am: 90 minutes down")
    check(Words.calendarDay("2026-10-20T01:30") == "2026-10-20", "the calendar's today turns at midnight, as the Mac's")
}

await test("day: a block widens over the columns to its right that are free for its whole time (11 Dec: squished)") {
    let b = { (key: String, start: String, end: String) in
        Snapshot.Block(key: key, itemId: 1, title: key, start: "2026-10-19T\(start)", end: "2026-10-19T\(end)")
    }
    // at 9 three begin, shortest first: lunch (column 0), a sitting (1), the timer (2); the lab at 9:40 finds column 0
    // free and column 1 free for its whole time; the seminar at 10:15 has a call beside it in column 1
    let placed = Day.layout([b("timer", "09:00", "11:00"), b("sitting", "09:00", "09:30"), b("lunch", "09:00", "09:20"),
                             b("lab", "09:40", "10:10"), b("seminar", "10:15", "10:50"), b("call", "10:20", "10:40")],
                            on: "2026-10-19")
    let by = Dictionary(uniqueKeysWithValues: placed.map { ($0.block.key, $0) })
    check(placed.allSatisfy { $0.columns == 3 }, "one cluster, three across: \(placed.map(\.columns))")
    check([by["lunch"]?.column, by["sitting"]?.column, by["timer"]?.column] == [0, 1, 2], "shortest first")
    check(by["lab"]?.column == 0 && by["lab"]?.span == 2, "the lab takes column 1 too, free for its whole time")
    check(by["lunch"]?.span == 1 && by["sitting"]?.span == 1, "never over what's beside it at the same time")
    check(by["seminar"]?.column == 0 && by["seminar"]?.span == 1, "column 1 is the call's for part of its time")
    check(by["call"]?.column == 1 && by["call"]?.span == 1, "the timer holds column 2 through the call")
    check(by["timer"]?.span == 1, "the last column has nothing to its right")
}

await test("calendar: past the week, Friday's own and your calendars a year ahead, each once (11 Dec)") {
    // the user: "events far into the future don't show up ... events that i have on my calendar no matter when"
    var sent = fixture
    var plan = sent["plan"] as! [String: Any]
    let week = (plan["fixed"] as! [[String: Any]])
    let advising: [String: Any] = ["id": 9001, "title": "Advising", "start": "2026-11-30T14:00", "end": "2026-11-30T15:00"]
    sent["later"] = ["blocks": [], "fixed": [advising] + week.prefix(1), "day_hours": [:]]  // one of the week's again
    sent["ahead"] = [["id": 1_000_000_000, "title": "Flight to Denver", "start": "2027-04-16T08:00",
                      "end": "2027-04-16T11:30", "calendar": "Home", "calendar_color": "violet", "location": "ITH",
                      "ahead": true],
                     ["id": 1_000_000_001, "title": "Spring break", "start": "2027-03-13T00:00", "end": "2027-03-21T00:00",
                      "calendar": "Home", "ahead": true]]
    plan["fixed"] = week
    sent["plan"] = plan
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: sent))!)!
    check(s.later == nil && s.ahead == nil, "taken into the plan as it's read")
    check(s.plan.fixed.filter { $0.id == week.first?["id"] as? Int }.count == 1, "a day both reach: once")
    check(s.day("2026-11-30").map(\.title).contains("Advising"), "Friday's own, three weeks on")
    let flight = s.day("2027-04-16").first { $0.title == "Flight to Denver" }
    check(flight != nil && s.plan.fixed.first { $0.title == "Flight to Denver" }?.ahead == true, "a year ahead, as it is")
    check(s.plan.fixed.first { $0.title == "Flight to Denver" }?.location == "ITH", "where it is")
    check(s.allDay("2027-03-15").map(\.title) == ["Spring break"], "all day, across its days")
}

await test("day: the week strip shows the week from today that holds the day; a swipe goes as far as a year (11 Dec)") {
    check(Day.weekOf("2026-11-12", today: "2026-11-12") == (0..<7).compactMap { Words.adding($0, to: "2026-11-12") }, "this week")
    check(Day.weekOf("2026-11-18", today: "2026-11-12").first == "2026-11-12", "its last day: still this week")
    check(Day.weekOf("2026-11-19", today: "2026-11-12").first == "2026-11-19", "a day on: the next week")
    check(Day.weekOf("2027-04-16", today: "2026-11-12").contains("2027-04-16"), "April: its own week")
    check(Day.weekOf("2026-11-01", today: "2026-11-12").first == "2026-10-29", "before today: its own week (17 Dec)")
    check(Day.stepped("2026-11-18", by: 1, today: "2026-11-12") == "2026-11-19", "past the week: on")
    check(Day.stepped("2027-11-12", by: 1, today: "2026-11-12") == nil, "past the year: no further")
    check(Day.stepped("2026-11-12", by: -1, today: "2026-11-12") == nil, "a Mac that sends no past: no further than today")
    check(Day.stepped("2026-11-14", by: -7, today: "2026-11-12") == "2026-11-12", "a week back from near today: today")
    check(Day.stepped("2026-11-15", by: -7, today: "2026-11-12") == "2026-11-12", "a week back from early on: today")
}

await test("day: each tile looks as the Mac draws its kind; one you're not going to sits behind (12 Dec)") {
    // the user: "why does my phone show events that i'm skipping" ... "make it show the same kinds of things as a mac"
    let ev = { (leftOut: String?, gives: String?, holds: Bool) -> Snapshot.Event in
        var e = Snapshot.Event(id: 1, title: "Gym", start: "2026-10-19T18:00", end: "2026-10-19T19:00", preset: nil, color: nil,
                               chromaColor: nil, categoryColor: nil, calendarColor: nil)
        e.leftOut = leftOut
        e.givesWayTo = gives
        e.holds = holds ? Snapshot.Event.Holds(id: 9, title: "Essay") : nil
        return e
    }
    check(Day.held(ev("skipped", nil, false)) == "off" && Day.held(ev("paused", nil, false)) == "off", "skipped, paused: off")
    check(Day.held(ev(nil, "Essay", false)) == "proposed", "Friday's suggestion")
    // until 24 Dec it came first, and a Mac went on sending it after Skip it: skipped, the tile still asked "Skip?"
    check(Day.held(ev("skipped", "Essay", false)) == "off" && Day.held(ev("through", "Essay", false)) == "open", "what you chose first")
    check(Day.held(ev("through", nil, false)) == "open" && Day.held(ev("free", nil, false)) == "open", "its time free for work")
    check(Day.held(ev(nil, nil, true)) == "holds" && Day.held(ev(nil, nil, false)) == nil, "holding a task's time; going")
    var b = Snapshot.Block(key: "F1@x", itemId: 1, title: "Gym", start: "2026-10-19T18:00", end: "2026-10-19T19:00", fixed: true)
    b.held = "off"
    let off = Day.tileLook(b)
    check(!off.fill && off.edge == .dashed && off.grayEdge && off.struck && off.faded && off.behind && !off.stripe, "not going: \(off)")
    b.held = "proposed"
    check(Day.tileLook(b).edge == .dotted && Day.tileLook(b).badge == "Skip?" && Day.tileLook(b).fill, "Skip?: in its color, dotted")
    b.held = "open"
    check(!Day.tileLook(b).fill && Day.tileLook(b).edge == .dashed && !Day.tileLook(b).behind, "free for work: dashed, beside")
    var w = Snapshot.Block(key: "T2@x", itemId: 2, title: "Essay", start: "2026-10-19T09:00", end: "2026-10-19T10:00")
    check(Day.tileLook(w) == Day.TileLook(), "planned: as it is")
    w.pinned = "locked"
    check(Day.tileLook(w).edge == .solid && Day.tileLook(w).badge == "lock", "locked: a solid edge and its lock")
    w.pinned = "preferred"
    check(Day.tileLook(w).badge == "pin", "pinned: its pin")
    w.pinned = nil
    w.tentative = true
    check(!Day.tileLook(w).fill && Day.tileLook(w).edge == .dashed && Day.tileLook(w).faded, "could fit here: dashed, gray")
    w.tentative = nil
    w.state = "missed"
    check(!Day.tileLook(w).fill && Day.tileLook(w).faded, "missed: faint")
}

await test("phone: work moved by hand is pinned where it's let go, an event retimed or edited, each at once (12 Dec)") {
    // the user: "you should be able to do the same kinds of event manipulations as mac (locking, making, moving etc)"
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let block = s.plan.blocks.first { !$0.isFixed }!
    let moved = Phone.apply(.moved(key: block.key, itemId: block.itemId, start: "2026-10-20T08:00", end: "2026-10-20T09:00",
                                   how: "preferred"), to: s, local: -1)
    let now = moved.plan.blocks.first { $0.itemId == block.itemId && $0.start == "2026-10-20T08:00" }
    check(now?.pinned == "preferred" && now?.key.hasSuffix("@2026-10-20T08:00") == true, "pinned there, keyed by its new start")
    let event = s.plan.fixed.first!
    s = Phone.apply(.eventEdited(eventId: event.id, title: "Lab (204)", start: nil, end: nil, location: "Baker 204", notes: nil),
                    to: s, local: -1)
    let edited = s.plan.fixed.first { $0.id == event.id }!
    check(edited.title == "Lab (204)" && edited.location == "Baker 204" && edited.start == event.start, "only what changed")
    let draft = EventDraft.of(edited, in: s)
    check(draft.title == "Lab (204)" && draft.location == "Baker 204" && draft.start == edited.start, "its sheet, as it is")
    check(EventDraft.at("2026-10-20T15:15").end == "2026-10-20T16:15", "held at 3:15: an hour from there")
    let q = { (points: Double) in Day.quarterHours(points, perHour: 60) }
    check(q(31) == 30 && q(-7) == 0 && q(-8) == -15 && q(-23) == -30, "quarter hours, either way, to the nearest")
    let (phone, zone) = await linked()
    let work = phone.shown!.plan.blocks.first { !$0.isFixed }!
    await phone.move(work, to: "2026-10-20T08:00", "2026-10-20T09:00")
    await phone.lock(work)
    let lab = phone.shown!.plan.fixed.first!
    await phone.retime(lab.id, title: lab.title, to: "2026-10-20T15:00", "2026-10-20T16:00")
    let sent = zone.commands.compactMap { $0.fields["name"] }
    check(sent.filter { $0 == "pin" }.count == 2 && sent.contains("edit"), "the Mac's pin and edit: \(sent)")
}

await test("card: a work block's card shows it pinned, locked or let go at once, open (12 Dec)") {
    // Lock here on a card left it saying "Lock here": the card showed the block as it opened
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let block = s.plan.blocks.first { !$0.isFixed && $0.pinned == nil }!
    let locked = Phone.apply(.pinned(itemId: block.itemId, how: "locked"), to: s, local: -1)
    check(locked.live(block).pinned == "locked", "locked")
    check(Phone.apply(.pinned(itemId: block.itemId, how: "preferred"), to: s, local: -1).live(block).pinned == "preferred", "pinned")
    check(Phone.apply(.pinned(itemId: block.itemId, how: nil), to: locked, local: -1).live(block).pinned == nil, "let go")
    // Lock here on one block locks that one, as the Mac's pin does; the item's other blocks stay as they are
    var two = s
    var other = block
    other.key = "T\(block.itemId)@2026-10-21T09:00"
    other.start = "2026-10-21T09:00"
    other.end = "2026-10-21T10:00"
    two.plan.blocks.append(other)
    let one = Phone.apply(.pinned(itemId: block.itemId, how: "locked", key: block.key), to: two, local: -1)
    check(one.live(block).pinned == "locked" && one.live(other).pinned == nil, "that block alone")
    let all = Phone.apply(.pinned(itemId: block.itemId, how: nil), to: one, local: -1)
    check(all.live(block).pinned == nil && all.live(other).pinned == nil, "let go: all of it")
    let (phone, zone) = await linked()
    let first = phone.shown!.plan.blocks.first { !$0.isFixed && $0.pinned == nil }!
    await phone.lock(first)
    check(phone.shown!.plan.blocks.filter { $0.itemId == first.itemId && $0.key != first.key }.allSatisfy { $0.pinned == nil },
          "the phone shows that block alone locked")
    check(zone.commands.count == 1, "one pin")
    var gone = s
    gone.plan.blocks.removeAll { $0.key == block.key }
    check(gone.live(block) == block, "no longer planned: as it opened")
    // planned again around its time: a pinned block grew, starting earlier, so its key changed (Lock here then sent
    // the block as it opened, and the card stayed "Lock here")
    var grown = s
    grown.plan.blocks = grown.plan.blocks.map { b in
        guard b.key == block.key else { return b }
        var g = b
        g.start = Repeat.later(b.start, by: -60)
        g.key = "T\(b.itemId)@\(g.start)"
        g.pinned = "preferred"
        return g
    }
    check(grown.live(block).start == Repeat.later(block.start, by: -60) && grown.live(block).pinned == "preferred",
          "followed to its new start")
    var elsewhere = gone
    var far = block
    far.key = "T\(block.itemId)@2026-12-01T09:00"
    far.start = "2026-12-01T09:00"
    far.end = "2026-12-01T10:00"
    elsewhere.plan.blocks.append(far)
    check(elsewhere.live(block) == block, "another time of its task: not this one")
    let event = s.day(s.plan.fixed.first!.start.map { String($0.prefix(10)) } ?? "").first { $0.isFixed }
    if let event { check(s.live(event) == event, "an event's card reads its event") }
}

await test("phone: a block moved here stays moved until a snapshot whose plan has it, never jumping back (12 Dec)") {
    // a snapshot saved after the Mac's answer, its plan not yet made again, had the block back where it was
    let (phone, zone) = await linked()
    let block = phone.shown!.plan.blocks.first { !$0.isFixed }!
    let before = fixture["generation"] as! Int
    await phone.move(block, to: "2026-10-20T08:00", "2026-10-20T09:00")
    let moved = { phone.shown!.plan.blocks.contains { $0.itemId == block.itemId && $0.start == "2026-10-20T08:00" } }
    check(moved(), "at once")
    zone.macAnswers(zone.commands[0], ok: true, message: "Pinned", id: 9, generation: before + 1)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:01"; $0["generation"] = before })  // its plan the one before
    await phone.refresh()
    check(moved(), "a snapshot whose plan hasn't seen it: still where it was put")
    // the Mac's quick placement while it plans again says the newest generation, but isn't its plan (13 Dec: a lock
    // made here showed, then vanished until the plan came)
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:01"; $0["generation"] = before + 1; $0["provisional"] = true })
    await phone.refresh()
    check(moved() && phone.sent.count == 1, "the quick placement meanwhile: still where it was put, still the phone's")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:02"; $0["generation"] = before + 1 })
    await phone.refresh()
    check(phone.sent.isEmpty, "a plan that has it: the Mac's from here on")
    // a to-do added: the next snapshot has it, as it is (kept, it would show twice)
    await phone.add("Buy milk")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added", id: 10, generation: before + 2)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:03"; $0["generation"] = before + 1 })
    await phone.refresh()
    check(phone.sent.isEmpty, "added: in the next snapshot")
    // an answer with no generation (the Mac before 12 Dec, or a change that didn't touch the plan): as before
    await phone.pin(phone.shown!.plan.blocks.first { !$0.isFixed }!, here: true)
    zone.macAnswers(zone.commands[0], ok: true, message: "Pinned", id: 11)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:04"; $0["generation"] = before })
    await phone.refresh()
    check(phone.sent.isEmpty, "no generation: in the next snapshot")
}

await test("phone: a change kept for the plan's sake never undoes a later one: done, then open again (12 Dec)") {
    // the to-do card's Open again went back to done: Done, kept until the plan had it, was made again over a snapshot
    // that had the to-do open
    atFixture()
    defer { Clock.hold(nil) }
    let (phone, zone) = await linked()
    let before = fixture["generation"] as! Int
    let block = phone.shown!.plan.blocks.first { !$0.isFixed && $0.itemId > 0 }!
    let id = block.itemId
    await phone.done(id)
    zone.macAnswers(zone.commands[0], ok: true, message: "Done", id: 20, generation: before + 1)
    await phone.refresh()
    let finished = changed { s in  // the Mac's next snapshot: the to-do done, its plan the one before
        s["made"] = "2026-10-19T09:01"
        s["todos"] = (s["todos"] as! [[String: Any]]).filter { ($0["id"] as? Int) != id }
    }
    zone.macSaves(finished)
    await phone.refresh()
    check(!phone.shown!.plan.blocks.contains { $0.itemId == id }, "its blocks gone, though its plan is the one before")
    await phone.reopen(id)
    zone.macAnswers(zone.commands.first { $0.fields["name"] == "reopen" }!, ok: true, message: "Opened", id: 21)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:02" })  // open again; its plan still the one before
    await phone.refresh()
    check(phone.shown!.todos.contains { $0.id == id }, "open again: the snapshot's list, not Done made again over it")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:03"; $0["generation"] = before + 1 })
    await phone.refresh()
    check(phone.sent.isEmpty && phone.shown!.todos.contains { $0.id == id }, "a plan that has both: the Mac's")
}

/// What's kept, in memory: a launch after another, as the phone's file would hold it.
final class MemoryKeep: PhoneKeep {
    var kept: Kept?
    func load() -> Kept? { kept }
    func save(_ kept: Kept) { self.kept = kept }
}

/// A zone that answers slowly: two rounds at once overlap, as a push's and the timed one do.
final class SlowZone: RecordStore {
    let zone: MemoryZone
    var saves = 0  // every save asked for, the same one twice too
    var takes: [UInt64] = []  // how long each of the next saves takes, ms; then 20
    var late = false  // its answer on the way for a while: what's saved meanwhile isn't in it
    var reading: UInt64 = 30  // ms
    init(_ zone: MemoryZone) { self.zone = zone }
    func save(_ record: LinkRecord) async throws {
        saves += 1
        try await Task.sleep(nanoseconds: (takes.isEmpty ? 20 : takes.removeFirst()) * 1_000_000)
        try await zone.save(record)
    }
    func delete(_ name: String) async throws { try await zone.delete(name) }
    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        let early = late ? try await zone.changes(since: token) : nil
        try await Task.sleep(nanoseconds: reading * 1_000_000)
        if let early { return early }
        return try await zone.changes(since: token)
    }
}

await test("phone: what's kept shows on the next launch, offline too, and what wasn't sent goes then (13 Dec)") {
    // the review: offline, a launch showed "Looking for Friday" forever, and a change made offline was lost on close
    let keep = MemoryKeep()
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let first = Phone(store: zone, keep: keep)
    await first.refresh()
    let block = first.shown!.plan.blocks.first { !$0.isFixed }!
    zone.offline = true
    atFixture()
    defer { Clock.hold(nil) }
    await first.done(block.itemId)
    check(first.unsent != nil && first.sent.count == 1 && !first.sent[0].saved, "offline: kept, not sent")
    let again = Phone(store: zone, keep: keep)  // iOS closed the app; it opens offline
    check(again.shown != nil && again.shown!.plan.blocks.contains { $0.itemId == block.itemId } == false,
          "the plan at once, with the change on it")
    check(again.sent.count == 1 && !again.sent[0].saved, "the change still to send")
    zone.offline = false
    await again.refresh()
    check(zone.commands.count == 1 && again.sent[0].saved && again.unsent == nil, "back online: sent once")
    let third = Phone(store: zone, keep: keep)
    await third.refresh()
    check(zone.commands.count == 1, "never sent twice")
}

await test("phone: a token iCloud refuses is dropped and the zone read from its start (15 Dec)") {
    // the user: "my friday app can't connect to my macbook anymore": "Can't reach iCloud" every round while the Mac
    // linked fine, most likely the token kept by the Xcode build (iCloud's Development side), refused on the
    // Production side once TestFlight's build replaced it
    let keep = MemoryKeep()
    keep.kept = Kept(snapshot: nil, token: "development-7", sent: [], counter: 0)
    let zone = MemoryZone()
    zone.refusing = ["development-7"]
    zone.macSaves(fixture)
    let phone = Phone(store: zone, keep: keep)
    await phone.refresh()
    check(phone.reachable && phone.failed == nil, "reachable: \(phone.failed ?? "")")
    check(phone.shown != nil, "the Mac's plan shows")
    check(zone.asked == ["development-7", nil], "the kept token, then the zone's start: \(zone.asked)")
    check(keep.kept?.token == String(zone.change), "the new token kept: \(String(describing: keep.kept?.token))")
    zone.asked = []
    await phone.refresh()
    check(zone.asked == [String(zone.change)], "then on from there: \(zone.asked)")
}

await test("phone: out of reach is no refused token: asked again from the same place, not from the start") {
    let (phone, zone) = await linked()
    let token = String(zone.change)
    zone.offline = true
    await phone.refresh()
    zone.offline = false
    zone.asked = []
    await phone.refresh()
    check(zone.asked == [token] && phone.reachable, "back online, on from the token: \(zone.asked)")
}

await test("link zone: a token refused reads from the start once; a start refused too says so") {
    let zone = MemoryZone()
    zone.macSaves(fixture)
    zone.refusing = ["5"]
    let found = try await zone.changes(after: "5")
    check(found.records.map(\.name) == ["snapshot/mac-1"] && zone.asked == ["5", nil], "from the start: \(zone.asked)")
    zone.offline = true
    var said: Error?
    do { _ = try await zone.changes(after: "5") } catch { said = error }
    check(said is URLError, "offline: said, as it is: \(String(describing: said))")
    zone.offline = false
    zone.asked = []
    do { _ = try await zone.changes(after: nil) } catch { check(false, "a start isn't refused here") }
    check(zone.asked == [nil], "no token: asked once")
}

await test("phone: two rounds at once never crash, and the zone's read never goes back (13 Dec)") {
    // the review: a push's round beside the timed one changed `sent` under the other: "Index out of range"
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let slow = SlowZone(zone)
    let phone = Phone(store: slow)
    await phone.refresh()
    zone.offline = true
    for n in 0..<3 { await phone.add("Task \(n)") }  // waiting to be sent
    zone.offline = false
    slow.saves = 0
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:05" })
    async let a: Void = phone.refresh()
    async let b: Void = phone.refresh()
    async let c: Void = phone.refresh()
    _ = await (a, b, c)
    check(zone.commands.count == 3 && phone.sent.allSatisfy(\.saved) && slow.saves == 3,
          "each sent once, by one round: \(slow.saves) saves")
}

await test("phone: a snapshot made after the Mac's clock went back is the newer one (13 Dec)") {
    // the review: compared as local times, a snapshot made at 11:05 in Los Angeles after one at 2pm in New York was
    // taken for an older one, and the phone kept the old plan for three hours
    let zone = MemoryZone()
    zone.macSaves(changed { $0["made"] = "2026-10-19T14:00"; $0["timezone"] = "America/New_York" })
    let phone = Phone(store: zone)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-10-19T11:05"; $0["timezone"] = "America/Los_Angeles" })  // 2:05pm in NY
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T11:05", "the later one, by the moment: \(phone.shown?.made ?? "")")
    zone.macSaves(changed { $0["made"] = "2026-10-19T13:00"; $0["timezone"] = "America/New_York" }, mac: "mac-2")
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T11:05", "another Mac's older one: not shown")
}

await test("phone: answers read are taken out of the zone; a change undone shows so at once (13 Dec)") {
    // the review: every launch read every answer ever made; Undo changed nothing until the Mac's next snapshot
    atFixture()
    defer { Clock.hold(nil) }
    let (phone, zone) = await linked()
    let block = phone.shown!.plan.blocks.first { !$0.isFixed }!
    await phone.done(block.itemId)
    zone.macAnswers(zone.commands[0], ok: true, message: "Done", id: 77)
    await phone.refresh()
    check(!zone.records.keys.contains { $0.hasPrefix("result/") }, "the answer, read, is gone")
    check(!phone.shown!.plan.blocks.contains { $0.itemId == block.itemId } && phone.said?.undo == 77, "done, with Undo")
    await phone.undo(phone.said!)
    check(phone.shown!.plan.blocks.contains { $0.itemId == block.itemId }, "undone: back at once")
    check(zone.commands.contains { $0.fields["name"] == "undo" && input($0)["command_id"] as? Int == 77 }, "the Mac's undo")
}

await test("phone: a newer Mac or a plan it can't read is said, never \"Friday lives on your Mac\" (13 Dec)") {
    let zone = MemoryZone()
    zone.macSaves(changed { $0["version"] = Snapshot.version + 1 })
    let phone = Phone(store: zone)
    await phone.refresh()
    check(phone.newerMac && phone.shown == nil, "newer: said")
    let other = MemoryZone()
    other.records["snapshot/mac-1"] = (LinkRecord(type: "Snapshot", name: "snapshot/mac-1",
                                                  fields: ["version": "1", "made": "x", "mac": "mac-1",
                                                           "body": LinkZone.packed(Data("{\"plan\": 3}".utf8))!]), 1)
    other.change = 1
    let cant = Phone(store: other)
    await cant.refresh()
    check(cant.unreadable && cant.shown == nil, "unreadable: said")
}

await test("events: a timed event over midnight or over days shows on each day it covers, and not the one it ends at (13 Dec)") {
    // the review: an overnight shift, a conference over three days, showed on its first day alone
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.plan.fixed.append(Snapshot.Event(id: 71, title: "Night shift", start: "2026-10-19T22:00", end: "2026-10-20T07:00"))
    s.plan.fixed.append(Snapshot.Event(id: 72, title: "Conference", start: "2026-10-20T09:00", end: "2026-10-22T17:00"))
    s.plan.fixed.append(Snapshot.Event(id: 73, title: "Late call", start: "2026-10-19T23:00", end: "2026-10-20T04:00"))
    s.plan.fixed.append(Snapshot.Event(id: 74, title: "Evening", start: "2026-10-19T20:00", end: "2026-10-20T00:00"))
    let on = { (d: String) in s.day(d).filter { $0.isFixed && $0.itemId >= 71 }.map(\.title) }
    check(on("2026-10-19") == ["Evening", "Night shift", "Late call"], "its first night: \(on("2026-10-19"))")
    // days run midnight to midnight, as on the Mac (17 Dec): the late call's small hours are Tuesday's; one ending at
    // midnight isn't
    check(on("2026-10-20") == ["Night shift", "Late call", "Conference"], "the morning after: \(on("2026-10-20"))")
    check(on("2026-10-21") == ["Conference"] && on("2026-10-22") == ["Conference"], "each day of it")
    check(on("2026-10-23").isEmpty, "not after")
    // laid out on each day as the hours it covers there
    let tuesday = Day.layout(s.day("2026-10-21").filter { $0.itemId == 72 }, on: "2026-10-21")
    check(tuesday.count == 1 && tuesday[0].top == 0 && tuesday[0].length == 1440, "a whole day of it: \(tuesday)")
}

await test("events: the 2-day view's all-day row lists one over both days once (13 Dec)") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.plan.fixed.append(Snapshot.Event(id: 70, title: "Fall break", start: "2026-10-19T00:00", end: "2026-10-21T00:00"))
    s.plan.fixed.append(Snapshot.Event(id: 74, title: "Holiday", start: "2026-10-20T00:00", end: "2026-10-21T00:00"))
    let both = s.allDay(["2026-10-19", "2026-10-20"])
    check(both.map(\.title) == ["Fall break", "Holiday"] && Set(both.map(\.id)).count == both.count, "\(both.map(\.title))")
}

await test("events: an event's card reads it as it is now, edited; a repeat past Friday's weeks is its event (13 Dec)") {
    // the review: renamed and moved, its card kept the old; a calendar's repeat past what was read opened as work,
    // with a Delete the Mac refused
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let lab = s.day("2026-10-19").first { $0.isFixed && $0.title == "Chem lab" }!
    let i = s.plan.fixed.firstIndex { $0.id == lab.itemId }!
    s.plan.fixed[i].title = "Chemistry lab"
    s.plan.fixed[i].start = "2026-10-19T14:00"
    s.plan.fixed[i].end = "2026-10-19T16:00"
    let now = s.live(lab)
    check(now.title == "Chemistry lab" && now.start == "2026-10-19T14:00" && now.isFixed, "as it is: \(now.title) \(now.start)")
    check(s.event(of: lab)?.title == "Chemistry lab", "its event")
    s.plan.fixed.remove(at: i)
    check(s.live(lab) == lab, "gone: as it opened")
    let rule = Repeat.Rule(freq: "WEEKLY", interval: 1, byDay: ["TU"], byMonthDay: [], byMonth: [], until: nil, wkst: "MO")
    s.repeats = [Repeat(title: "Climbing Club", calendar: "Personal", calendarColor: "orange", start: "2026-09-01T19:00",
                        minutes: 120, after: "2027-12-01T00:00", rule: rule)]
    let club = s.day("2036-03-04").first { $0.title == "Climbing Club" }!
    check(s.event(of: club)?.ahead == true && s.event(of: club)?.calendar == "Personal", "a repeat: its event, ahead")
    check(s.live(club).title == "Climbing Club", "its card: itself")
}

await test("meals: each started or skipped on the phone has an id of its own, so a second one shows (13 Dec)") {
    // the review: each was -1, and the second meal eaten before the Mac answered drew nothing
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let day = "2026-10-19"
    s.meals = Snapshot.Meals(on: true, eating: nil, days: [.init(date: day, meals: [])])
    s = Phone.apply(.mealStarted(kind: "breakfast", at: "\(day)T08:00"), to: s, local: -1)
    s = Phone.apply(.mealEnded(at: "\(day)T08:20"), to: s, local: -2)
    s = Phone.apply(.mealSkipped(kind: "lunch", day: day), to: s, local: -3)
    s = Phone.apply(.mealStarted(kind: "snack", at: "\(day)T09:00"), to: s, local: -4)
    let meals = s.eaten(now: "\(day)T09:30")
    check(meals.map(\.title) == ["Breakfast", "Snack"], "both: \(meals.map(\.title))")
    let listed = (s.meals?.days ?? []).flatMap { $0.meals ?? [] }.map(\.id)
    check(Set(listed).count == listed.count && listed.count == 2, "an id each: \(listed)")
}

await test("calendar: what's selected or dragged is the block that was held, not whatever a new plan gives its key (13 Dec)") {
    // the Mac's plan passed through "Pinned 4:45–7:15pm"; held there, the final plan gave its key (item@4:45pm) to an
    // unpinned 4:45–6pm block, the selection went with the key, and the phone pinned and locked the wrong one
    let held = Snapshot.Block(key: "T7@2026-11-12T16:45", itemId: 7, title: "Seminar paper", start: "2026-11-12T16:45",
                              end: "2026-11-12T19:15")
    var after = held
    after.end = "2026-11-12T18:00"
    check(Day.same(held, held) && !Day.same(held, after), "the same key at another length: another block")
    var other = held
    other.key = "T7@2026-11-12T18:15"
    check(!Day.same(held, other), "another key")
    let moved = Day.retimed(held, "2026-11-12T17:15", "2026-11-12T19:15")
    check(moved.key == "T7@2026-11-12T17:15" && moved.start == "2026-11-12T17:15" && moved.end == "2026-11-12T19:15",
          "an edge dragged: the same block at its new time, its key its new start: \(moved.key)")
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.plan.blocks = [held]
    let shown = Phone.apply(.moved(key: held.key, itemId: 7, start: "2026-11-12T17:15", end: "2026-11-12T19:15",
                                   how: "preferred"), to: s, local: -1).plan.blocks[0]
    check(shown.key == moved.key && shown.start == moved.start, "as the phone shows it till the Mac's plan has it")
}

await test("calendar: a hold counts only on the block under the finger (13 Dec)") {
    // a block the Mac's new plan put in as a hold began took it, and the wrong block was pinned and locked
    let size = CGSize(width: 120, height: 60)
    check(Day.holds(size, at: CGPoint(x: 10, y: 5)) && Day.holds(size, at: CGPoint(x: 120, y: 60)), "on it, its edges too")
    check(!Day.holds(size, at: CGPoint(x: 10, y: -1)) && !Day.holds(size, at: CGPoint(x: 10, y: 140)), "above or below")
    check(!Day.holds(size, at: CGPoint(x: -3, y: 5)) && !Day.holds(size, at: CGPoint(x: 121, y: 5)), "beside it")
}

await test("phone: a round with nothing new redraws nothing (12 Dec: scrolling \"not smooth\")") {
    // each round set reachable and looked again, so every screen drew itself again every 20 s (a third of a second
    // in the sample), mid-scroll too
    let (phone, zone) = await linked()
    var redrawn = 0
    let watching = phone.objectWillChange.sink { _ in redrawn += 1 }
    for _ in 0..<3 { await phone.refresh() }
    check(redrawn == 0, "nothing new, nothing redrawn: \(redrawn)")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:05" })
    await phone.refresh()
    check(redrawn > 0, "a new snapshot: drawn")
    zone.offline = true
    redrawn = 0
    await phone.refresh()
    let once = redrawn
    await phone.refresh()
    check(once > 0 && redrawn == once && !phone.reachable && phone.failed != nil, "out of reach: said once, \(redrawn)")
    watching.cancel()
}

await test("day: only a meant swipe across turns the day (13 Dec: \"switches the day that i'm looking at\")") {
    check(Day.swiped(across: -90, down: 12) == 1 && Day.swiped(across: 90, down: -12) == -1, "across: next, before")
    check(Day.swiped(across: -42, down: 14) == nil, "a thumb's nudge: no")
    check(Day.swiped(across: -61, down: -40) == nil && Day.swiped(across: 80, down: 41) == nil, "a diagonal: a scroll, not a swipe")
    check(Day.swiped(across: -61, down: 30) == 1, "twice as far across as down: a swipe")
    check(Day.swiped(across: -30, down: 4, heading: -200) == 1, "a quick flick across")
    check(Day.swiped(across: -30, down: 4, heading: -100) == nil && Day.swiped(across: -20, down: 2, heading: -300) == nil,
          "a flick too short, or a twitch")
    check(Day.swiped(across: -30, down: 4, heading: 200) == nil, "a flick that turned back")
    check(Day.swiped(across: 4, down: -300) == nil, "a scroll")
}

await test("sample week: Alex's Thursday at 2pm, every change answered at once and kept on this phone (12 Dec)") {
    // for App Review and anyone without a Mac: "See a sample week" on the no-Mac screen
    let json = try Data(contentsOf: URL(fileURLWithPath: "Resources/SampleWeek.json"))
    let store = SampleStore(json: json)!
    check(store.made.hasPrefix("2026-11-12T1") && store.timezone == "America/New_York", "its moment: \(store.made)")
    let at = Words.date("2026-11-12T13:00", in: "America/New_York")!
    check(abs(store.shift(from: at) - Double(Words.minutes(from: "2026-11-12T13:00", to: store.made)!)) < 1,
          "the clock moved to it")
    for seconds in [0.0, 1, 29, 31, 59] {  // never in the minute before it was made (13 Dec: "1:58pm" under "2:00")
        let real = at.addingTimeInterval(seconds)
        let moved = real.addingTimeInterval(store.shift(from: real) * 60)
        let made = Words.date(store.made, in: store.timezone)!
        check(moved >= made && moved < made.addingTimeInterval(60), "\(seconds)s past the minute: \(moved) for \(made)")
    }
    let phone = Phone(store: store, sample: true)
    await phone.refresh()
    let s = phone.shown!
    check(s.today == "2026-11-12" && s.timer?.title == "Math homework 9" && s.plan.blocks.count > 20,
          "Alex's week, timing since 1:30pm: \(s.plan.blocks.count) blocks")
    check(s.mealsSleepTab != nil && !s.day("2026-11-12").isEmpty, "every tab has something")
    let week = (12...18).map { "2026-11-\($0)" }
    let drawn = week.map { s.day($0, showing: Showing(), now: "2026-11-12T14:00").count }
    check(drawn.allSatisfy { $0 > 0 }, "every day of its week drawn: \(drawn)")
    let work = s.plan.blocks.first { !$0.isFixed && $0.end > "2026-11-12T14:00" && $0.look == nil }!
    await phone.move(work, to: "2026-11-13T08:00", "2026-11-13T09:00")
    await phone.refresh()
    check(phone.said?.message.hasPrefix("Pinned \(work.title): 8") == true && phone.said?.undo == nil,
          "answered at once, the Mac's words, no Undo: \(phone.said?.message ?? "nothing")")
    for _ in 0..<3 { await phone.refresh() }
    check(phone.shown!.plan.blocks.contains { $0.itemId == work.itemId && $0.start == "2026-11-13T08:00" },
          "kept where it was put")
    await phone.add("Call Sam 15m")
    await phone.refresh()
    check(phone.said?.message == "Added" && phone.shown!.todos.contains { $0.title == "Call Sam 15m" },
          "a to-do added stays")
    check(phone.sendingWords.long == "Kept on this phone (a sample)", "never 'Sending to your Mac'")
    check(Phone(store: store).sendingWords.long == "Sending to your Mac", "a real one says it is")
    // opened and left: the clock on the sample's moment, then back
    let samples = SampleSwitch()
    samples.open(SampleStore(json: json))
    check(samples.phone?.sample == true && abs(Clock.shift - store.shift()) < 2, "open: its own phone, its clock")
    check(Clock.borrowed, "your own widgets and live timer wait meanwhile (23 Dec, the audit)")
    samples.close()
    check(samples.phone == nil && Clock.shift == Clock.given && !Clock.borrowed, "left: as before")
    samples.open(nil)
    check(samples.phone == nil && Clock.shift == Clock.given, "no sample in the app: nothing opens")
}

await test("phone: a pin's toast in the Mac's words, never its log's times (12 Dec)") {
    // the phone showed "Pinned Seminar paper 2026-11-12T18:15–21:15 (preferred)": the Mac's message for its log
    let raw = "Pinned Essay 2026-10-20T08:00–09:00 (preferred)"
    let said = { (act: (Phone) async -> Void) async -> String? in
        let (phone, zone) = await linked()
        await act(phone)
        zone.macAnswers(zone.commands[0], ok: true, message: raw, id: 7)
        await phone.refresh()
        return phone.said?.message
    }
    let work = { (p: Phone) in p.shown!.plan.blocks.first { !$0.isFixed }! }
    let title = await { let (p, _) = await linked(); return work(p).title }()
    check(await said { await $0.move(work($0), to: "2026-10-20T08:00", "2026-10-20T09:15") } == "Pinned \(title): 8–9:15am",
          "moved: where to")
    check(await said { await $0.pin(work($0), here: true) } == "Pinned \(title)", "Pin here")
    check(await said { await $0.pin(work($0), here: false) } == "Friday decides \(title) again", "Unpin")
    check(await said { await $0.lock(work($0)) } == "Locked \(title)", "Lock here")
    let retimed = await said { p in
        let e = p.shown!.plan.fixed.first!
        await p.retime(e.id, title: e.title, to: "2026-10-20T15:00", "2026-10-20T16:30")
    }
    check(retimed?.hasSuffix(": 3–4:30pm") == true, "an event's new time, as the Mac's drag says it: \(retimed ?? "")")
    let edited = await said { p in
        let e = p.shown!.plan.fixed.first!
        await p.editEvent(e, title: e.title, start: e.start ?? "", end: e.end ?? "", location: "Baker 204", notes: "")
    }
    check(edited == "Saved", "edited: the Mac's Saved")
    check(await said { await $0.add("Buy milk") } == raw, "the rest: the Mac's message, as before")
    let (phone, zone) = await linked()
    await phone.move(work(phone), to: "2026-10-20T08:00", "2026-10-20T09:00")
    zone.macAnswers(zone.commands[0], ok: false, message: "That can't be pinned: it's an event at a set time, or it's done")
    await phone.refresh()
    check(phone.said?.message.hasPrefix("That can't be pinned") == true, "refused: the Mac's reason, never ours")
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
    check(Day.section(of: t(1, "2026-10-20T04:00"), next: nil, today: today) == "Today"
          && Day.section(of: t(1, "2026-10-26T04:00"), next: nil, today: today) == "This week"
          && Day.section(of: t(1, nil), next: "2026-10-20T04:00", today: today) == "This week", "due at the end of today, of the week (24 Dec, the audit)")
    check(Day.section(of: t(1, "2026-10-20T06:00"), next: nil, today: today, words: Words(dayStart: "06:00")) == "Today", "by your own day start")
    check(Day.section(of: t(1, nil), next: nil, today: today) == "Someday", "no due, no block")
    // 24 Dec, the audit: a window ending as your day starts is the day before's, as its words say ("Mon, end of day")
    check(Day.section(of: t(1, "2026-10-20T04:00"), next: nil, today: today) == "Today", "due as tomorrow starts")
    check(Day.section(of: t(1, "2026-10-26T04:00"), next: nil, today: today) == "This week", "the end of the sixth day on")
    check(Day.section(of: t(1, "2026-10-20T06:00"), next: nil, today: today, words: Words(dayStart: "06:00")) == "Today", "your own day start")
    check(Words().dueDay("2026-11-01T04:00") == "2026-10-31" && Words().dueDay("2026-11-01T03:59") == "2026-11-01", "that minute only")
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
    let byWhen = ListView(sameAsMac: false, group: "When")
    let now = "\(today)T09:00"
    let sections = s.todoGroups(byWhen, today: today, now: now)
    check(sections.first?.name == "" && sections.first?.todos.map(\.title) == ["Buy milk"], "just added, first")
    check(sections.dropFirst().map(\.name) == ["Today", "This week"], "\(sections.map(\.name))")
    check(s.todoGroups(byWhen, today: today, now: now, query: "bank").flatMap(\.todos).map(\.title) == ["Call the bank"], "found")
    check(s.todoGroups(byWhen, today: today, now: now, query: "zzz").isEmpty, "nothing found: no sections")
    check(s.todoGroups(ListView(sameAsMac: false, group: "Kind"), today: today, now: now, query: "milk").first?.name == "",
          "just added, first, however it's grouped")
}

await test("words: the month over the calendar, and a day named in full") {
    check(Words.monthTitle("2026-11-12", today: "2026-11-12") == "November", "this year: the month")
    check(Words.monthTitle("2027-01-02", today: "2026-12-30") == "January 2027", "another year: with it")
    check(Words.longDay("2026-11-12") == "Thursday, Nov 12", Words.longDay("2026-11-12"))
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
    check(EventDraft.on("2026-11-12", now: "2026-11-12T22:40").end == "2026-11-13T00:00", "11pm runs to midnight")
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

await test("an event's alert (21 Dec): in the Mac's words, its choices, a new one's, and an all-day one's") {
    let w = Words()
    check(w.alert(nil, allDay: false) == "None", "none")
    check(w.alert(0, allDay: false) == "At its start", "at its start")
    check(w.alert(10, allDay: false) == "10 minutes before", "10 minutes")
    check(w.alert(1, allDay: false) == "1 minute before", "one minute")
    check(w.alert(90, allDay: false) == "1 hour 30 minutes before", "an hour and a half")
    check(w.alert(2880, allDay: false) == "2 days before", "two days")
    check(w.alert(10080, allDay: false) == "1 week before", "a week")
    check(w.alert(900, allDay: true) == "The day before at 9am", "all day: the day before at 9am")
    check(w.alert(2340, allDay: true) == "2 days before at 9am", "two days before at 9am")
    check(w.alert(0, allDay: true) == "On the day at 12am", "at its midnight")
    check(EventDraft.alertChoices(10, allDay: false) == [nil, 0, 5, 10, 15, 30, 60, 120, 1440, 2880, 10080], "as Calendar's")
    check(EventDraft.alertChoices(45, allDay: false).contains(45), "a calendar's own among them")
    check(EventDraft.alertChoices(900, allDay: true) == [nil, 900, 2340, 3780, 9540], "an all-day one's")

    var draft = EventDraft.on("2026-11-12", now: "2026-11-12T14:20")
    check(draft.alert == 10, "a new one: 10 minutes before")
    draft.setAllDay(true)
    check(draft.alert == 900, "made all day: the day before at 9am")
    draft.setAllDay(false)
    check(draft.alert == 10, "and back")
    draft.alert = 30
    draft.setAllDay(true)
    check(draft.alert == 30, "one you chose stays")
    // 24 Dec, the audit: a calendar's own at 9am on the day, all day switched off, was one 9 hours after it starts
    draft.alert = -540
    draft.setAllDay(false)
    check(draft.alert == 10, "on the day, made timed: 10 minutes before: \(String(describing: draft.alert))")
    var morning = EventDraft(allDay: true, start: "2026-11-12T00:00", end: "2026-11-13T00:00", alert: -540)
    morning.setAllDay(true)
    check(morning.alert == -540, "still all day: its own")

    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    check(s.alerts == true, "this Mac keeps alerts")
    let lab = s.plan.fixed.first { $0.title == "Chem lab" }!
    check(lab.alertMin == 10, "an event's, from the Mac")
    check(EventDraft.of(lab, in: s).alert == 10, "opened: its alert")
}

await test("phone: an event's alert is sent with a new one, and when changed, shown at once") {
    let (phone, zone) = await linked()
    var draft = EventDraft(start: "2026-10-19T17:00", end: "2026-10-19T18:00")
    draft.title = "Study group"
    draft.alert = nil
    await phone.addEvent(draft)
    check(input(zone.commands[0]).keys.contains("alert_min") && input(zone.commands[0])["alert_min"] is NSNull,
          "a new one's, none said: \(input(zone.commands[0]))")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added", id: 51)
    await phone.refresh()

    let (p, z) = await linked()
    let lab = p.shown!.plan.fixed.first { $0.title == "Chem lab" }!
    await p.editEvent(lab, title: lab.title, start: lab.start ?? "", end: lab.end ?? "", location: lab.location ?? "",
                      notes: "Goggles", alert: lab.alertMin)
    check(!input(z.commands[0]).keys.contains("alert_min"), "untouched: not sent")
    z.macAnswers(z.commands[0], ok: true, message: "Saved", id: 52)
    await p.refresh()
    await p.editEvent(lab, title: lab.title, start: lab.start ?? "", end: lab.end ?? "", location: lab.location ?? "",
                      notes: "Goggles", alert: 30)
    check(input(z.commands.last!)["alert_min"] as? Int == 30, "changed: sent")
    check(p.shown!.plan.fixed.first { $0.id == lab.id }?.alertMin == 30, "shown at once")
    z.macAnswers(z.commands.last!, ok: true, message: "Saved", id: 53)
    await p.refresh()
    await p.editEvent(lab, title: lab.title, start: lab.start ?? "", end: lab.end ?? "", location: lab.location ?? "",
                      notes: "Goggles", alert: nil)
    check(input(z.commands.last!)["alert_min"] is NSNull, "none: sent as none")
}

await test("phone: a Mac that doesn't keep alerts is sent none (it would refuse one it doesn't know)") {
    let zone = MemoryZone()
    zone.macSaves(changed { $0.removeValue(forKey: "alerts") })
    let phone = Phone(store: zone)
    await phone.refresh()
    check(phone.shown?.alerts != true, "an older Mac's snapshot doesn't say")
    var draft = EventDraft(start: "2026-10-19T17:00", end: "2026-10-19T18:00")
    draft.title = "Study group"
    await phone.addEvent(draft)
    check(!input(zone.commands[0]).keys.contains("alert_min"), "a new one: none sent")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added", id: 51)
    await phone.refresh()
    let lab = phone.shown!.plan.fixed.first { $0.title == "Chem lab" }!
    await phone.editEvent(lab, title: lab.title, start: lab.start ?? "", end: lab.end ?? "", location: "", notes: "x",
                          alert: 30)
    check(!input(zone.commands.last!).keys.contains("alert_min"), "an edit: none sent")
}

await test("telling (21 Dec): the Inbox's new things once, and nothing on a first look or with the switch off") {
    let w = { (keys: [String]) in keys.map { Telling.Waiting(key: $0, title: "About \($0)") } }
    let on = { (keys: [String]) in Telling.Said(inbox: true, events: [], waiting: w(keys)) }
    var (tell, seen) = Telling.inbox(on(["decision:late", "suggestion:4"]), seen: nil)
    check(tell.isEmpty && seen == ["decision:late", "suggestion:4"], "a first look: what's there isn't new")
    (tell, seen) = Telling.inbox(on(["decision:late", "suggestion:4", "suggestion:9"]), seen: seen)
    check(tell.map(\.key) == ["suggestion:9"], "a new one, told")
    (tell, seen) = Telling.inbox(on(["decision:late", "suggestion:4", "suggestion:9"]), seen: seen)
    check(tell.isEmpty, "told already: not again")
    (tell, seen) = Telling.inbox(on(["decision:late"]), seen: seen)
    check(tell.isEmpty && seen == ["decision:late"], "answered: forgotten")
    (tell, seen) = Telling.inbox(on(["decision:late", "suggestion:4"]), seen: seen)
    check(tell.map(\.key) == ["suggestion:4"], "back again: new again")
    let off = Telling.Said(inbox: false, events: [], waiting: w(["decision:late", "suggestion:4", "suggestion:12"]))
    (tell, seen) = Telling.inbox(off, seen: seen)
    check(tell.isEmpty && seen.contains("suggestion:12"), "switched off: seen, not told")
    (tell, _) = Telling.inbox(on(["decision:late", "suggestion:4", "suggestion:12"]), seen: seen)
    check(tell.isEmpty, "switched on again: not what came while it was off")

    check(Telling.banner(w(["suggestion:9"]))! == ("New in your Inbox", "About suggestion:9"), "one: what it is")
    check(Telling.banner(w(["a", "b", "c"]))! == ("New in your Inbox", "3 new things"), "several at once: counted")
    check(Telling.banner([]) == nil, "none: no banner")
}

await test("telling: an event's banner, and the id its alert goes by") {
    let lab = Telling.Event(id: 7, title: "Chem lab", start: "2026-10-19T13:00", at: "2026-10-19T12:50:00-04:00",
                            allDay: false, location: "Baker 200")
    check(Telling.banner(lab, clock: "12h") == ("Chem lab", "1pm · Baker 200"), "\(Telling.banner(lab, clock: "12h"))")
    check(Telling.banner(lab, clock: "24h").body == "13:00 · Baker 200", "on a 24-hour clock")
    let day = Telling.Event(id: 8, title: "Remy's Birthday", start: "2026-10-22T00:00", at: "2026-10-21T09:00:00-04:00",
                            allDay: true, location: nil)
    check(Telling.banner(day, clock: "12h") == ("Remy's Birthday", "Thu, all day"), "\(Telling.banner(day, clock: "12h"))")
    check(Telling.id(lab, clock: "12h") == "friday.event.at.7.2026-10-19T12:50:00-04:00.Chem lab.1pm · Baker 200",
          "its id: the event, its moment and its words")
    check(Telling.moment(lab) == ISO8601DateFormatter().date(from: "2026-10-19T16:50:00Z"), "the moment, as it says")
    let moved = Telling.Event(id: 7, title: "Chem lab", start: "2026-10-19T14:00", at: "2026-10-19T13:50:00-04:00",
                              allDay: false, location: nil)
    let id = { (e: Telling.Event) in Telling.id(e, clock: "12h") }
    let (remove, add) = Telling.reschedule([moved, day], clock: "12h", waiting: [id(lab), id(day), "someone.else"])
    check(remove == [id(lab)], "moved: the old one taken away, nothing not Friday's: \(remove)")
    check(add == [moved], "the new time added, the waiting one left: \(add.map(\.title))")
    // 23 Dec, the last audit: renamed, or its place changed, the alert waiting still said the old one
    var renamed = lab, elsewhere = lab
    renamed.title = "Chem lab (makeup)"
    elsewhere.location = "Baker 135"
    for (what, now) in [("renamed", renamed), ("in another room", elsewhere)] {
        let (gone, new) = Telling.reschedule([now, day], clock: "12h", waiting: [id(lab), id(day)])
        check(gone == [id(lab)] && new == [now], "\(what): the waiting alert said again: \(gone) \(new)")
    }
    let (gone, new) = Telling.reschedule([lab, day], clock: "24h", waiting: [id(lab), id(day)])
    check(gone == [id(lab)] && new == [lab], "on a 24-hour clock now: its time said so, the all-day one left")
    check(Telling.reschedule([lab], clock: "12h", waiting: ["friday.event.7.2026-10-19T12:50:00-04:00"]).remove.count == 1,
          "one waiting from before this: replaced, not told twice")
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    check(s.notifications?.inbox == true, "the snapshot says what to tell: \(String(describing: s.notifications))")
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

await test("when your Mac planned: on the calendar for a minute after the plan changes (26 Dec, the user)") {
    // "don't show the as you rmac planned all of the itme, it should show it always under the eye but only when it
    // updates for 1 minute after on the main screen"
    let start = Words.date("2026-10-19T09:00", in: "America/New_York")!
    Clock.hold(start)
    defer { Clock.hold(nil) }
    let zone = MemoryZone(), phone = Phone(store: zone)
    check(!phone.saysPlanned(at: start), "no plan yet")
    zone.macSaves(fixture)
    await phone.refresh()
    check(phone.saysPlanned(at: start), "the first one: just come")
    check(phone.saysPlanned(at: start.addingTimeInterval(59)), "for a minute")
    check(!phone.saysPlanned(at: start.addingTimeInterval(60)), "then only under the eye")

    // saved again each ten minutes though nothing changed (PhoneLink.heartbeat): no update
    let ten = start.addingTimeInterval(600)
    Clock.hold(ten)
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:10" })
    await phone.refresh()
    check(phone.snapshot?.made == "2026-10-19T09:10" && !phone.saysPlanned(at: ten), "the same plan: nothing said")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:11"; $0["badge"] = 3 })
    await phone.refresh()
    check(!phone.saysPlanned(at: ten), "something else of it changed: the plan is as it was")

    let moved: (inout [String: Any]) -> Void = {
        var plan = $0["plan"] as! [String: Any], blocks = plan["blocks"] as! [[String: Any]]
        blocks.removeLast()
        plan["blocks"] = blocks
        $0["plan"] = plan
    }
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:12"; moved(&$0) })
    await phone.refresh()
    check(phone.saysPlanned(at: ten.addingTimeInterval(59)) && !phone.saysPlanned(at: ten.addingTimeInterval(60)),
          "planned anew: a minute from then")

    // your own change draws a plan of its own meanwhile: that isn't the Mac's
    let later = ten.addingTimeInterval(300)
    Clock.hold(later)
    await phone.pin(phone.shown!.plan.blocks[0], here: true)
    check(!phone.saysPlanned(at: later), "a change made here: the Mac hasn't planned yet")

    // opened again: what's kept is no news, however lately it was planned
    let kept = MemoryKeep()
    let first = Phone(store: zone, keep: kept)
    await first.refresh()
    let again = Phone(store: zone, keep: kept)
    check(again.snapshot != nil && !again.saysPlanned(at: later), "as it was when you closed it")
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
    // the Mac's skip takes the time's own item (13 Dec, the review: the key was refused, "id Field required")
    check(sent.contains { $0.0 == "skip" && $0.1["id"] as? Int == block.itemId && $0.1["key"] == nil }, "skip: its item")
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

await test("phone: what Friday learned and a break it saw are answered here too, as the Mac's Inbox answers them (11 Dec)") {
    // the user: "i can't approve things or not in the inbox - just shows me the message"
    let learned: [String: Any] = ["key": "learned:sleep:mon,tue", "kind": "learned", "title": "Friday learned you sleep later",
                                  "detail": "", "update": "rule",
                                  "options": [["id": "rule", "label": "Update the rule", "detail": "Bed at 12:30am", "recommended": true],
                                              ["id": "learned", "label": "Keep my rule", "detail": "Bed at 11:30pm"]],
                                  "evidence": [["label": "Your rule", "text": "Bed by 11:30pm"]]]
    let suggested: [String: Any] = ["key": "break:2026-12-20:2026-12-27", "kind": "break", "title": "A break?", "detail": "",
                                    "start": "2026-12-20", "end": "2026-12-27", "name": "Winter break"]
    let zone = MemoryZone()
    zone.macSaves(changed { $0["decisions"] = [learned, suggested, suggested.merging(["key": "break:2027-01-01:2027-01-02"]) { $1 }]
                            $0["badge"] = 3 })
    let phone = Phone(store: zone)
    await phone.refresh()
    let s = phone.shown!
    let first = s.decisions[0]
    check(first.options?.map(\.label) == ["Update the rule", "Keep my rule"] && first.options?.first?.recommended == true, "its answers")
    check(first.update == "rule" && first.evidence?.first?.text == "Bed by 11:30pm", "which side, and from what")
    check((s.decisions[1].start, s.decisions[1].end, s.decisions[1].name) == ("2026-12-20", "2026-12-27", "Winter break"), "the break")
    await phone.resolve(first, option: "learned")
    await phone.takeBreak(s.decisions[1], take: true)
    await phone.takeBreak(s.decisions[2], take: false)
    check(phone.shown!.decisions.isEmpty && phone.shown!.badge == 0, "all three answered at once")
    let sent = zone.commands.map { ($0.fields["name"]!, input($0)) }
    check(sent.contains { $0.0 == "conflict_resolve" && $0.1["key"] as? String == "sleep:mon,tue" && $0.1["option"] as? String == "learned" },
          "its key without learned:, the option: \(sent)")
    let breaks = Set(sent.filter { $0.0 == "break_suggestion" }.map { "\($0.1["key"] as? String ?? "") \($0.1["take"] as? Bool ?? false)" })
    check(breaks == ["break:2026-12-20:2026-12-27 true", "break:2027-01-01:2027-01-02 false"], "taken, not (in any order): \(breaks)")
}

await test("phone: how long a to-do is, asked when it matters, is answered here too (24 Dec)") {
    let question: [String: Any] = ["key": "length:7", "kind": "length", "title": "How long is Lab 6?",
                                   "detail": "Anywhere from 2h to 7h. At 7h it isn't done by Fri, Nov 13, 5pm.",
                                   "options": [["id": "120", "label": "About 2h", "detail": ""], ["id": "420", "label": "About 7h", "detail": ""],
                                               ["id": "unsure", "label": "Not sure", "detail": ""]]]
    let zone = MemoryZone()
    zone.macSaves(changed { $0["decisions"] = [question]; $0["badge"] = 1 })
    let phone = Phone(store: zone)
    await phone.refresh()
    let asked = phone.shown!.decisions[0]
    check(asked.answers.map(\.label) == ["About 2h", "About 7h", "Not sure"], "its answers: \(asked.answers)")
    await phone.resolve(asked, option: "420")
    check(phone.shown!.decisions.isEmpty && phone.shown!.badge == 0, "answered at once")
    let sent = zone.commands.map { ($0.fields["name"]!, input($0)) }
    check(sent.contains { $0.0 == "conflict_resolve" && $0.1["key"] as? String == "length:7" && $0.1["option"] as? String == "420" },
          "its key as it is, the option: \(sent)")
    var one = question.merging(["key": "length:8"]) { $1 }  // another to-do's: one answered stays gone
    one["options"] = nil
    zone.macSaves(changed { $0["decisions"] = [one]; $0["badge"] = 1 })
    await phone.refresh()
    check(phone.shown!.decisions.first?.answers.isEmpty == true, "one sent with no answers has none to press")
}

await test("phone: a block's card does what the Mac's does, each shown at once (11 Dec)") {
    // the user: "in thea pp when i click an event it should give be basically all the options as in mac"
    let (phone, zone) = await linked()
    let essay = phone.shown!.plan.blocks.first { $0.title == "History essay" }!
    let bank = phone.shown!.plan.blocks.first { $0.title == "Call the bank" }!
    await phone.startAlongside(bank.itemId, bank.title)
    check(phone.shown!.alongside?.map(\.itemId) == [bank.itemId] && phone.shown!.timer?.itemId == essay.itemId, "alongside: both")
    await phone.pin(essay, here: true)
    check(phone.shown!.plan.blocks.first { $0.key == essay.key }?.pinned == "preferred", "pinned here")
    await phone.pin(essay, here: false)
    check(phone.shown!.plan.blocks.first { $0.key == essay.key }?.pinned == nil, "Friday decides again")
    await phone.loosely(essay.itemId, true)
    check(phone.shown!.plan.blocks.first { $0.key == essay.key }?.tentative == true
          && phone.shown!.todos.first { $0.id == essay.itemId }?.certainty == "tentative", "might not happen")
    await phone.settle(essay, done: true)
    check(phone.shown!.plan.blocks.first { $0.key == essay.key }?.state == "done", "did it after all")
    await phone.settle(bank, done: false)
    // missed, as the Mac's plan draws it (18 Dec: the phone took it off, the Mac keeps it dashed, "planned again")
    check(phone.shown!.plan.blocks.first { $0.key == bank.key }?.state == "missed", "not done: missed, planned again")
    let lab = phone.shown!.plan.fixed.first { $0.title == "Chem lab" }!
    await phone.choose(lab, "skip")
    check(phone.shown!.plan.fixed.first { $0.id == lab.id }?.leftOut == "skipped", "skipping it")
    await phone.choose(lab, "going")
    check(phone.shown!.plan.fixed.first { $0.id == lab.id }?.leftOut == nil, "going after all")
    await phone.drop(essay.itemId)
    check(!phone.shown!.todos.contains { $0.id == essay.itemId } && !phone.shown!.plan.blocks.contains { $0.itemId == essay.itemId }, "deleted")
    let sent = zone.commands.map { ($0.fields["name"]!, input($0)) }
    let named = { (n: String) in sent.filter { $0.0 == n }.map(\.1) }
    check(named("start").first?["alongside"] as? Bool == true, "start alongside: \(named("start"))")
    check(named("pin").first?["kind"] as? String == "preferred" && named("pin").first?["start"] as? String == essay.start, "pin: here")
    check(named("unpin").first?["id"] as? Int == essay.itemId, "unpin")
    // (and, as every change does since 23 Dec, the zone its times are in: the Mac's link takes that out)
    check(named("edit").first.map { Set($0.keys) } == ["id", "certainty", "zone"] && named("edit").first?["certainty"] as? String == "tentative",
          "edit: only its certainty, as the phone may")
    check(Set(named("settle").map { "\($0["block_key"] as? String ?? "") \($0["status"] as? String ?? "")" })
          == ["\(essay.key) done", "\(bank.key) not_done"], "settle: by its block")
    check(named("event_choice").map { $0["choice"] as? String ?? "" }.sorted() == ["going", "skip"], "the event's choice")
    check(named("drop").first?["id"] as? Int == essay.itemId, "drop")
}

await test("phone: a repeat's times from one on go, or after it, as the Mac's Delete and Make this the last one") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let class_ = { (id: Int, day: String) in
        Snapshot.Event(id: id, title: "Lecture", start: "\(day)T10:00", end: "\(day)T11:00", preset: nil, color: nil,
                       chromaColor: nil, categoryColor: nil, calendarColor: nil, seriesId: 3)
    }
    s.plan.fixed = [class_(1, "2026-10-19"), class_(2, "2026-10-21"), class_(3, "2026-10-23")]
    let middle = Snapshot.Block(key: "F2@x", itemId: 2, title: "Lecture", preset: nil, start: "2026-10-21T10:00", end: "2026-10-21T11:00", fixed: true)
    let deleted = Phone.apply(.seriesFrom(seriesId: 3, start: middle.start, ended: false), to: s, local: -1)
    check(deleted.plan.fixed.map(\.id) == [1], "from this one on: it and the later ones go")
    let ended = Phone.apply(.seriesFrom(seriesId: 3, start: middle.start, ended: true), to: s, local: -1)
    check(ended.plan.fixed.map(\.id) == [1, 2], "the last one: the later ones go")
    check(Day.cardKind(of: middle) == "fixed", "an event's card")
    var b = Snapshot.Block(key: "T1@x", itemId: 1, title: "", preset: "Assignment", start: "", end: "")
    check(Day.cardKind(of: b) == "planned", "Friday's to decide")
    b.tentative = true
    check(Day.cardKind(of: b) == "tentative", "could fit here")
    b.pinned = "preferred"
    check(Day.cardKind(of: b) == "preferred", "pinned before tentative, as the Mac's")
    b.pinned = "locked"
    check(Day.cardKind(of: b) == "locked", "locked")
    b.state = "missed"
    check(Day.cardKind(of: b) == "missed", "past: missed")
    b.state = "done"
    check(Day.cardKind(of: b) == "counted", "counted as done")
    for (look, kind) in [("sitting", "timed"), ("meal", "meal"), ("eating", "meal"), ("running", "running")] {
        b.look = look
        check(Day.cardKind(of: b) == kind, "\(look): \(kind)")
    }
    check(Day.cardKinds.count == 10 && Day.cardKinds["missed"] == "Missed · Friday planned it again", "in the Mac's words")
}

await test("words: a running time, as the Mac's timers count it") {
    check(Words.hms(245) == "4:05" && Words.hms(5025.9) == "1:23:45" && Words.hms(-3) == "0:00", "as the Mac's")
    check(Words.hms(3600) == "1:00:00" && Words.hms(59) == "0:59", "an hour shows its hour; under one, minutes")
}

await test("now: the ring is the Mac's Now bar's line: work done of the whole, an event's time gone (web lineShare.test.ts)") {
    // the user: "the red dot that fill on the app should match the bar in the mac app. idk what it means now"
    let task = { (done: Int?, left: Int?, amount: String?) in
        Snapshot.Todo(id: 1, title: "Essay", amount: amount, remainingMin: left, doneMin: done)
    }
    check(Day.taskLine(task(60, 120, nil)) == Day.Line(share: 0.33, words: "1h of 3h done"), "done of the whole, not the block")
    check(Day.taskLine(task(60, 120, nil), runningMin: 20) == Day.Line(share: 0.44, words: "1h 20m of 3h done"), "the timer counts")
    check(Day.taskLine(task(0, 180, nil)) == Day.Line(share: 0, words: "0m of 3h done"), "nothing yet")
    check(Day.taskLine(task(170, 10, nil), runningMin: 45) == Day.Line(share: 1, words: "3h 35m of 3h done"), "full past its estimate")
    check(Day.taskLine(task(0, nil, nil)) == Day.Line(share: 0, words: "No length yet"), "no length")
    check(Day.taskLine(task(30, nil, nil)) == Day.Line(share: 1, words: "30m of 30m done"), "no length left: what's done, as the Mac")
    check(Day.taskLine(task(0, nil, "open")) == Day.Line(share: 0, words: "Fills free time: no length to fill"), "open")
    check(Day.taskLine(nil) == Day.Line(share: 0, words: ""), "nothing")
    check(Day.taskLine(task(60, 120, nil), runningMin: -5).share == 0.33, "never backwards")
    let lab = Snapshot.Block(key: "F1@x", itemId: 1, title: "Lab", start: "2026-10-19T13:25", end: "2026-10-19T16:25", fixed: true)
    check(Day.eventLine(lab, at: "2026-10-19T14:10") == Day.Line(share: 0.25, words: "45m of 3h gone", muted: true), "an event: gone")
    check(Day.eventLine(lab, at: "2026-10-19T12:00").share == 0 && Day.eventLine(lab, at: "2026-10-19T17:00").share == 1, "cut to it")
}

await test("phone: an event moves to another calendar as Calendar moves it, shown there at once (11 Dec)") {
    // the user: "there is no way to easily change the clanedar of an event in friday"
    let (phone, zone) = await linked()
    var s = phone.shown!
    let lab = s.plan.fixed.first { $0.title == "Chem lab" }!
    let home = Snapshot.Target(id: "home", name: "Home", via: "mac", account: "iCloud", color: "violet")
    s.calendarTargets = [home, Snapshot.Target(id: "w@group", name: "Work", via: "google", account: "you@gmail.com", color: "blue")]
    var e = lab
    e.calendar = nil
    check(s.movable(e), "only in Friday: onto any of them")
    e.calendar = "Work"
    e.savesToCalendar = true
    check(s.movable(e), "on a calendar Friday writes to")
    e.savesToCalendar = false
    check(!s.movable(e), "one that keeps changes from Friday: moved there")
    e.savesToCalendar = true
    e.calendarRepeat = true
    check(!s.movable(e), "a calendar's own repeat: moved in its calendar")
    e.calendarRepeat = nil
    e.calendar = "Holidays"
    check(!s.movable(e), "a calendar Friday doesn't write to")
    zone.macSaves(changed { $0["calendar_targets"] = [["id": "home", "name": "Home", "via": "mac", "account": "iCloud", "color": "violet"]] })
    await phone.refresh()
    await phone.moveCalendar(lab, to: "home")
    let moved = phone.shown!.plan.fixed.first { $0.id == lab.id }!
    check(moved.calendar == "Home" && moved.calendarColor == "violet" && moved.savesToCalendar == true, "there at once, in its color")
    await phone.moveCalendar(moved, to: "")
    check(phone.shown!.plan.fixed.first { $0.id == lab.id }?.calendar == nil, "only in Friday, at once")
    let sent = zone.commands.filter { $0.fields["name"] == "event_calendar" }.map(input)
    check(Set(sent.map { $0["calendar"] as? String ?? "?" }) == ["home", ""] && sent.allSatisfy { $0["id"] as? Int == lab.id },
          "event_calendar, by its id: \(sent)")
    var draft = EventDraft.on("2026-10-19", now: "2026-10-19T09:00")
    draft.title = "Coffee"
    check(draft.input?["calendar"] == nil, "a new event: where new events go, unless picked")
    draft.calendar = "home"
    check(draft.input?["calendar"] as? String == "home", "picked: there")
    draft.calendar = ""
    check(draft.input?["calendar"] as? String == "", "only in Friday")
}

await test("phone: a to-do's card: Done shows it done at once, Open again brings it back; a repeat from it on (11 Dec)") {
    // the user: "can you click into a todo or no?" ... "add those when i click into it"; its card stays open after Done
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let essay = s.todos.first { $0.status != "done" }!
    let done = Phone.apply(.done(itemId: essay.id), to: s, local: -1)
    check(!done.todos.contains { $0.id == essay.id } && !done.plan.blocks.contains { $0.itemId == essay.id }, "off the list")
    check(done.doneToday?.first?.id == essay.id && done.doneToday?.first?.status == "done", "done today at once: its card says so")
    let back = Phone.apply(.reopened(itemId: essay.id), to: done, local: -1)
    check(back.todos.filter { $0.id == essay.id }.map(\.status) == ["todo"], "open again: back on the list, once")
    check(!(back.doneToday ?? []).contains { $0.id == essay.id }, "and off today's done")
    let twice = Phone.apply(.reopened(itemId: essay.id), to: back, local: -1)
    check(twice.todos.filter { $0.id == essay.id }.count == 1, "open already: not listed twice")
    let (phone, zone) = await linked()
    var weekly = phone.shown!.todos.first { $0.status != "done" }!
    weekly.seriesId = 9
    await phone.seriesFrom(todo: weekly, seriesId: 9)
    await phone.reopen(weekly.id)
    let sent = zone.commands.filter { ["series_delete", "reopen"].contains($0.fields["name"] ?? "") }.map(input)
    check(sent.contains { $0["id"] as? Int == 9 && $0["from_id"] as? Int == weekly.id && $0["from_calendar"] as? Bool == false },
          "from this one on, by the series and this one: \(sent)")
    check(sent.contains { $0["id"] as? Int == weekly.id && Set($0.keys) == ["id", "zone"] }, "Open again, by its id")
}

await test("phone: meals and sleep, tapped from their tab, show at once as the Mac's Now bar's taps (11 Dec)") {
    // the user: "start and stop meals and sleep from the app"
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.meals = Snapshot.Meals(on: true, eating: nil, days: [], next: "lunch")
    s.sleep = Snapshot.Sleep(on: true, next: "done")
    check(s.mealsSleepTab == "Meals & sleep", "both tracked: both named")
    var eating = Phone.apply(.mealStarted(kind: "lunch", at: "2026-10-19T12:30"), to: s, local: -1)
    check(eating.meals?.eating?.kind == "lunch" && eating.meals?.next == nil, "eating lunch at once, not offered again")
    eating = Phone.apply(.mealEnded(at: "2026-10-19T12:55"), to: eating, local: -1)
    let lunch = eating.meals?.days?.first { $0.date == "2026-10-19" }?.meals?.last
    check(eating.meals?.eating == nil && lunch?.kind == "lunch" && lunch?.end == "2026-10-19T12:55", "done: on today's list")
    let skipped = Phone.apply(.mealSkipped(kind: "lunch", day: "2026-10-19"), to: s, local: -1)
    check(skipped.meals?.days?.first?.meals?.first?.skipped == true && skipped.meals?.next == nil, "skipped, said so")
    var night = Phone.apply(.sleepMarked(kind: "done", at: "2026-10-19T22:00"), to: s, local: -1)
    check(night.sleep?.next == "bed" && night.sleep?.done == "2026-10-19T22:00", "done with work: bed next")
    night = Phone.apply(.sleepMarked(kind: "bed", at: "2026-10-19T23:30"), to: night, local: -1)
    check(night.sleep?.next == nil, "in bed: nothing, till the Mac asks in the morning (24 Dec: \"I'm up\" came at once)")
    night = Phone.apply(.sleepMarked(kind: "ready", at: "2026-10-20T08:30"), to: night, local: -1)
    check(night.sleep?.next == nil && night.sleep?.ready == "2026-10-20T08:30", "ready: nothing more to tap")
    let nap = Phone.apply(.napStarted(at: "2026-10-19T14:00"), to: s, local: -1)
    check(nap.sleep?.napping?.start == "2026-10-19T14:00", "napping at once")
    check(Phone.apply(.napEnded, to: nap, local: -1).sleep?.napping == nil, "up at once")
    var off = s
    off.sleep = nil
    check(off.mealsSleepTab == "Meals", "only what's tracked")
    off.meals?.on = false
    check(off.mealsSleepTab == nil, "nothing tracked: no tab")
    let (phone, zone) = await linked()
    await phone.mealStart("snack")
    await phone.sleepMark("bed")
    await phone.napStart()
    let names = zone.commands.compactMap { $0.fields["name"] }
    check(["meal_start", "sleep_mark", "nap_start"].allSatisfy(names.contains), "the Mac's commands: \(names)")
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

// MARK: - what's timed, as the timer sheet and the Now bar show it (16 Dec: the user's choices, up to three at once)

func snapshotOf(_ json: [String: Any]) -> Snapshot {
    Snapshot.read(LinkZone.packed(try! JSONSerialization.data(withJSONObject: json))!)!
}
let ny = "America/New_York"
let at93947 = Words.date("2026-10-19T09:39", in: ny)!.addingTimeInterval(47)
let threeTimed = changed {
    $0["alongside"] = [["item_id": 5, "title": "Call the bank", "started": "2026-10-19T09:20", "minutes": 19],
                       ["item_id": 4, "title": "Huge report", "started": "2026-10-19T09:00", "minutes": 39]]
}

await test("timed: oldest first, in one minute what was started alongside first; whole minutes done and left") {
    let timed = snapshotOf(threeTimed).timed(at: at93947)
    check(timed.map(\.itemId) == [4, 1, 5], "oldest first, Huge report beside History essay in one minute: \(timed.map(\.itemId))")
    let essay = timed[1]
    check(Int(essay.ranSeconds) == 39 * 60 + 47 && essay.ranMin == 39, "39:47 this sitting: \(essay.ranSeconds)")
    check(essay.doneMin == 39 && essay.lengthMin == 120 && essay.leftMin == 81 && essay.overMin == 0, "39m of 2h, 1h 21m left")
    check(essay.ends(now: "2026-10-19T09:39") == "2026-10-19T11:00", "done at 11am if you keep going: \(essay.ends(now: "2026-10-19T09:39"))")
    check(essay.lengthAt == "2026-10-19T11:00", "its length runs out at 11am: \(String(describing: essay.lengthAt))")
    let bank = timed[2]
    check(bank.doneMin == 19 && bank.lengthMin == 15 && bank.leftMin == 0 && bank.overMin == 4, "4m past its 15m: \(bank)")
    check(bank.lengthAt == "2026-10-19T09:35", "its 15m ran out at 9:35: \(String(describing: bank.lengthAt))")
}

// 24 Dec, change 7: a length of Friday's grows with the work, so past the guess there's still some left, as the plan has
// it: the phone said "4m over" and "nothing left" beside a plan with half an hour of it ahead.
@MainActor func fridays(_ more: [String: Any] = [:]) -> [String: Any] {
    changed { json in
        json["todos"] = (json["todos"] as! [[String: Any]]).map { t in
            guard t["id"] as? Int == 1 else { return t }
            let said: [String: Any] = ["amount": "fixed", "length_by": "friday", "status": "todo", "done_min": 0, "timed_min": 0,
                                       "remaining_min": 30, "duration_min": 30, "left_after": [30, 24, 18, 26, 31]]
            return t.merging(said) { $1 }.merging(more) { $1 }
        }
    }
}

await test("timed: past a guess of Friday's something is still left, never over (24 Dec, change 7)") {
    let essay = snapshotOf(fridays()).timed(at: at93947)[0]  // 39 minutes in, on a guess of 30
    check(essay.doneMin == 39 && essay.leftMin == 30 && essay.overMin == 0, "about 23 left is 30m, as the plan says: \(essay)")
    check(essay.lengthAt == "2026-10-19T10:09", "its length runs out 30 minutes from now: \(String(describing: essay.lengthAt))")
    let old = snapshotOf(fridays(["left_after": NSNull()])).timed(at: at93947)[0]
    check(old.leftMin == 15 && old.overMin == 0, "just started, before the Mac says: a quarter hour, never none")
    let yours = snapshotOf(fridays(["length_by": "you", "left_after": NSNull()])).timed(at: at93947)[0]
    check(yours.leftMin == 0 && yours.overMin == 9, "yours is over, as you typed it: \(yours)")
}

await test("Pause on a length of Friday's leaves what it said would be left (24 Dec, change 7)") {
    let after = Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T10:00"), to: snapshotOf(fridays()), local: -1)
    let essay = after.todos.first { $0.id == 1 }
    check(essay?.doneMin == 60 && essay?.remainingMin == 30 && essay?.durationMin == 90, "31 left is 30m: \(String(describing: essay))")
}

await test("how far along: what you said is done, wherever it's drawn (24 Dec, change 7)") {
    let half = snapshotOf(fridays(["share": 0.5, "done_min": 150, "timed_min": 150, "remaining_min": 120, "duration_min": 270,
                                   "left_after": NSNull()])).todos.first { $0.id == 1 }
    check(Day.taskLine(half) == Day.Line(share: 0.5, words: "50% done, about 2h left"), "\(Day.taskLine(half))")
    check(Lists.progress(half!) == (0.5, "50% done"), "\(Lists.progress(half!))")
    let timed = snapshotOf(fridays(["share": 0.5, "left_after": [30, 24, 18, 15, 15]])).timed(at: at93947)[0]
    // 39 minutes in, about 16 of the 30 it had are left: half of the half you said was still to do
    check(abs(timed.part - 0.73) < 0.001 && timed.progressWords == "73% done", "the sheet's ring, 39 minutes on: \(timed.part)")
    let plain = snapshotOf(threeTimed).timed(at: at93947)[1]
    check(plain.part == 0.325 && plain.progressWords == "39m of 2h done", "yours, as it was: \(plain.part)")
}

await test("timed: one just started reads 0:00, and the same as the Mac's after (24 Dec)") {
    let told = snapshotOf(changed { $0["timer"] = ["item_id": 1, "title": "History essay", "started": "2026-10-19T09:39",
                                                   "began": "2026-10-19T13:39:40Z", "minutes": 0, "elapsed_s": 0] })
    check(told.timed(at: at93947).map(\.ranSeconds) == [7], "from its second: \(told.timed(at: at93947).map(\.ranSeconds))")
    check(told.timed(at: at93947.addingTimeInterval(-30)).map(\.ranSeconds) == [0], "a clock a little behind the Mac's: never less than none")
    check(told.timed(at: at93947).first?.started == "2026-10-19T09:39", "said to the minute, as before")
    let older = snapshotOf(changed { $0["timer"] = ["item_id": 1, "title": "History essay", "started": "2026-10-19T09:39", "minutes": 0] })
    check(older.timed(at: at93947).map(\.ranSeconds) == [47], "a Mac that doesn't say: from the minute")
}

await test("timed: Start on the phone counts from the tap, and a start you set from its minute (24 Dec)") {
    let (phone, _) = await linked()
    Clock.hold(at93947)
    defer { Clock.hold(nil) }
    await phone.start(5, "Call the bank")
    check(phone.shown?.timed(at: at93947).map(\.ranSeconds) == [0], "0:00 at once: \(String(describing: phone.shown?.timed(at: at93947)))")
    check(phone.shown?.timed(at: at93947.addingTimeInterval(65)).map(\.ranSeconds) == [65], "and 1:05 after 65 seconds")
    await phone.startedAt(5, at: "2026-10-19T09:30")
    check(phone.shown?.timed(at: at93947).map(\.ranSeconds) == [587], "from 9:30 sharp, once you say so")
}

await test("timed: one that fills free time has no length, so nothing left and nothing over; none when nothing's timed") {
    let open = snapshotOf(changed { json in
        json["todos"] = (json["todos"] as! [[String: Any]]).map { t in var t = t; if t["id"] as? Int == 1 { t["amount"] = "open" }; return t }
    }).timed(at: at93947)
    check(open.count == 1 && open[0].lengthMin == nil && open[0].leftMin == nil && open[0].overMin == 0, "no length: \(open)")
    check(snapshotOf(changed { $0["timer"] = NSNull() }).timed(at: at93947).isEmpty, "nothing timed")
}

await test("timed: the sheet lays one out whole, two in columns, three in rows") {
    check(TimedLayout(count: 1) == .one && TimedLayout(count: 2) == .columns && TimedLayout(count: 3) == .rows, "1, 2, 3")
    check(TimedLayout(count: 0) == .one, "none: the sheet's own states")
}

await test("timed: what's next is the plan's next after now, never what's being timed") {
    let s = snapshotOf(fixture)
    check(s.nextAfter("2026-10-19T09:39", besides: [1])?.title == "Call the bank", "the 11am block")
    check(s.nextAfter("2026-10-19T09:39", besides: [1, 5])?.title == "Chem lab", "the bank timed too: the 1pm lab")
    check(s.nextAfter("2026-10-19T23:59", besides: [])?.title == "Late show", "past every block: the next event")
}

await test("timed: the slice runs from the earliest start to when the last would be done, ruled by the half hour") {
    let one = snapshotOf(fixture).timed(at: at93947)
    let slice = DaySlice(timed: one, now: "2026-10-19T09:39")
    check(slice.from == "2026-10-19T08:58" && slice.to == "2026-10-19T11:03", "8:58 to 11:03: \(slice)")
    check(slice.marks == ["2026-10-19T09:00", "2026-10-19T09:30", "2026-10-19T10:00", "2026-10-19T10:30", "2026-10-19T11:00"],
          "the half hours: \(slice.marks)")
    check(slice.hours == ["2026-10-19T09:00", "2026-10-19T10:00", "2026-10-19T11:00"], "labeled by the hour only: \(slice.hours)")
    check(abs(slice.share("2026-10-19T09:39") - 41.0 / 125) < 0.001 && slice.share("2026-10-19T12:00") == 1, "where now falls")
    let long = DaySlice(from: "2026-10-19T08:00", to: "2026-10-19T12:00")
    check(long.marks == ["2026-10-19T08:00", "2026-10-19T09:00", "2026-10-19T10:00", "2026-10-19T11:00", "2026-10-19T12:00"],
          "a long one by the hour: \(long.marks)")
    let begun = DaySlice(timed: snapshotOf(changed { $0["timer"] = ["item_id": 1, "title": "History essay", "started": "2026-10-19T09:39", "minutes": 0] })
        .timed(at: at93947), now: "2026-10-19T09:39")
    check(begun.from == "2026-10-19T09:09" && begun.to == "2026-10-19T11:42", "just begun: room above now for the time: \(begun)")
    let open = DaySlice(timed: snapshotOf(changed { json in
        json["todos"] = (json["todos"] as! [[String: Any]]).map { t in var t = t; if t["id"] as? Int == 1 { t["amount"] = "open" }; return t }
    }).timed(at: at93947), now: "2026-10-19T09:39")
    check(open.from == "2026-10-19T08:58" && open.to == "2026-10-19T09:54", "nothing left: room under now for its words: \(open)")
    let allDay = DaySlice(from: "2026-10-19T08:00", to: "2026-10-20T08:00")
    check(allDay.marks.count <= 7 && allDay.marks.first == "2026-10-19T08:00", "a day-long one, never crowded: \(allDay.marks)")
    let three = snapshotOf(threeTimed).timed(at: at93947)
    let all = DaySlice(timed: three, now: "2026-10-19T09:39")
    check(all.from == "2026-10-19T08:58" && all.to == "2026-10-19T11:42", "the report's 59h left runs off its foot: two hours past now: \(all)")
}

await test("timed: Wrong start time? and Forgot to stop? go to the Mac for that timer, and show at once") {
    let zone = MemoryZone()
    zone.macSaves(threeTimed)
    let phone = Phone(store: zone)
    await phone.refresh()
    await phone.startedAt(1, at: "2026-10-19T08:50")
    check(phone.shown?.timer?.started == "2026-10-19T08:50", "the main one from 8:50 at once: \(String(describing: phone.shown?.timer))")
    await phone.startedAt(5, at: "2026-10-19T09:10")
    check(phone.shown?.alongside?.first { $0.itemId == 5 }?.started == "2026-10-19T09:10", "one beside it, from 9:10")
    await phone.stop(4, done: false, at: "2026-10-19T09:30")
    check(phone.shown?.alongside?.contains { $0.itemId == 4 } == false, "stopped at once")
    let sentNames = zone.commands.map { $0.fields["name"] ?? "" }.sorted()
    check(sentNames == ["started_at", "started_at", "stop"], "\(sentNames)")
    let byId = { (name: String, id: Int) in zone.commands.filter { $0.fields["name"] == name }.map(input).first { $0["id"] as? Int == id } }
    check(byId("started_at", 1)?["at"] as? String == "2026-10-19T08:50", "the main one's start: \(String(describing: byId("started_at", 1)))")
    check(byId("started_at", 5)?["at"] as? String == "2026-10-19T09:10", "the one beside it")
    let stopped = byId("stop", 4)
    check(stopped?["at"] as? String == "2026-10-19T09:30" && stopped?["done"] == nil, "stopped as of 9:30, not done: \(String(describing: stopped))")
}

await test("the App Store's pictures hold the clock at the sample's minute, the status bar's (16 Dec: it read 2:09, the now line 2:10pm)") {
    guard let store = SampleStore(json: try Data(contentsOf: URL(fileURLWithPath: "Resources/SampleWeek.json")))
    else { return check(false, "the sample") }
    let at = Words.date(store.made, in: store.timezone)!
    Clock.hold(at)
    check(Clock.now(Date()) == at && Clock.now(Date().addingTimeInterval(95)) == at, "held, however long the tour takes")
    Clock.hold(nil)
    check(Clock.now(at) == at.addingTimeInterval(Clock.shift * 60), "let go: running again")
}

await test("day: work running past midnight shows on both days; Now at 1am is that night's, the calendar's today the new date (17 Dec)") {
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.timer = nil
    s.plan.blocks.append(Snapshot.Block(key: "T1@2026-10-19T23:30", itemId: 1, title: "History essay",
                                        start: "2026-10-19T23:30", end: "2026-10-20T00:30"))
    let essay = { (d: String) in s.day(d).filter { $0.key == "T1@2026-10-19T23:30" }.count }
    check(essay("2026-10-19") == 1 && essay("2026-10-20") == 1, "on Monday to midnight and on Tuesday after it")
    check(Day.now(s, at: "2026-10-20T00:10") == .on(s.plan.blocks.first { $0.key == "T1@2026-10-19T23:30" }!),
          "on now at 12:10am: \(Day.now(s, at: "2026-10-20T00:10"))")
}

await test("meals: one started on the phone never hides another's blocks, and shows the moment it starts (17 Dec)") {
    // the audit: a meal started here has the phone's own (negative) id, which its block turned into a positive item
    // id: the to-do with that number had its blocks hidden as if the meal stood for it, until the Mac answered; and the
    // eating block was drawn only once a minute had passed
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.timer = nil
    s.plan.blocks.append(Snapshot.Block(key: "T1@2026-10-19T15:00", itemId: 1, title: "History essay",
                                        start: "2026-10-19T15:00", end: "2026-10-19T16:00"))
    s.meals = Snapshot.Meals(on: true, eating: Snapshot.Meals.Meal(id: -1, kind: "lunch", date: "2026-10-19",
                                                                     start: "2026-10-19T12:00", end: nil))
    let later = s.day("2026-10-19", showing: Showing(), now: "2026-10-19T12:05")
    check(later.contains { $0.key == "T1@2026-10-19T15:00" }, "the essay's block stays: \(later.map(\.title))")
    let first = s.day("2026-10-19", showing: Showing(), now: "2026-10-19T12:00")
    check(first.contains { $0.look == "eating" && $0.start == "2026-10-19T12:00" }, "lunch shows the minute it starts")
}

await test("past: the Mac's four weeks before today are drawn, and the calendar goes back to their first day, no further (17 Dec)") {
    // the owner: "the top dates in the app should be scrollable ... swipe to see prev dates and future dates", "4 weeks back"
    let sent = changed { json in
        let plan = json["plan"] as! [String: Any]
        let event = (plan["fixed"] as! [[String: Any]])[0]
        let block = (plan["blocks"] as! [[String: Any]])[0]
        let gone = event.merging(["id": 9100, "title": "Ten days ago", "start": "2026-10-09T10:00",
                                  "end": "2026-10-09T11:00"]) { $1 }
        let did = block.merging(["key": "T1@2026-10-09T13:00", "start": "2026-10-09T13:00", "end": "2026-10-09T14:00",
                                 "state": "done"]) { $1 }
        json["past"] = ["blocks": [did], "fixed": [gone], "sessions": [], "day_hours": [:], "generation": 1]
        json["past_from"] = "2026-09-21"
    }
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: sent))!)!
    let tenDaysAgo = s.day("2026-10-09")
    check(tenDaysAgo.contains { $0.title == "Ten days ago" } && tenDaysAgo.contains { $0.key == "T1@2026-10-09T13:00" },
          "its event and the plan's done block: \(tenDaysAgo.map(\.title))")
    check(s.past == nil && s.pastFrom == "2026-09-21", "taken into the plan as it's read; from when kept")
    check(s.day("2026-10-19").map(\.title).first == "History essay", "today as it was")
    // how far back: the first day sent, no further; a Mac that sends none, today
    check(Day.stepped("2026-10-19", by: -7, today: "2026-10-19", earliest: "2026-09-21") == "2026-10-12", "a week back")
    check(Day.stepped("2026-09-23", by: -7, today: "2026-10-19", earliest: "2026-09-21") == "2026-09-21", "to its first day")
    check(Day.stepped("2026-09-21", by: -1, today: "2026-10-19", earliest: "2026-09-21") == nil, "no further")
    // the strip's weeks, each from today a week on or back: the four before it, this one, the year after
    let weeks = Day.weeks(today: "2026-10-19", earliest: "2026-09-21")
    check(weeks.first == "2026-09-21" && weeks[4] == "2026-10-19" && weeks.last.map { $0 >= "2027-10-12" } == true,
          "four back, this one, a year on: \(weeks.prefix(5)) … \(weeks.last ?? "")")
    check(Day.weekIndex("2026-10-15", today: "2026-10-19", earliest: "2026-09-21") == 3, "Oct 15 is in the week before")
    check(Day.weeks(today: "2026-10-19", earliest: nil).first == "2026-10-19", "no past: this week first")
}

await test("a drag a block's hold took isn't a swipe to another day, either way it drifts (17 Dec)") {
    // 17 Dec, the gate: a block held and moved with the finger drifting 70 points right turned the day back, once the
    // phone could go back past today (it couldn't before, which hid it); a drift left turned it on
    let start = Date(timeIntervalSince1970: 1_000_000)
    check(!Day.turns(held: true, heldEnded: nil, at: start), "held now: not a swipe")
    check(!Day.turns(held: false, heldEnded: start, at: start.addingTimeInterval(0.2)), "let go just now: not a swipe")
    check(Day.turns(held: false, heldEnded: start, at: start.addingTimeInterval(1)), "a swipe a moment later turns it")
    check(Day.turns(held: false, heldEnded: nil, at: start), "no hold: a swipe turns it")
}

/// The fixture with the Mac's plan made again: the essay at 1pm, not 9am, with a second block of it at 4pm if asked.
func replanned(second: Bool = false, _ more: (inout [String: Any]) -> Void = { _ in }) -> [String: Any] {
    changed { json in
        json["made"] = "2026-10-19T09:05"
        var plan = json["plan"] as! [String: Any], blocks = plan["blocks"] as! [[String: Any]]
        let at = blocks.firstIndex { $0["key"] as? String == "T1@2026-10-19T09:00" }!
        blocks[at]["key"] = "T1@2026-10-19T13:00"
        (blocks[at]["start"], blocks[at]["end"]) = ("2026-10-19T13:00", "2026-10-19T15:00")
        if second {
            var other = blocks[at]
            other["key"] = "T1@2026-10-19T16:00"
            (other["start"], other["end"]) = ("2026-10-19T16:00", "2026-10-19T17:00")
            blocks.append(other)
        }
        plan["blocks"] = blocks
        json["plan"] = plan
        more(&json)
    }
}

await test("while a finger holds a block the day stands still: a new plan shows when it's let go (23 Dec)") {
    // the block held was taken from under the finger by the Mac's next plan, the drag with it, and Friday stopped
    let (phone, zone) = await linked()
    let essay = { phone.shown!.plan.blocks.filter { $0.itemId == 1 }.map(\.start) }
    var told = 0
    let hearing = phone.onShown { _ in told += 1 }
    let settle = { try? await Task.sleep(nanoseconds: 100_000_000) }
    phone.hold(true)
    phone.hold(true)  // said again with each move of the finger
    zone.macSaves(replanned { json in
        json["look"] = ["theme": "Dark", "accent_hue": 30, "blocks": "Solid", "head_font": "Archivo", "head_weight": "Black",
                        "hours": "All day", "deadlines": "Lanes", "todo_rows": "Detailed"]
    })
    await phone.refresh()
    await settle()
    check(essay() == ["2026-10-19T09:00"], "held: as it was: \(essay())")
    check(phone.shown?.look?.theme != "Dark", "its look too: a new one draws every screen again")
    check(phone.snapshot?.made == "2026-10-19T09:05", "read and kept all the same")
    check(told == 0, "nothing new to the widgets either: \(told)")
    phone.hold(false)
    check(essay() == ["2026-10-19T13:00"], "let go: the new plan at once: \(essay())")
    await settle()
    check(told == 1, "and to the widgets, once: \(told)")
    phone.hold(false)  // let go twice (a hold taken back, then its view gone): nothing
    zone.macSaves(replanned { $0["made"] = "2026-10-19T09:10" })
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:10", "the next plan shows as it comes: no hold left on")
    hearing.cancel()
}

await test("while a block is held, what you change shows, and what you had changed stays (23 Dec)") {
    let (phone, zone) = await linked()
    await phone.add("Call Sam 15m")
    let sam = { phone.shown!.todos.filter { $0.title.hasPrefix("Call Sam") }.count }
    check(sam() == 1, "added before the hold")
    phone.hold(true)
    zone.macAnswers(zone.commands[0], ok: true, message: "Added", id: 5)
    zone.macSaves(replanned())  // the Mac's next: this phone's own copy of what was added goes, for the Mac's
    await phone.refresh()
    check(phone.sent.isEmpty, "the phone's copy is done with")
    check(sam() == 1, "and it stays on the screen, once: \(sam())")
    await phone.add("Call Kim 15m")  // another finger's
    check(phone.shown!.todos.contains { $0.title.hasPrefix("Call Kim") }, "added during it: at once")
    phone.hold(false)
    check(phone.shown!.todos.filter { $0.title.hasPrefix("Call Kim") }.count == 1, "once, let go")
}

await test("a block let go shows where it was put, though a new plan had moved it meanwhile (23 Dec)") {
    // looked for by the time it had, it wasn't found, and nothing showed of the move until the Mac answered
    for second in [false, true] {
        let (phone, zone) = await linked()
        let held = phone.shown!.plan.blocks.first { $0.itemId == 1 }!
        phone.hold(true)
        zone.macSaves(replanned(second: second))
        await phone.refresh()
        phone.hold(false)
        await phone.move(held, to: "2026-10-19T10:00", "2026-10-19T12:00")
        let essay = { phone.shown!.plan.blocks.filter { $0.itemId == 1 }.map { "\($0.start.suffix(5)) \($0.pinned ?? "")" }.sorted() }
        check(essay() == (second ? ["10:00 preferred", "16:00 "] : ["10:00 preferred"]),
              "there at once, the one nearest to where it was: \(essay())")
        check(input(zone.commands[0])["from_start"] as? String == "2026-10-19T09:00", "the Mac told which was held")
        // the Mac's plan has it there, its answer still to come: once, and no other block of it moved onto it
        zone.macSaves(replanned(second: second) { json in
            json["made"] = "2026-10-19T09:06"
            var plan = json["plan"] as! [String: Any], blocks = plan["blocks"] as! [[String: Any]]
            let at = blocks.firstIndex { $0["key"] as? String == "T1@2026-10-19T13:00" }!
            blocks[at]["key"] = "T1@2026-10-19T10:00"
            (blocks[at]["start"], blocks[at]["end"], blocks[at]["pinned"]) = ("2026-10-19T10:00", "2026-10-19T12:00", "preferred")
            plan["blocks"] = blocks
            json["plan"] = plan
        })
        await phone.refresh()
        check(essay() == (second ? ["10:00 preferred", "16:00 "] : ["10:00 preferred"]), "once: \(essay())")
    }
}

await test("a block let go just where the new plan starts it: pinned, with the length you gave it (23 Dec)") {
    // the start alone was taken for the Mac having it already: an edge dragged showed the plan's end, and no pin
    for second in [false, true] {
        let (phone, zone) = await linked()
        let held = phone.shown!.plan.blocks.first { $0.itemId == 1 }!
        phone.hold(true)
        zone.macSaves(replanned(second: second))
        await phone.refresh()
        phone.hold(false)
        await phone.move(held, to: "2026-10-19T13:00", "2026-10-19T14:00")  // the plan's is 1–3pm
        let essay = phone.shown!.plan.blocks.filter { $0.itemId == 1 }.map { "\($0.start.suffix(5))–\($0.end.suffix(5)) \($0.pinned ?? "")" }.sorted()
        check(essay == (second ? ["13:00–14:00 preferred", "16:00–17:00 "] : ["13:00–14:00 preferred"]), "as you put it: \(essay)")
    }
}

await test("a block of a to-do done meanwhile, let go: nothing in its place, and nothing else moved (23 Dec)") {
    let (phone, zone) = await linked()
    let held = phone.shown!.plan.blocks.first { $0.itemId == 1 }!
    zone.macSaves(replanned { json in
        var plan = json["plan"] as! [String: Any]
        plan["blocks"] = (plan["blocks"] as! [[String: Any]]).filter { $0["item_id"] as? Int != 1 }
        json["plan"] = plan
    })
    await phone.refresh()
    let before = phone.shown!.plan.blocks
    await phone.move(held, to: "2026-10-19T10:00", "2026-10-19T12:00")
    check(phone.shown!.plan.blocks == before, "the Mac says what came of it")
    // nor one of it you pinned or locked elsewhere, or that's behind you: only the plan's own to move
    for (field, value) in [("pinned", "locked"), ("pinned", "preferred"), ("state", "done")] {
        let (phone, zone) = await linked()
        zone.macSaves(replanned { json in
            var plan = json["plan"] as! [String: Any], blocks = plan["blocks"] as! [[String: Any]]
            for at in blocks.indices where blocks[at]["item_id"] as? Int == 1 { blocks[at][field] = value }
            plan["blocks"] = blocks
            json["plan"] = plan
        })
        await phone.refresh()
        let before = phone.shown!.plan.blocks
        await phone.move(held, to: "2026-10-19T10:00", "2026-10-19T12:00")
        check(phone.shown!.plan.blocks == before, "\(value): stays where it is")
    }
}

// 29 Dec, the user: "the iphone visual customization should be seperate from the macs"
let darkOnTheMac: [String: Any] = ["theme": "Dark", "accent_hue": 30, "blocks": "Solid", "head_font": "Archivo", "head_weight": "Black",
                                   "hours": "All day", "deadlines": "Lanes", "todo_rows": "Detailed"]
let lightOnTheMac: [String: Any] = ["theme": "Light", "accent_hue": 90, "blocks": "Soft", "head_font": "Inter", "head_weight": "Bold",
                                    "hours": "Waking", "deadlines": "Chips", "todo_rows": "Compact"]

await test("the phone's look is its own: as your Mac looks at first, and never changed by it after (29 Dec)") {
    let zone = MemoryZone(), keep = MemoryKeep()
    zone.macSaves(changed { $0["look"] = darkOnTheMac })
    let phone = await Phone(store: zone, keep: keep)
    await phone.refresh()
    let first = await phone.shown?.look
    check(first?.theme == "Dark" && first?.accentHue == 30 && first?.blocks == "Solid", "at first, as the Mac: \(String(describing: first))")
    zone.macSaves(changed { $0["look"] = lightOnTheMac; $0["made"] = "2026-10-19T09:05"; $0["week_start"] = "sun" })
    await phone.refresh()
    check(await phone.shown?.made == "2026-10-19T09:05" && phone.shown?.weekStart == "sun", "the Mac's plan and its other settings came")
    check(await phone.shown?.look == first, "the Mac's look didn't: \(String(describing: await phone.shown?.look))")
    // Friday opened again, with the Mac's newer look in the plan it kept
    let again = await Phone(store: MemoryZone(), keep: keep)
    check(await again.shown?.look == first, "kept between launches: \(String(describing: await again.shown?.look))")
    // the widgets and the live timer are the phone's too
    let s = await phone.shown!
    check(GlanceFeed.make(s, from: Clock.now()).look == first, "the widgets wear the phone's")
    // someone else's iCloud: another plan, the same phone
    _ = await phone.signedIn(as: "one")
    check(await phone.signedIn(as: "two") && phone.shown == nil, "another account: no plan")
    zone.macSaves(changed { $0["look"] = lightOnTheMac; $0["made"] = "2026-10-19T09:10" }, mac: "mac-2")
    await phone.refresh()
    check(await phone.shown?.look == first, "the phone looks as it did")
}

await test("the phone's look, from a Friday that wore the Mac's: as it looked when it was last open (29 Dec)") {
    let zone = MemoryZone(), keep = MemoryKeep()
    zone.macSaves(changed { $0["look"] = darkOnTheMac })
    let before = await Phone(store: zone, keep: keep)
    await before.refresh()
    keep.kept?.look = nil  // what the version before kept: the plan alone
    let phone = await Phone(store: zone, keep: keep)
    check(await phone.shown?.look?.theme == "Dark", "opened: as it was")
    zone.macSaves(changed { $0["look"] = lightOnTheMac; $0["made"] = "2026-10-19T09:05" })
    await phone.refresh()
    check(await phone.shown?.look?.theme == "Dark", "its own from there on")
    // a Mac that has never said how it looks: Friday's own look, and still the phone's once the Mac says
    let plain = MemoryZone()
    plain.macSaves(changed { $0["look"] = NSNull() })
    let new = await Phone(store: plain)
    await new.refresh()
    check(await new.shown?.look == .standard, "none said: Friday's own")
    plain.macSaves(changed { $0["look"] = darkOnTheMac; $0["made"] = "2026-10-19T09:05" })
    await new.refresh()
    check(await new.shown?.look == .standard, "and it stays")
}

await test("Settings behind the eye: a look chosen there is the phone's alone, at once, your Mac asleep or not (29 Dec)") {
    let mac = await PagesMac()
    await MainActor.run { mac.says["/api/q/settings"] = #"{"clock":"12h","look":{"theme":"Light","accent_hue":90},"busy":{"count_free":false},"n":0.5}"# }
    var own: Snapshot.LookOut? = .standard
    let p = await Pages(trip: mac.trip, look: .init(now: { own }, set: { own = $0 }))
    await p.moved(mac: "mac-1")
    await p.opened()
    func said(_ answer: PageAnswer) -> [String: Any] { (try? JSONSerialization.jsonObject(with: Data(answer.body.utf8))) as? [String: Any] ?? [:] }
    let first = said(await p.look("/api/q/settings"))
    check((first["look"] as? [String: Any])?["theme"] as? String == "Match system", "the page is told the phone's: \(first)")
    check((first["look"] as? [String: Any])?["accent_hue"] as? Int == 255 && first["clock"] as? String == "12h" && first["n"] as? Double == 0.5,
          "by the names Friday uses, the rest as the Mac said it: \(first)")
    check(((first["busy"] as? [String: Any])?["count_free"] as? NSNumber).map { CFGetTypeID($0) == CFBooleanGetTypeID() } == true, "off is still off, not 0")
    await MainActor.run { mac.asleep = true }
    let trips = await mac.trips.count
    let done = await p.change("settings_set", ["key": "look", "value": darkOnTheMac])
    check(done.status == 200 && said(done)["command_id"] is Int, "answered as the server would: \(done)")
    check(own?.theme == "Dark" && own?.accentHue == 30 && own?.todoRows == "Detailed", "the phone's: \(String(describing: own))")
    check((said(await p.look("/api/q/settings"))["look"] as? [String: Any])?["theme"] as? String == "Dark", "and shown so, asked again")
    try? await Task.sleep(nanoseconds: 100_000_000)
    check(await mac.trips.count == trips, "your Mac hears nothing of it")
    // one it can't read is refused, in words, and changes nothing
    let odd = await p.change("settings_set", ["key": "look", "value": ["theme": 3]])
    check(odd.status == 422 && said(odd)["message"] is String && own?.theme == "Dark", "refused: \(odd)")
    // every other setting is the Mac's still
    await MainActor.run { mac.asleep = false }
    let clock = await p.change("settings_set", ["key": "clock", "value": "24h"])
    let last = await mac.did(mac.trips.count - 1)
    check(clock.status == 200 && last == ["settings_set"], "the clock goes to your Mac: \(last)")
}

await test("a look chosen behind the eye shows on the phone, and to its widgets, and is kept (29 Dec)") {
    let zone = MemoryZone(), keep = MemoryKeep()
    zone.macSaves(changed { $0["look"] = lightOnTheMac })
    let phone = await Phone(store: zone, keep: keep)
    await phone.refresh()
    var told: [String] = []
    let hearing = await phone.onShown { told.append($0?.look?.theme ?? "none") }
    let answer = await phone.pages.change("settings_set", ["key": "look", "value": darkOnTheMac])
    try? await Task.sleep(nanoseconds: 100_000_000)
    check(answer.status == 200 && phone.shown?.look?.theme == "Dark", "at once: \(answer)")
    check(told == ["Dark"], "the widgets are told, once: \(told)")
    check(phone.sent.isEmpty && zone.commands.isEmpty, "nothing goes to your Mac")
    let later = await Phone(store: MemoryZone(), keep: keep)
    check(later.shown?.look?.theme == "Dark", "kept")
    hearing.cancel()
}

await test("choosing a look behind the eye keeps Settings open: what's beneath is drawn again once the eye has closed (29 Dec)") {
    let place = await Place()
    var dark = Snapshot.LookOut.standard
    dark.theme = "Dark"
    check(place.drawn(in: .standard) == .standard, "as it is")
    place.choosing = true
    check(place.drawn(in: dark) == .standard, "the eye open: not drawn again, or the sheet you choose in would go")
    place.choosing = false
    check(place.drawn(in: dark) == .standard, "nor while it closes")
    place.closedTheEye()
    check(place.drawn(in: dark) == dark, "closed: in the new look")
    place.choosing = true
    place.uncover()
    place.closedTheEye()
    check(place.drawn(in: .standard) == .standard, "closed by a tap elsewhere: the same")
}

// 29 Dec, the user, of UI/iphone-own-look: "don't add the minimal bar for iphone. other then that its all good"
await test("Glow, Floating panels and To-do rows are the phone's own: told to Settings, chosen there, shown and kept (29 Dec)") {
    let zone = MemoryZone(), keep = MemoryKeep()
    zone.macSaves(changed { $0["look"] = lightOnTheMac })
    let phone = await Phone(store: zone, keep: keep)
    await phone.refresh()
    check(phone.shown?.look?.shines == .off && phone.shown?.look?.panel == .glass, "as it was before there was a choice")
    let answer = await phone.pages.change("settings_set", ["key": "look", "value":
        darkOnTheMac.merging(["glow": "More", "panels": "Outline"]) { $1 }])
    let said = ((try? JSONSerialization.jsonObject(with: Data(answer.body.utf8))) as? [String: Any])?["result"] as? [String: Any]
    let value = said?["value"] as? [String: Any]
    check(answer.status == 200 && value?["glow"] as? String == "More" && value?["panels"] as? String == "Outline", "answered: \(answer)")
    check(phone.shown?.look?.shines == .more && phone.shown?.look?.panel == .outline && phone.shown?.look?.todoRows == "Detailed", "shown at once")
    zone.macSaves(changed { $0["look"] = lightOnTheMac; $0["made"] = "2026-10-19T09:05" })
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:05" && phone.shown?.look?.shines == .more && phone.shown?.look?.panel == .outline, "a new plan leaves them")
    let later = await Phone(store: MemoryZone(), keep: keep)
    check(later.shown?.look?.shines == .more && later.shown?.look?.panel == .outline, "kept between launches")
    check(phone.sent.isEmpty && zone.commands.isEmpty, "nothing goes to your Mac")
}

await test("Settings is always told a glow and a panel, so its choices are never both unpicked (29 Dec)") {
    let told = Snapshot.LookOut.standard.asSettings as? [String: Any]
    check(told?["glow"] as? String == "Off" && told?["panels"] as? String == "Glass", "a look from before there was a choice: \(told ?? [:])")
    var mine = Snapshot.LookOut.standard
    (mine.glow, mine.panels) = ("Today", "Flat")
    let same = mine.asSettings as? [String: Any]
    check(same?["glow"] as? String == "Today" && same?["panels"] as? String == "Flat", "and what's chosen as it is: \(same ?? [:])")
    check((mine.asSettings as? [String: Any]).flatMap { Snapshot.LookOut(settings: $0) } == mine, "read back the same")
}

await test("what each glow lights: today's date, then the red line and the timer's ring too; nothing it can't read (29 Dec)") {
    var look = Snapshot.LookOut.standard
    for (glow, today, more) in [(nil, false, false), ("Off", false, false), ("Today", true, false), ("More", true, true), ("Neon", false, false)] as [(String?, Bool, Bool)] {
        look.glow = glow
        check(look.lights(.today) == today && look.lights(.now) == more && look.lights(.ring) == more, "\(glow ?? "none")")
    }
    for (panels, panel) in [(nil, .glass), ("Glass", .glass), ("Flat", .flat), ("Outline", .outline), ("Tonal", .glass)] as [(String?, Snapshot.LookOut.Panel)] {
        look.panels = panels
        check(look.panel == panel, "\(panels ?? "none")")
    }
}

await test("the phone wears the Mac's look: its theme, its ink and solid blocks (17 Dec)") {
    // the user: "does the app copy over display settings from the real friday or not. if not it should"
    let sent = changed { json in
        json["look"] = ["theme": "Dark", "accent_hue": 30, "blocks": "Solid", "head_font": "Archivo",
                        "head_weight": "Black", "hours": "All day", "deadlines": "Lanes", "todo_rows": "Detailed"]
        json["week_start"] = "sun"
    }
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: sent))!)!
    check(s.look?.theme == "Dark" && s.look?.accentHue == 30 && s.look?.blocks == "Solid" && s.weekStart == "sun",
          "read: \(String(describing: s.look))")
    let older = changed { json in json.removeValue(forKey: "look"); json.removeValue(forKey: "week_start") }
    let none = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: older))!)!
    check(none.look == nil && none.weekStart == nil, "a Mac that sends none (an older one): the phone's own")
    check(Snapshot.LookOut.standard == Snapshot.LookOut(theme: "Match system", accentHue: 255, blocks: "Soft",
          headFont: "Serif", headWeight: "Bold", hours: "Waking", deadlines: "Chips", todoRows: "Compact"),
          "the Mac's defaults (settings.Look)")
    // the Mac's own inks, hue by hue (web/src/theme/look.ts accentHex)
    for (hue, light, dark) in [(255, 0x1b395e, 0x91b4e1), (30, 0x582720, 0xdda095), (140, 0x21411a, 0x98bd90)] as [(Int, UInt32, UInt32)] {
        check(Ink.accentHex(hue, light: true) == light && Ink.accentHex(hue, light: false) == dark,
              "hue \(hue): \(String(Ink.accentHex(hue, light: true), radix: 16)) \(String(Ink.accentHex(hue, light: false), radix: 16))")
    }
    for hue in stride(from: 0, to: 360, by: 15) {  // words on the ink stay readable whatever the hue (13 Dec's 2 to 1)
        check(Ink.contrast(0xffffff, Ink.accentHex(hue, light: true)) >= 4.5, "white on the ink, hue \(hue)")
        check(Ink.contrast(0x0f1113, Ink.accentHex(hue, light: false)) >= 4.5, "the night on the pale ink, hue \(hue)")
        check(Ink.contrast(0xffffff, Ink.deepHex(hue)) >= 4.5, "white on the deep ink, hue \(hue)")
    }
    // a solid block's words read on its paint, light and dark, whichever paint it is (23 Dec, the audit: near-white on
    // the meals' yellow was 2.6 to 1 on the Mac, and the phone had the same), and as the Mac paints it (theme/skin.ts)
    let hues = stride(from: 0, to: 360, by: 5).map { ("hue \($0)", Shade.hue($0)) }
    for (name, shade) in Ink.pigments.keys.sorted().map({ ($0, Shade.pigment($0)) }) + hues + [("neutral", .neutral)] {
        let paint = Ink.paint(shade, accentHue: 255)
        for (page, hex, light) in [("light", paint.light, true), ("dark", paint.dark, false)] {
            let block = Ink.solid(hex, light: light)
            let ratio = Ink.contrast(block.words, block.fill)
            check(ratio >= 4.5, "\(name) on the \(page) page: \(ratio)")
        }
    }
    let solid = { (id: String, light: Bool) in Ink.solid(light ? Ink.pigments[id]!.light : Ink.pigments[id]!.dark, light: light) }
    check(solid("yellow", true) == (0xbe9a1f, 0x1a1d1c), "dark words on yellow")
    check(solid("blue", true) == (0x2a6c9c, 0xfbfbf8), "light words on blue, its paint as it is")
    check(solid("green", true).words == 0xfbfbf8 && solid("green", true).fill != 0x34877a, "Verdigris: neither reads, so it is deeper")
    check(solid("yellow", false) == (0xd9b84f, 0x0f1113), "the dark page: its own dark on every paint")
    check(Ink.dark("Dark") == true && Ink.dark("Light") == false && Ink.dark("Match system") == nil, "theme")
    // solid: work filled with its paint, as the Mac's skin; events, meals, maybes and what's done keep the wash
    let work = s.plan.blocks.first { $0.isWork && !$0.isFixed && $0.preset != "Routine" && $0.tentative != true }!
    check(Day.tileLook(work, solid: true).solid && !Day.tileLook(work, solid: true).stripe, "work, solid")
    check(!Day.tileLook(work, solid: false).solid, "work, soft")
    let event = s.day("2026-10-19").first { $0.isFixed }!  // an event, as the day draws it
    check(!Day.tileLook(event, solid: true).solid, "an event keeps its wash")
    var meal = work
    meal.preset = "Routine"
    check(!Day.tileLook(meal, solid: true).solid, "a meal keeps its wash")
    var maybe = work
    maybe.tentative = true
    check(!Day.tileLook(maybe, solid: true).solid, "could fit here: as it was")
}

await test("the phone heads things in the Mac's face and weight, each face it may ask for bundled (17 Dec)") {
    // the Mac's Heading face (Serif, Archivo, Inter) and weight (Bold, Black), as look.ts weighs them: Archivo 700/900,
    // Inter 700/800, the serif 600/700; a heading drawn semibold is the heading weight, regular stays regular
    check(Ink.face("Serif", "Bold", 600) == nil && Ink.face("Serif", "Black", 600) == nil, "the serif: the system's")
    check(Ink.serifWeight("Bold", 600) == 600 && Ink.serifWeight("Black", 600) == 700 && Ink.serifWeight("Black", 900) == 900,
          "the serif, a step heavier in Black")
    check(Ink.face("Archivo", "Bold", 600) == "ArchivoSemiBold-Bold", "Archivo, Bold: \(Ink.face("Archivo", "Bold", 600) ?? "-")")
    check(Ink.face("Archivo", "Black", 600) == "ArchivoSemiBold-Black", "Archivo, Black")
    check(Ink.face("Inter", "Bold", 600) == "Inter-Bold" && Ink.face("Inter", "Black", 600) == "Inter-ExtraBold", "Inter")
    check(Ink.face("Inter", "Black", 400) == "Inter-Regular" && Ink.face("Archivo", "Bold", 500) == "ArchivoSemiBold-SemiBold",
          "lighter words stay lighter")
    check(Ink.face("Archivo", "Bold", 700) == "ArchivoSemiBold-ExtraBold", "a bold heading, heavier than the heading weight")
    // every face it may ask for is in the app (Resources/Fonts), by the name it asks
    var bundled = Set<String>()
    for file in (try? FileManager.default.contentsOfDirectory(atPath: "Resources/Fonts")) ?? [] where file.hasSuffix(".ttf") {
        let url = URL(fileURLWithPath: "Resources/Fonts/\(file)") as CFURL
        for d in (CTFontManagerCreateFontDescriptorsFromURL(url) as? [CTFontDescriptor]) ?? [] {
            if let name = CTFontDescriptorCopyAttribute(d, kCTFontNameAttribute) as? String { bundled.insert(name) }
        }
    }
    var asked = Set<String>()
    for face in ["Archivo", "Inter"] { for weight in ["Bold", "Black"] { for w in stride(from: 100, through: 900, by: 100) {
        if let name = Ink.face(face, weight, w) { asked.insert(name) }
    } } }
    check(!asked.isEmpty && asked.isSubset(of: bundled), "missing: \(asked.subtracting(bundled).sorted())")
}

await test("a to-do's progress in the Mac's words, for the two-line rows (17 Dec)") {
    // the Mac's View options → Rows → Two lines (look todo_rows "Detailed"): a bar and its words (todo/groups.ts progress)
    var t = Snapshot.Todo(id: 1, title: "Essay", preset: "Assignment", when: nil, due: nil)
    t.doneMin = 45; t.remainingMin = 75
    check(Lists.progress(t) == (0.375, "45m of 2h"), "\(Lists.progress(t))")
    t.doneMin = 0; t.remainingMin = 90
    check(Lists.progress(t) == (0, "1h 30m to do"), "nothing done")
    t.doneMin = nil; t.remainingMin = nil
    check(Lists.progress(t) == (0, "No length yet"), "no length")
    t.amount = "open"
    check(Lists.progress(t) == (0, "Fills free time"), "ongoing")
}

await test("the day's hours and its nights, as the Mac's grid shows them (17 Dec)") {
    // the user chose the Mac's sleep and wind-down bands and Hours shown for the phone (Grid.tsx: fitAxis, Nights)
    func night(_ date: String, _ next: String) -> [String: Any] {
        ["date": date, "cap_hours": 10.0, "bedtime": "\(date)T22:00", "core": "\(date)T23:00", "wake": "\(next)T07:30"]
    }
    var off = night("2026-10-20", "2026-10-21")
    off["vacation"] = ["id": 1, "name": "Long weekend", "mode": "off", "day_n": 1, "days": 3, "work_min": 0,
                       "keep_sleep": false, "things": 2, "ticked": 1] as [String: Any]
    let nights3: [[String: Any]] = [night("2026-10-18", "2026-10-19"), night("2026-10-19", "2026-10-20"), off]
    let sent = changed { json in json["days"] = nights3 }
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: sent))!)!
    check(s.days?.count == 3 && s.days?[2].vacation?.name == "Long weekend" && s.days?[2].vacation?.keepSleep == false,
          "read: \(String(describing: s.days?.last))")
    let days = s.days ?? []
    let nine = [("2026-10-19T09:00", "2026-10-19T10:00")]
    check(Day.axis(waking: false, on: ["2026-10-19"], days: days, things: nine, dayStart: 240) == Day.Axis(start: 0, end: 1440),
          "all day: midnight to midnight")
    check(Day.axis(waking: true, on: ["2026-10-19"], days: days, things: nine, dayStart: 240) == Day.Axis(start: 420, end: 1380),
          "waking: from the morning's wake (7:30, its hour) to the core night's start (11pm)")
    check(Day.axis(waking: true, on: ["2026-10-19"], days: days, things: nine + [("2026-10-19T01:00", "2026-10-19T01:30")],
                   dayStart: 240).start == 0, "something in the small hours: from midnight")
    check(Day.axis(waking: true, on: ["2026-10-19"], days: days, things: nine + [("2026-10-19T05:15", "2026-10-19T06:00")],
                   dayStart: 240).start == 300, "something before waking: from its hour")
    check(Day.axis(waking: true, on: ["2026-10-19"], days: days, things: nine + [("2026-10-19T22:30", "2026-10-19T23:40")],
                   dayStart: 240).end == 1440, "something past the night's start: to its hour")
    check(Day.axis(waking: true, on: ["2026-11-30"], days: days, things: [], dayStart: 240) == Day.Axis(start: 0, end: 1440),
          "a day the Mac sent no sleep for: all of it")
    // the nights: the one before (its core to the wake) and this one's wind-down, then its core; never on a break that
    // drops your sleep schedule
    let allDay = Day.Axis(start: 0, end: 1440)
    let nights = Day.nights(on: "2026-10-19", days: days, axis: allDay)
    check(nights == [Day.Night(start: 0, end: 450, core: true), Day.Night(start: 1320, end: 1380, core: false),
                     Day.Night(start: 1380, end: 1440, core: true)], "\(nights)")
    check(Day.nights(on: "2026-10-19", days: days, axis: Day.Axis(start: 420, end: 1380))
          == [Day.Night(start: 420, end: 450, core: true), Day.Night(start: 1320, end: 1380, core: false)], "within the hours shown")
    check(Day.nights(on: "2026-10-20", days: days, axis: allDay).isEmpty, "a break off your sleep schedule: none")
}

await test("a day's deadlines as the Mac's due row lists them: late first, three, and how many more (17 Dec)") {
    // the user chose the Mac's deadlines for the phone (DueRow.tsx dayDues, dueAt)
    let dues = [Snapshot.Due(itemId: 1, title: "Lab report", due: "2026-10-19T23:59"),
                Snapshot.Due(itemId: 2, title: "Reading quiz", due: "2026-10-19T09:00"),  // late at noon
                Snapshot.Due(itemId: 3, title: "Essay", due: "2026-10-19T17:00"),
                Snapshot.Due(itemId: 4, title: "Problem set", due: "2026-10-19T17:00"),
                Snapshot.Due(itemId: 5, title: "Next week's", due: "2026-10-26T09:00")]
    let day = Day.dayDues(dues, on: "2026-10-19", now: "2026-10-19T12:00")
    check(day.all.map(\.itemId) == [2, 3, 4, 1], "late first, then by when, then by name: \(day.all.map(\.title))")
    check(day.shown.map(\.itemId) == [2, 3, 4] && day.more == 1, "three, and one more")
    check(Day.dayDues(dues, on: "2026-10-26", now: "2026-10-19T12:00").more == 0, "a day with one: no more")
    let words = Words(clock: "12h")
    check(Day.dueAt(dues[0], words) == "end of day" && Day.dueAt(dues[2], words) == "5pm", "when")
}

await test("a break on the phone, as the Mac shows one: its words, its day's list, no planned times (17 Dec)") {
    // the user on breaks: "Show + tick off" (breaks/BreakRow.tsx lineWords, now/Dock.tsx BreakTap)
    let away: [String: Any] = ["id": 1, "name": "Long weekend", "mode": "light", "day_n": 1, "days": 3, "work_min": 120,
                               "keep_sleep": false, "things": 2, "ticked": 1]
    let things: [[String: Any]] = [
        ["item_id": 1, "title": "History essay", "area": NSNull(), "preset": "Assignment", "ticked": true, "done": false,
         "timed_min": 30],
        ["item_id": 2, "title": "Reading", "area": NSNull(), "preset": "Reading", "ticked": false, "done": false,
         "timed_min": 0]]
    let day: [String: Any] = ["date": "2026-10-19", "cap_hours": 10.0, "bedtime": "2026-10-19T22:00",
                              "core": "2026-10-19T23:00", "wake": "2026-10-20T07:30", "vacation": away]
    let sent = changed { json in
        json["days"] = [day]
        json["break_days"] = [["date": "2026-10-19", "vacation": away, "items": things] as [String: Any]]
    }
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: sent))!)!
    let list = s.breakDays?.first
    check(list?.items.map(\.title) == ["History essay", "Reading"] && list?.items.first?.ticked == true, "read")
    check(s.breakOn("2026-10-19")?.name == "Long weekend" && s.breakOn("2026-10-20") == nil, "the day it's on")
    var v = s.breakOn("2026-10-19")!
    check(Lists.breakNote(v) == "Light · about 2h a day" && Lists.breakLine(v) == "1 thing to do", "a light day")
    v.ticked = 2
    check(Lists.breakLine(v) == "All done", "all done")
    v.things = 0
    check(Lists.breakLine(v) == "Nothing to do", "nothing on it")
    v.mode = "off"
    check(Lists.breakNote(v) == "Off" && Lists.breakLine(v) == "Off", "an off day")
    check(Lists.breakToday(list!) == "1 thing to do today", "the Now bar's: \(Lists.breakToday(list!))")
    var done = list!
    done.items = done.items.map { var t = $0; t.ticked = true; return t }
    check(Lists.breakToday(done) == "today's list is done", "all ticked")
    done.vacation?.mode = "off"
    check(Lists.breakToday(done) == "nothing to do today", "off")
    // its planned times aren't drawn (Grid.tsx: a break day has a list, not times); its events are
    let plain = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    check(plain.day("2026-10-19").contains { !$0.isFixed && $0.look == nil }, "planned work, without the break")
    check(!s.day("2026-10-19").contains { !$0.isFixed && $0.look == nil }, "none on the break")
    check(s.day("2026-10-19").filter(\.isFixed).count == plain.day("2026-10-19").filter(\.isFixed).count, "its events, all")
    // the Now bar on a break day (Dock.tsx nowRow): the break's line, unless you're timing or in an event
    let event = s.day("2026-10-19").first { $0.isFixed }!
    check(Day.breakRow(s, .free(next: nil), today: "2026-10-19"), "free: the break's line")
    check(!Day.breakRow(s, .timing(itemId: 1, title: "History essay", since: nil, block: nil), today: "2026-10-19"), "timing")
    check(!Day.breakRow(s, .on(event), today: "2026-10-19"), "in an event")
    check(!Day.breakRow(s, .free(next: nil), today: "2026-10-20"), "a day not on a break")
    // today's list in one place (20 Dec, the user: "two places to click todays list. that's pretty clutterful. just
    // keep the bottom one"): the Now bar's; the band under the date only while the bar is busy, and on other days
    let shown = ["2026-10-19", "2026-10-20"]
    check(Day.bandDays(s, shown, .free(next: nil), today: "2026-10-19") == [], "free: the Now bar's alone")
    check(Day.bandDays(s, shown, .timing(itemId: 1, title: "History essay", since: nil, block: nil), today: "2026-10-19")
          == ["2026-10-19"], "timing: the band, the list's way in")
    check(Day.bandDays(s, shown, .on(event), today: "2026-10-19") == ["2026-10-19"], "in an event: the band")
    check(Day.bandDays(s, shown, .free(next: nil), today: "2026-10-18") == ["2026-10-19"], "another day's: its band")
    // ticked off on the phone: shown at once, the day's count with it, until the Mac's answer says so too
    let ticked = Phone.apply(.ticked(date: "2026-10-19", itemId: 2, ticked: true), to: s, local: -1)
    check(ticked.breakDays?.first?.items.allSatisfy(\.ticked) == true, "ticked at once")
    check(ticked.breakOn("2026-10-19")?.ticked == 2 && ticked.breakDays?.first?.vacation?.ticked == 2, "the count with it")
    let unticked = Phone.apply(.ticked(date: "2026-10-19", itemId: 1, ticked: false), to: ticked, local: -1)
    check(unticked.breakDays?.first?.items.filter(\.ticked).map(\.itemId) == [2] && unticked.breakOn("2026-10-19")?.ticked == 1,
          "and back")
}

await test("a question asked of the Mac: its answer comes back, or why not, or nothing in time (17 Dec)") {
    // the user chose the Mac's Try elsewhere and Other ways for the phone: each a question the Mac's planner answers
    let (phone, zone) = await linked()
    func asked(_ name: String) async -> LinkRecord {
        while !zone.commands.contains(where: { $0.fields["name"] == name }) { try? await Task.sleep(nanoseconds: 5_000_000) }
        return zone.commands.first { $0.fields["name"] == name }!
    }
    async let elsewhere = phone.ask("why_not", ["key": "T1@2026-10-19T09:00"], within: 5)
    let question = await asked("why_not")
    check(question.fields["input"]?.contains("T1@2026-10-19T09:00") == true, "asked with its input: \(question.fields)")
    zone.macAnswers(question, answer: ["to_start": "2026-10-19T14:00", "to_end": "2026-10-19T16:00", "total": 12])
    await phone.refresh()
    if case .answer(let data) = await elsewhere,
       let said = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
        check(said["to_start"] as? String == "2026-10-19T14:00" && said["total"] as? Int == 12, "its answer: \(said)")
    } else {
        check(false, "answered")
    }
    check(phone.sent.isEmpty && phone.said == nil, "a question, not a change: nothing to undo, no toast")
    async let refused = phone.ask("other_way", ["seed": 1], within: 5)
    zone.macAnswers(await asked("other_way"), ok: false, message: "Friday on your Mac couldn't find another way")
    await phone.refresh()
    if case .refused(let words) = await refused {
        check(words == "Friday on your Mac couldn't find another way", words)
    } else {
        check(false, "refused, in words")
    }
    let unheard = await phone.ask("why_not", ["key": "T1@2026-10-19T09:00"], within: 0.05)
    check(unheard == .unanswered, "nothing in time: \(unheard)")
}

/// Your Mac, answering Settings behind the eye: each trip as it was asked, and its answers.
@MainActor
final class PagesMac {
    var trips: [[String: Any]] = []
    var says: [String: String] = [:]  // by path, JSON; else {"v":1}
    var gone: Set<String> = []  // paths there's nothing at
    var refuses: [String: String] = [:]  // commands, by name
    var asleep = false
    var refusing: String?  // the trip itself: iCloud's words
    var holds = false  // the next trip's answer waits for `go`
    private var going: CheckedContinuation<Void, Never>?

    func go() { holds = false; going?.resume(); going = nil }

    func paths(_ i: Int) -> [String] { (trips[i]["ask"] as? [[String: Any]] ?? []).compactMap { $0["path"] as? String } }
    func did(_ i: Int) -> [String] { (trips[i]["do"] as? [[String: Any]] ?? []).compactMap { $0["name"] as? String } }

    func trip(_ input: [String: Any]) async -> Phone.Asked {
        trips.append(input)
        let mine = trips.count - 1
        if holds { await withCheckedContinuation { going = $0 } }
        if asleep { return .unanswered }
        if let refusing { return .refused(refusing) }
        let did = self.did(mine).map { name -> [String: Any] in
            if let why = refuses[name] { return ["status": 422, "body": #"{"message":"\#(why)"}"#] }
            return ["status": 200, "body": #"{"command_id":7,"result":{"message":"Saved"}}"#]
        }
        let answers = paths(mine).map { ["status": gone.contains($0) ? 404 : 200, "body": says[$0] ?? #"{"v":1}"#] as [String: Any] }
        return .answer(try! JSONSerialization.data(withJSONObject: ["did": did, "answers": answers]))
    }
}

final class MemoryPages: PagesKeep {
    var kept: KeptPages?
    func load() -> KeptPages? { kept }
    func save(_ kept: KeptPages) { self.kept = kept }
}

@MainActor func pages(_ keep: PagesKeep? = nil) -> (Pages, PagesMac) {
    let mac = PagesMac()
    return (Pages(keep: keep, trip: mac.trip), mac)
}

/// Until `ok`, two seconds at most.
@MainActor func soon(_ ok: () -> Bool) async -> Bool {
    for _ in 0..<400 where !ok() { try? await Task.sleep(nanoseconds: 5_000_000) }
    return ok()
}

await test("Settings behind the eye: all a page asks goes to your Mac in one trip, and is kept (26 Dec)") {
    let keep = MemoryPages()
    let (p, mac) = await pages(keep)
    await p.moved(mac: "mac-1")
    await p.opened()
    await MainActor.run { mac.says["/api/q/areas"] = #"[{"name":"CS"}]"# }
    async let settings = p.look("/api/q/settings")
    async let tags = p.look("/api/q/areas")
    async let again = p.look("/api/q/settings")
    let said = await (settings, tags, again)
    check(said.0 == PageAnswer(status: 200, body: #"{"v":1}"#) && said.0 == said.2, "answered: \(said.0)")
    check(said.1.body == #"[{"name":"CS"}]"#, "each with its own: \(said.1)")
    let trips = await mac.trips.count
    check(trips == 1, "one trip: \(trips)")
    let asked = await mac.paths(0).sorted()
    check(asked == ["/api/q/areas", "/api/q/settings"], "each asked once: \(asked)")
    // the app opened again, the Mac asleep: there at once, from what was kept
    let (later, asleep) = await pages(keep)
    await MainActor.run { asleep.asleep = true }
    await later.opened()
    let kept = await later.look("/api/q/areas")
    check(kept.body == #"[{"name":"CS"}]"#, "kept on the phone: \(kept)")
}

await test("Settings behind the eye: what's kept shows at once, and what your Mac says after takes its place (26 Dec)") {
    let keep = MemoryPages()
    keep.kept = KeptPages(mac: "mac-1", answers: ["/api/q/areas": .init(body: "[1]", at: Date(timeIntervalSince1970: 0), wanted: Clock.now())])
    let (p, mac) = await pages(keep)
    var told = 0
    await MainActor.run { p.heard = { told += 1 }; mac.says["/api/q/areas"] = "[1,2]"; mac.holds = true }
    await p.opened()
    let first = await p.look("/api/q/areas")
    check(first.body == "[1]" && told == 0, "at once: \(first)")
    check(await soon { mac.trips.count == 1 }, "and asked")
    await mac.go()
    check(await soon { told == 1 }, "the page is told once it's another")
    let now = await p.look("/api/q/areas")
    check(now.body == "[1,2]", "and reads it: \(now)")
    try? await Task.sleep(nanoseconds: 150_000_000)
    let trips = await mac.trips.count
    check(trips == 1, "reading it asks no more: \(trips)")
    // your Mac's plan moved on: asked again without the page's doing anything, and it hears nothing when it's the same
    await p.moved(mac: "mac-1")
    check(await soon { mac.trips.count == 2 }, "asked again")
    try? await Task.sleep(nanoseconds: 50_000_000)
    check(told == 1, "the same: nothing to tell")
    await p.closed()
    await p.moved(mac: "mac-1")
    try? await Task.sleep(nanoseconds: 150_000_000)
    let closed = await mac.trips.count
    check(closed == 2, "no page open: nothing asked: \(closed)")
}

await test("Settings behind the eye: a change is made, then all the page shows is as it is after it (26 Dec)") {
    let (p, mac) = await pages()
    await p.moved(mac: "mac-1")
    await p.opened()
    async let a = p.look("/api/q/areas")
    async let b = p.look("/api/q/settings")
    _ = await (a, b)
    await MainActor.run { mac.says["/api/q/areas"] = #"["off"]"# }
    let done = await p.change("area_edit", ["name": "CS", "color": "blue"])
    check(done.status == 200 && done.body.contains(#""command_id":7"#), "all the server said: \(done)")
    let (did, asked) = await (mac.did(1), mac.paths(1).sorted())
    check(did == ["area_edit"] && asked == ["/api/q/areas", "/api/q/settings"], "with all the page shows: \(did) \(asked)")
    let after = await p.look("/api/q/areas")
    let trips = await mac.trips.count
    check(after.body == #"["off"]"# && trips == 2, "there as the page hears it's done: \(after), \(trips) trips")
    await MainActor.run { mac.refuses["area_edit"] = "There's no such tag" }
    let refused = await p.change("area_edit", [:])
    check(refused.status == 422 && refused.body.contains("There's no such tag"), "refused in your Mac's words: \(refused)")
}

await test("Settings behind the eye: what's done while a trip is on its way goes together in the next, in order (26 Dec)") {
    let (p, mac) = await pages()
    await p.moved(mac: "mac-1")
    await p.opened()
    await MainActor.run { mac.holds = true }
    async let first = p.change("area_add", ["name": "CS"])
    check(await soon { mac.trips.count == 1 }, "the first on its way")
    async let second = p.change("area_edit", ["name": "CS", "color": "blue"])
    try? await Task.sleep(nanoseconds: 20_000_000)
    async let third = p.change("undo", ["command_id": 7])
    async let look = p.look("/api/q/areas")
    try? await Task.sleep(nanoseconds: 100_000_000)
    let waiting = await mac.trips.count
    check(waiting == 1, "they wait for it: \(waiting)")
    await mac.go()
    let all = await (first, second, third, look)
    check([all.0, all.1, all.2, all.3].allSatisfy { $0.status == 200 }, "all answered")
    let (trips, did, asked) = await (mac.trips.count, mac.did(1), mac.paths(1))
    check(trips == 2 && did == ["area_edit", "undo"] && asked == ["/api/q/areas"], "together, in order: \(did) \(asked)")
}

await test("a link of a page's opens the app's own: the day, the to-do, its card once the pages have gone (26 Dec)") {
    let place = await Place()
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let todo = s.todos[0]
    await MainActor.run { place.choosing = true; place.tab = .calendar }
    await place.go(to: "/todo?item=\(todo.id)", s, today: "2026-10-19", after: 0)
    let (choosing, tab) = await (place.choosing, place.tab)
    check(!choosing && tab == .todo, "To-do, the eye closed")
    check(await soon { place.todo?.id == todo.id }, "its card")
    await place.go(to: "/?day=2026-10-21", s, today: "2026-10-19", after: 0)
    let (day, there, card) = await (place.day, place.tab, place.todo)
    check(day == "2026-10-21" && there == .calendar && card == nil, "that day on the calendar: \(String(describing: day))")
    await place.go(to: "/inbox", s, today: "2026-10-19", after: 0)
    let inbox = await place.tab
    check(inbox == .inbox, "the Inbox")
    await place.go(to: "/todo?item=999999", s, today: "2026-10-19", after: 0)
    let gone = await (place.tab, place.todo)
    check(gone.0 == .todo && gone.1 == nil, "one that's gone: the list")
}

await test("Settings behind the eye: with your Mac asleep a change says so and what's kept stays, with its time (26 Dec)") {
    let keep = MemoryPages()
    let (p, mac) = await pages(keep)
    await p.moved(mac: "mac-1")
    await p.opened()
    _ = await p.look("/api/q/areas")
    let none = await p.asOf
    check(none == nil, "just said: no time to say")
    await MainActor.run { mac.asleep = true }
    async let one = p.change("area_edit", [:])
    async let other = p.look("/api/q/never-seen")
    let (change, look) = await (one, other)
    check(change.status == 503 && change.body.contains("Your Mac didn't answer. Try again once it's awake."), "said: \(change)")
    check(look.status == 503, "nor what was never told: \(look)")
    let still = await p.look("/api/q/areas")
    check(still.status == 200, "what it told before stays")
    let asOf = await p.asOf
    check(asOf != nil && abs(asOf!.timeIntervalSince(Clock.now())) < 5, "said when it's from: \(String(describing: asOf))")
    // iCloud out of reach: its words
    await MainActor.run { mac.asleep = false; mac.refusing = "Your iPhone is offline." }
    let offline = await p.change("area_edit", [:])
    check(offline.body.contains("Your iPhone is offline."), "why: \(offline)")
    await MainActor.run { mac.refusing = nil }
    _ = await p.change("area_edit", [:])
    let back = await p.asOf
    check(back == nil, "back: nothing to say")
}

await test("Settings behind the eye: another Mac's, or another iCloud account's, are never shown (26 Dec)") {
    let keep = MemoryPages()
    keep.kept = KeptPages(mac: "mac-1", answers: ["/api/q/areas": .init(body: "[1]", at: Clock.now(), wanted: Clock.now())])
    let (p, mac) = await pages(keep)
    await MainActor.run { mac.says["/api/q/areas"] = #"["two"]"# }
    await p.moved(mac: "mac-2")
    await p.opened()
    let other = await p.look("/api/q/areas")
    check(other.body == #"["two"]"# && keep.kept?.mac == "mac-2", "asked of this one: \(other)")
    await p.forget()
    check(keep.kept?.answers.isEmpty == true, "signed in as someone else: none kept")
    // an answer still on its way from before is not the new one's
    await MainActor.run { mac.holds = true }
    async let late = p.look("/api/q/areas")
    _ = await soon { mac.trips.count == 2 }
    await p.moved(mac: "mac-3")
    await mac.go()
    _ = await late
    check(keep.kept?.answers.isEmpty != false, "not kept as the new Mac's: \(String(describing: keep.kept))")
}

await test("Settings behind the eye: asked for as the eye opens, so a page is there before you open it (26 Dec)") {
    let keep = MemoryPages()
    let old = Clock.now().addingTimeInterval(-4 * 86400)
    keep.kept = KeptPages(mac: "mac-1", answers: ["/api/q/item?id=5": .init(body: "{}", at: old, wanted: Clock.now().addingTimeInterval(-3600)),
                                                  "/api/q/item?id=1": .init(body: "{}", at: old, wanted: old)])
    let (p, mac) = await pages(keep)
    await p.warm(for: "mac-1", today: "2026-10-19")
    check(await soon { mac.trips.count == 1 }, "asked")
    let asked = await mac.paths(0)
    check(Set(asked).isSuperset(of: ["/api/q/settings", "/api/q/areas", "/api/q/calendar?start=2026-10-19&days=1"]),
          "what Settings opens with: \(asked)")
    check(!asked.contains { $0.contains("project") || $0.contains("rule") || $0.contains("insights") },
          "nothing of the pages that are the Mac's alone (28 Dec): \(asked)")
    check(asked.contains("/api/q/item?id=5") && !asked.contains("/api/q/item?id=1"), "and what you looked at lately, not days ago")
    check(await soon { keep.kept?.answers["/api/q/areas"] != nil }, "kept")
    check(keep.kept?.answers["/api/q/item?id=1"] == nil, "what nobody asked for in days: let go")
    await p.warm(for: "mac-1", today: "2026-10-19")
    try? await Task.sleep(nanoseconds: 150_000_000)
    let trips = await mac.trips.count
    check(trips == 1, "opened again right after: nothing new to ask: \(trips)")
}

await test("Settings behind the eye goes with the plan: asked of its Mac, again as it moves on, gone with the account (26 Dec)") {
    let zone = MemoryZone(), keep = MemoryPages()
    zone.macSaves(fixture)
    let phone = await Phone(store: zone, keep: MemoryKeep(), pages: keep)
    await phone.signedIn(as: "me")
    await phone.refresh()
    let pages = await phone.pages
    await pages.opened()
    async let tags = pages.look("/api/q/areas")
    func asked(_ n: Int) async -> LinkRecord? {
        for _ in 0..<400 {
            let all = zone.commands.filter { $0.fields["name"] == "page" }
            if all.count >= n { return all.last }
            try? await Task.sleep(nanoseconds: 5_000_000)
        }
        return nil
    }
    guard let first = await asked(1) else { return check(false, "asked of the Mac") }
    check(first.name.hasSuffix("@mac-1"), "of the Mac whose plan shows: \(first.name)")
    zone.macAnswers(first, answer: ["did": [], "answers": [["status": 200, "body": #"["a"]"#]]])
    await phone.refresh()
    let said = await tags
    check(said.body == #"["a"]"#, "answered: \(said)")
    check(phone.sent.isEmpty, "a question: nothing waits on the calendar")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:20"; $0["made_utc"] = nil; $0["generation"] = 99 })
    await phone.refresh()
    check(await asked(1) != nil, "your Mac's Friday changed: asked again")
    await phone.signedIn(as: "someone else")
    check(keep.kept?.answers.isEmpty != false, "another account: gone")
}

await test("Try elsewhere, as the Mac's: which blocks offer it, its answer in the Mac's words (17 Dec)") {
    // the user chose the Mac's Try elsewhere for the phone (web/src/plan/Elsewhere.tsx, BlockPopover.tsx)
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: changed { json in
        json["rules"] = ["wind_down": "Wind down before bed", "spread": "Spread work over the week"]
    }))!)!
    var work = s.plan.blocks.first { $0.isWork && !$0.isFixed && $0.state == nil }!
    check(Elsewhere.offered(work), "planned work")
    let event = s.day("2026-10-19").first { $0.isFixed }!
    check(!Elsewhere.offered(event), "not an event")
    work.look = "sitting"
    check(!Elsewhere.offered(work), "not what you timed")
    work.look = nil; work.state = "missed"
    check(!Elsewhere.offered(work), "not a block missed")
    let json = #"{"key": "T1@2026-10-19T09:00", "to_start": "2026-10-20T14:00", "to_end": null, "wall": null, "difference": {"wind_down": 120, "spread": -30, "focus": 0}, "total": 90, "note": null}"#
    let found = try JSONDecoder.snake.decode(Elsewhere.Found.self, from: Data(json.utf8))
    check(Elsewhere.cost(found, s.words, today: "2026-10-19") == "Tue 2pm costs 0.9 points more:", Elsewhere.cost(found, s.words, today: "2026-10-19"))
    check(Elsewhere.lines(found, rules: s.rules ?? [:]).map { "\($0.0) \($0.1)" } == ["Wind down before bed +1.2", "Spread work over the week -0.3"],
          "by each rule's sentence, the biggest first: \(Elsewhere.lines(found, rules: s.rules ?? [:]))")
    check(Elsewhere.movedEnd(found, length: 120) == "2026-10-20T16:00", "where it would end: its length on")
    var free = found
    free.total = 0
    check(Elsewhere.cost(free, s.words, today: "2026-10-19") == "Tue 2pm costs no more.", "no more")
    var none = found
    none.toStart = nil; none.wall = "its deadline"
    check(Elsewhere.nowhere(none) == "Nowhere else it can go (its deadline).", "a wall")
    none.wall = nil
    check(Elsewhere.nowhere(none) == "Nowhere else is better.", "nowhere better")
    none.note = "It's under way: nothing left to move."
    check(Elsewhere.nowhere(none) == "It's under way: nothing left to move.", "the server's note")
    check(Elsewhere.lines(found, rules: [:]).first?.0 == "wind down", "a rule it has no sentence for: its name in words")
}

await test("other ways, found one at a time as the Mac finds them, said in its words (17 Dec)") {
    // the user chose the Mac's Other ways for the phone (web/src/plan/finding.ts, OtherWays.tsx)
    let json = #"{"way": {"weights": {"spread": 1.5}, "seed": 1, "summary": "Mornings kept for schoolwork", "blocks": [], "hours": 12.5, "sessions": 9, "late": {"Essay": 1.5}, "rule_totals": {"spread": 40}, "signature": "a"}, "tries": 6, "wanted": 2}"#
    let one = try JSONDecoder.snake.decode(OtherWays.OneWay.self, from: Data(json.utf8))
    check(one.way?.summary == "Mornings kept for schoolwork" && one.way?.ruleTotals["spread"] == 40 && one.tries == 6, "read")
    let way = one.way!
    check(OtherWays.tags(way) == ["12.5 h", "9 sittings", "1 late"], "\(OtherWays.tags(way))")
    var calm = way; calm.late = [:]
    check(OtherWays.tags(calm).last == "nothing late", "nothing late")
    let t0 = Date(timeIntervalSince1970: 0)
    var f = OtherWays.Finding(began: t0)
    check(OtherWays.heading(f, now: t0) == ("Planning your week two more ways. Each shows here as it's ready.", nil), "at first")
    check(OtherWays.slots(f, now: t0.addingTimeInterval(12)).map(\.line) == ["Planning way 1… 12s", "Next"], "the first planning")
    f = f.found(way, tries: 6, wanted: 2, now: t0.addingTimeInterval(30))
    check(f.ways.count == 1 && f.tried == 1 && f.state == .planning && f.lastSeconds == 30, "one found: \(f)")
    check(OtherWays.heading(f, now: t0.addingTimeInterval(31)).0 == "Planning your week two more ways, about 30s each. 1 of 2 ready.",
          OtherWays.heading(f, now: t0.addingTimeInterval(31)).0)
    check(OtherWays.heading(f, now: t0.addingTimeInterval(31)).1 == "You can close this: the ways keep coming while it's closed.", "the note")
    f = f.found(way, tries: 6, wanted: 2, now: t0.addingTimeInterval(60))  // the same way again: not kept
    check(f.ways.count == 1 && f.tried == 2, "the same way again: not kept")
    check(OtherWays.slots(f, now: t0.addingTimeInterval(65)).last?.line == "Planning way 2… 5s, another try: the last came out like yours",
          "\(OtherWays.slots(f, now: t0.addingTimeInterval(65)).map(\.line))")
    var other = way; other.signature = "b"
    f = f.found(other, tries: 6, wanted: 2, now: t0.addingTimeInterval(90))
    check(f.ways.count == 2 && f.state == .done, "two: done")
    check(OtherWays.heading(f, now: t0.addingTimeInterval(91)).0 == "Two other ways to plan your week.", "done")
    var none = OtherWays.Finding(began: t0)
    for n in 1...6 { none = none.found(nil, tries: 6, wanted: 2, now: t0.addingTimeInterval(Double(n) * 30)) }
    check(none.state == .done && OtherWays.heading(none, now: t0).0 == "No other way would change much.", "none")
    check(OtherWays.Finding(began: t0).stopped().state == .stopped, "stopped")
}

await test("a block dragged on the phone stays within the day's hours, as the Mac's column keeps it (18 Dec)") {
    // task 15: the paper at 11–11:30pm dragged an hour later went to 12am the next morning, off the day, pinned in sleep
    let day = Day.Axis(start: 420, end: 1440)  // 7am to midnight
    check(Day.clamped(60, start: 1380, end: 1410, axis: day) == 30, "an hour later from 11pm: to the day's end, 11:30")
    check(Day.clamped(60, start: 1020, end: 1080, axis: day) == 60, "room for it: as dragged")
    check(Day.clamped(-120, start: 480, end: 540, axis: day) == -60, "earlier than the day's first hour: to it")
    check(Day.clamped(-30, start: 420, end: 480, axis: day) == 0, "at its start already: stays")
    // an edge: the start no later than a quarter hour before the end, the end within the day
    check(Day.clamped(90, edge: .top, start: 1380, end: 1410, axis: day) == 15, "its start: a quarter hour short of its end")
    check(Day.clamped(60, edge: .bottom, start: 1380, end: 1410, axis: day) == 30, "its end: the day's end")
    check(Day.clamped(-60, edge: .bottom, start: 1380, end: 1410, axis: day) == -15, "its end: a quarter hour after its start")
}

await test("every tap goes with its time: a Start, Stop, meal, nap or sleep tap the Mac gets late counts from it (18 Dec)") {
    // the audit for "every action instant": the phone never sent when you tapped, so a late command counted from when
    // the Mac got it. Its time, to the second, in Friday's zone (the snapshot's), as the Mac reads a tap (moment_said)
    let (phone, zone) = await linked()
    let tz = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!.timezone
    let tap = Date(timeIntervalSince1970: 1_792_421_123)  // a moment, to the second
    let local = Words.localSeconds(tz, at: tap)
    check(local.count == 19 && local.hasSuffix(":23"), "to the second: \(local)")
    Clock.hold(tap)
    defer { Clock.hold(nil) }
    @MainActor func sent(_ name: String) -> [String: Any] {  // the latest of its name, in the order sent (the zone's is by id)
        let input = phone.sent.last { $0.name == name }?.input ?? "{}"
        return (try? JSONSerialization.jsonObject(with: Data(input.utf8)) as? [String: Any]) ?? [:]
    }
    await phone.start(1, "History essay")
    check(sent("start")["at"] as? String == local, "Start: \(sent("start"))")
    await phone.startAlongside(2, "Reading")
    check(zone.commands.filter { $0.fields["name"] == "start" }.allSatisfy { $0.fields["input"]?.contains(local) == true }, "Alongside")
    await phone.stop(done: false)
    check(sent("stop")["at"] as? String == local, "Stop: \(sent("stop"))")
    await phone.stop(done: false, at: "2026-10-19T09:15")
    check(sent("stop")["at"] as? String == "2026-10-19T09:15", "Forgot to stop?: the time you chose, to the minute")
    for (name, tapIt) in [("meal_start", { await phone.mealStart("lunch") }), ("meal_end", { await phone.mealEnd() }),
                          ("sleep_mark", { await phone.sleepMark("done") }), ("nap_start", { await phone.napStart() }),
                          ("nap_end", { await phone.napEnd() })] as [(String, () async -> Void)] {
        await tapIt()
        check(sent(name)["at"] as? String == local, "\(name): \(sent(name))")
    }
}

await test("Pause and Switch on the phone leave no hole: what was timed shows as timed, at once (18 Dec)") {
    // the audit for "every action instant": a pause left a hole until the Mac's sitting came; Switch left the timers
    // alongside running until the Mac's answer. As the Mac's Start stops the rest (progress.py start)
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!  // History essay since 9
    s.alongside = [Snapshot.Timer(itemId: 5, title: "Call the bank", started: "2026-10-19T09:10", minutes: 0)]
    func sitting(_ t: Snapshot, _ item: Int) -> Snapshot.Block? {
        t.day("2026-10-19").first { $0.look == "sitting" && $0.itemId == item }
    }
    let paused = Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T09:40"), to: s, local: -1)
    check(paused.timer?.itemId == 5 && paused.alongside?.isEmpty == true,
          "the main timer stopped; the one alongside goes on as the main one, as the Mac's Now bar has it")
    check(sitting(paused, 1).map { "\($0.start)–\($0.end)" } == "2026-10-19T09:00–2026-10-19T09:40",
          "its sitting at once: \(String(describing: sitting(paused, 1)))")
    let one = Phone.apply(.stopped(itemId: 5, done: false, at: "2026-10-19T09:40"), to: s, local: -1)
    check(one.timer?.itemId == 1 && sitting(one, 5)?.start == "2026-10-19T09:10", "one alongside: its own sitting")
    let switched = Phone.apply(.started(itemId: 4, title: "Huge report", at: "2026-10-19T09:50"), to: s, local: -1)
    check(switched.timer?.itemId == 4 && (switched.alongside ?? []).isEmpty, "Switch: the rest stop at once")
    check(sitting(switched, 1)?.end == "2026-10-19T09:50" && sitting(switched, 5)?.end == "2026-10-19T09:50",
          "each a sitting, to the switch")
    let again = Phone.apply(.stopped(itemId: nil, done: false, at: nil), to: s, local: -1)
    check(again.timer?.itemId == 5 && sitting(again, 1) == nil, "no time said (an older send): no sitting guessed")
}

await test("a meal's routine started on the phone is that meal eaten, at once, as the Mac takes it (18 Dec)") {
    // the audit: Start on Lunch timed "Lunch" until the Mac answered that it's lunch eaten (progress.py meal_of)
    let zone = MemoryZone()
    zone.macSaves(changed { json in
        json["meals"] = ["on": true, "days": [], "routines": ["lunch": 5]] as [String: Any]
    })
    let phone = Phone(store: zone)
    await phone.refresh()
    let timer = phone.shown?.timer?.itemId
    await phone.start(5, "Call the bank")  // today's lunch routine, as the Mac says (its item 5 here)
    check(phone.shown?.meals?.eating?.kind == "lunch", "eating lunch at once: \(String(describing: phone.shown?.meals?.eating))")
    check(phone.shown?.timer?.itemId == timer, "no timer on it: \(String(describing: phone.shown?.timer))")
    check(zone.commands.contains { $0.fields["name"] == "start" }, "sent as a Start, which the Mac makes a meal")
    await phone.start(4, "Huge report")  // not a meal's: a timer, as before
    check(phone.shown?.timer?.itemId == 4, "other work: timed")
}

await test("deleting what you time stops its timer, and skipping an event's time takes it off, at once (18 Dec)") {
    // the audit for "every action instant": a delete left its timer running until the Mac answered; a skipped event
    // time stayed on the calendar (the skip took blocks by key, an event's time isn't one)
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!  // History essay timed
    s.alongside = [Snapshot.Timer(itemId: 5, title: "Call the bank", started: "2026-10-19T09:10", minutes: 0)]
    let gone = Phone.apply(.dropped(itemId: 1), to: s, local: -1)
    // 23 Dec, the audit: the other stayed "alongside" nothing, and the Now bar, which reads the main timer, said you're free
    check(gone.timer?.itemId == 5 && gone.alongside?.isEmpty == true, "its timer stopped, the other goes on as the main one")
    if case .timing(5, _, _, _) = Day.now(gone, at: "2026-10-19T09:41") {} else { check(false, "the Now bar times it") }
    check(Phone.apply(.dropped(itemId: 5), to: s, local: -1).alongside?.isEmpty == true, "one alongside, stopped")
    let event = s.day("2026-10-19").first { $0.isFixed }!
    let skipped = Phone.apply(.skipped(key: event.key, itemId: event.itemId), to: s, local: -1)
    check(!skipped.day("2026-10-19").contains { $0.itemId == event.itemId }, "the event's time off at once: \(event.title)")
    check(skipped.day("2026-10-19").count == s.day("2026-10-19").count - 1, "only that")
}

await test("done on the phone keeps what's behind you of it, as the Mac's plan does (18 Dec)") {
    // the audit for "every action instant": Done took every block of it off at once, this morning's too, until the
    // Mac's plan put the past back
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    let essay = s.plan.blocks.filter { $0.itemId == 1 }.sorted { $0.start < $1.start }
    guard let first = essay.first else { return check(false, "the fixture's essay blocks") }
    let at = Words.shifted(first.start, by: 30)  // half an hour into its first block
    let done = Phone.apply(.done(itemId: 1, at: at), to: s, local: -1)
    let kept = done.plan.blocks.filter { $0.itemId == 1 }
    check(kept.map(\.key) == [first.key], "the block begun before it was done stays; later ones go: \(kept.map(\.key))")
    check(!done.todos.contains { $0.id == 1 }, "off the list")
    check(Phone.apply(.done(itemId: 1), to: s, local: -1).plan.blocks.allSatisfy { $0.itemId != 1 }, "no time said: as before")
}

await test("timers on the phone as on the Mac: the one alongside goes on as the main one, and no more than three (18 Dec)") {
    // the audit for "every action instant": with only a timer alongside left, the phone's Now bar showed nothing of it
    // (the Mac's makes the last alongside the main timer, now/instant.ts stopped); a fourth timer showed, then the Mac
    // refused it ("3 things are being timed already; stop one first")
    var s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    s.alongside = [Snapshot.Timer(itemId: 5, title: "Call the bank", started: "2026-10-19T09:10", minutes: 0),
                   Snapshot.Timer(itemId: 4, title: "Huge report", started: "2026-10-19T09:20", minutes: 0)]
    let paused = Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T09:40"), to: s, local: -1)
    check(paused.timer?.itemId == 4 && paused.alongside?.map(\.itemId) == [5], "the last alongside: the main one now")
    check(Day.now(paused, at: "2026-10-19T09:41") == .timing(itemId: 4, title: "Huge report", since: "2026-10-19T09:20",
          block: nil) || { if case .timing(4, _, _, _) = Day.now(paused, at: "2026-10-19T09:41") { return true }; return false }(),
          "the Now bar times it")
    let zone = MemoryZone()
    zone.macSaves(changed { json in
        json["alongside"] = [["item_id": 5, "title": "Call the bank", "started": "2026-10-19T09:10", "minutes": 0],
                             ["item_id": 4, "title": "Huge report", "started": "2026-10-19T09:20", "minutes": 0]]
    })
    let phone = Phone(store: zone)
    await phone.refresh()
    await phone.startAlongside(6, "Laundry")
    check(!zone.commands.contains { $0.fields["name"] == "start" }, "a fourth: not sent")
    check(phone.said?.message == "3 things are being timed already; stop one first" && phone.said?.ok == false,
          "said at once, in the Mac's words: \(String(describing: phone.said))")
    check(phone.shown?.alongside?.count == 2, "nothing more timed")
}

await test("another way picked on the phone shows at once, before the Mac's plan comes (18 Dec)") {
    // the audit for "every action instant": Pick this changed nothing on the phone until the Mac's next snapshot; the
    // Mac's shows the way's blocks at once (OtherWays.tsx usePick, setGhosts)
    let s = Snapshot.read(LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!)!
    var block = s.plan.blocks.first { $0.itemId == 1 }!
    block.key = "T1@2026-10-19T14:00"; block.start = "2026-10-19T14:00"; block.end = "2026-10-19T16:00"
    let picked = Phone.apply(.pickedWay(seed: 2, blocks: [block]), to: s, local: -1)
    check(picked.plan.blocks.contains { $0.key == "T1@2026-10-19T14:00" }, "the way's block, at once")
    check(!picked.plan.blocks.contains { $0.key != block.key && $0.start >= "2026-10-19T14:00" && $0.start < "2026-10-19T16:00" },
          "in its place, not beside the plan's")
    check(picked.plan.blocks.filter { $0.start < "2026-10-19T14:00" } == s.plan.blocks.filter { $0.start < "2026-10-19T14:00" },
          "what's before it, as it was")
    check(Change.pickedWay(seed: 2, blocks: [block]).showsOnPlan, "kept until the Mac's plan with it comes")
    let kept = try JSONDecoder().decode(Change.self, from: JSONEncoder().encode(Change.pickedWay(seed: 2, blocks: [block])))
    check(kept == .pickedWay(seed: 2, blocks: [block]), "kept with what wasn't answered yet, across a launch")
}

// MARK: - glances: the Lock Screen's live timer and the widgets (20 Dec, approved: UI/goals-4-2/index.html)

let nine = Words.date("2026-10-19T09:00", in: ny)!

await test("glance: timing, its count from this sitting, the ring toward its estimate, what's next (20 Dec)") {
    let g = Glance.of(snapshotOf(fixture), at: at93947)
    check(g.kind == .timing && g.itemId == 1 && g.title == "History essay" && g.preset == "Assignment", "timing: \(g)")
    check(g.sittingFrom == nine && g.ringFrom == nine && g.ringTo == nine.addingTimeInterval(2 * 3600), "9am to 11am: \(g)")
    check(abs((g.fraction(at: at93947) ?? 0) - 2387.0 / 7200) < 0.0001, "39:47 of 2h: \(String(describing: g.fraction(at: at93947)))")
    check(g.more == 0, "one timer")
    check(g.then.map(\.title) == ["Call the bank", "Chem lab", "Late show"] && g.then.map(\.at) ==
          ["2026-10-19T11:00", "2026-10-19T13:00", "2026-10-20T00:30"], "the next three: \(g.then)")
    check(g.then.map(\.isEvent) == [false, true, true], "the lab and the show are events")
}

await test("glance: the newest of several timers, \"+2\", and past its estimate the ring goes on (20 Dec)") {
    let g = Glance.of(snapshotOf(threeTimed), at: at93947)
    check(g.kind == .timing && g.itemId == 5 && g.more == 2, "the newest, two more: \(g)")
    check((g.fraction(at: at93947) ?? 0) > 1.3, "19:47 of 15m, past it: \(String(describing: g.fraction(at: at93947)))")
    check(!g.then.contains { [1, 4, 5].contains($0.title == "Call the bank" ? 5 : 0) }, "what's timed isn't next")
}

await test("glance: what was done before this sitting counts toward the ring; no length, no ring (20 Dec)") {
    let before = Glance.of(snapshotOf(changed { json in
        json["todos"] = (json["todos"] as! [[String: Any]]).map { t in
            var t = t; if t["id"] as? Int == 1 { t["done_min"] = 30; t["remaining_min"] = 90 }; return t
        }
    }), at: at93947)
    check(before.sittingFrom == nine && before.ringFrom == nine.addingTimeInterval(-1800), "the ring from 8:30: \(before)")
    check(abs((before.fraction(at: at93947) ?? 0) - (1800 + 2387.0) / 7200) < 0.0001, "1:09:47 of 2h")
    let open = Glance.of(snapshotOf(changed { json in
        json["todos"] = (json["todos"] as! [[String: Any]]).map { t in var t = t; if t["id"] as? Int == 1 { t["amount"] = "open" }; return t }
    }), at: at93947)
    check(open.kind == .timing && open.ringTo == nil && open.fraction(at: at93947) == nil, "no length to fill: \(open)")
}

await test("glance: not timing, what's on until when; free, what's next; nothing ahead, nothing (20 Dec)") {
    let still = snapshotOf(changed { $0["timer"] = NSNull() })
    let on = Glance.of(still, at: at93947)
    check(on.kind == .on && on.title == "History essay" && on.at == "2026-10-19T11:00", "on until 11am: \(on)")
    check(on.then.first?.title == "Call the bank", "then the bank")
    let free = Glance.of(still, at: Words.date("2026-10-19T11:30", in: ny)!)
    check(free.kind == .next && free.title == "Chem lab" && free.at == "2026-10-19T13:00" && free.isEvent, "next: \(free)")
    check(free.atDate == Words.date("2026-10-19T13:00", in: ny) && on.atDate == Words.date("2026-10-19T11:00", in: ny), "its moment")
    check(free.then.map(\.title) == ["Late show"], "then the show: \(free.then)")
    let late = Glance.of(still, at: Words.date("2026-10-20T03:00", in: ny)!)
    check(late.kind == .nothing && late.title.isEmpty && late.then.isEmpty, "nothing ahead: \(late)")
}

await test("glance: a break day says its list, as the Now bar does (20 Dec)") {
    let away: [String: Any] = ["id": 1, "name": "Long weekend", "mode": "light", "day_n": 1, "days": 3, "work_min": 120,
                               "keep_sleep": false, "things": 2, "ticked": 1]
    let things: [[String: Any]] = [
        ["item_id": 1, "title": "History essay", "area": NSNull(), "preset": "Assignment", "ticked": true, "done": false, "timed_min": 30],
        ["item_id": 2, "title": "Reading", "area": NSNull(), "preset": "Reading", "ticked": false, "done": false, "timed_min": 0]]
    let day: [String: Any] = ["date": "2026-10-19", "cap_hours": 10.0, "bedtime": "2026-10-19T22:00",
                              "core": "2026-10-19T23:00", "wake": "2026-10-20T07:30", "vacation": away]
    let s = snapshotOf(changed { json in
        json["timer"] = NSNull()
        json["days"] = [day]
        json["break_days"] = [["date": "2026-10-19", "vacation": away, "items": things] as [String: Any]]
    })
    let g = Glance.of(s, at: at93947)
    check(g.kind == .breakDay && g.title == "Long weekend" && g.line == "1 thing to do today", "the day's list: \(g)")
    // 24 Dec, the audit: past midnight the break was over, while the Mac's Now bar and the phone's own said it's on
    let late = Glance.of(s, at: Words.date("2026-10-20T02:30", in: s.timezone)!)
    check(late.kind == .breakDay && late.title == "Long weekend", "2:30am is still the evening's day: \(late)")
    check(Glance.of(s, at: Words.date("2026-10-20T04:00", in: s.timezone)!).kind != .breakDay, "and over once your day starts")
    check(Glance.of(s, at: Words.date("2026-10-19T02:00", in: s.timezone)!).kind != .breakDay, "nor on yet the night before")
}

await test("glance: it wears Friday's theme, not only the phone's (20 Dec, the user)") {
    let look = { (theme: String) -> [String: Any] in
        ["theme": theme, "accent_hue": 255, "blocks": "Soft", "head_font": "Serif", "head_weight": "Bold", "hours": "Waking",
         "deadlines": "Chips", "todo_rows": "Compact"]
    }
    check(Glance.dark(snapshotOf(changed { $0["look"] = look("Dark") })) == true, "Dark")
    check(Glance.dark(snapshotOf(changed { $0["look"] = look("Light") })) == false, "Light")
    check(Glance.dark(snapshotOf(changed { $0["look"] = look("Match system") })) == nil, "as the phone is")
    check(Glance.dark(snapshotOf(fixture)) == nil, "no look said: as the phone is")
}

await test("glance: what's timed, what's on and what's next wear their paint, an event its own (20 Dec)") {
    let s = snapshotOf(fixture)
    let g = Glance.of(s, at: at93947)
    check(g.shade == s.shade(area: nil, preset: "Assignment"), "the essay's kind's paint: \(g.shade)")
    check(g.then.map(\.shade) == [s.shade(area: nil, preset: "Errand"), .pigment("graphite"), .pigment("graphite")]
          || g.then[1].shade == s.shade(of: s.plan.fixed.compactMap(Snapshot.block(of:)).first { $0.title == "Chem lab" }!),
          "the bank its kind's, the lab its own: \(g.then.map(\.shade))")
}

await test("live timer: what it carries, from what's timed; nothing when nothing is (20 Dec)") {
    let s = snapshotOf(fixture)
    let t = TimerState.of(s, at: at93947)
    check(t?.itemId == 1 && t?.title == "History essay" && t?.shade == s.shade(area: nil, preset: "Assignment"), "what: \(String(describing: t))")
    check(t?.sittingFrom == nine && t?.ringFrom == nine && t?.ringTo == nine.addingTimeInterval(7200) && t?.more == 0, "when")
    check(t?.nextTitle == "Call the bank" && t?.nextAt == "2026-10-19T11:00", "then the bank at 11am")
    check(t?.look == .standard && t?.look.theme == "Match system" && t?.look.accentHue == 255, "no look said: as the phone is, Friday's navy")
    let dark = TimerState.of(snapshotOf(changed { $0["look"] = ["theme": "Dark", "accent_hue": 30, "blocks": "Soft", "head_font": "Serif",
        "head_weight": "Bold", "hours": "Waking", "deadlines": "Chips", "todo_rows": "Compact"] }), at: at93947)
    check(dark?.look.theme == "Dark" && dark?.look.accentHue == 30 && dark?.look.headFont == "Serif", "Friday's Dark, accent, face: \(String(describing: dark))")
    check(TimerState.of(snapshotOf(changed { $0["timer"] = NSNull() }), at: at93947) == nil, "nothing timed: no live timer")
    let three = TimerState.of(snapshotOf(threeTimed), at: at93947)
    check(three?.itemId == 5 && three?.more == 2, "the newest, +2")
}

await test("widgets' timeline: now, and each moment what they show changes (20 Dec)") {
    let s = snapshotOf(changed { $0["timer"] = NSNull() })
    let feed = GlanceFeed.make(s, from: at93947, hours: 6)
    let at = { (local: String) in Words.date(local, in: ny)! }
    check(feed.entries.first?.date == at93947, "from now: \(String(describing: feed.entries.first?.date))")
    check(feed.entries.map(\.date) == feed.entries.map(\.date).sorted() && Set(feed.entries.map(\.date)).count == feed.entries.count,
          "in order, each moment once")
    for moment in ["2026-10-19T11:00", "2026-10-19T11:15", "2026-10-19T13:00", "2026-10-19T15:00"] {
        check(feed.entries.contains { $0.date == at(moment) }, "a change at \(moment)")
    }
    check(!feed.entries.contains { $0.date > at93947.addingTimeInterval(6 * 3600) }, "within its hours")
    for entry in feed.entries { check(entry.glance == Glance.of(s, at: entry.date), "as Glance says at \(entry.date)") }
    check(feed.entries.first { $0.date == at("2026-10-19T11:15") }?.glance.title == "Chem lab", "free at 11:15: the lab next")
    let timing = GlanceFeed.make(snapshotOf(fixture), from: at93947, hours: 6)
    check(timing.entries.contains { $0.date == at("2026-10-19T11:00") }, "the estimate runs out at 11am")
    check(timing.entries.contains { $0.date > at("2026-10-19T11:00") && $0.date <= at("2026-10-19T11:15") } , "past it, it goes on")
    check(timing.look == .standard, "its Appearance")
}

/// The fixture, nothing timed, its Chem lab (1pm to 3pm on the 19th) changed.
func withLab(_ edit: @escaping (inout [String: Any]) -> Void, also: [[String: Any]] = [], timed: Bool = false) -> Snapshot {
    snapshotOf(changed { json in
        if !timed { json["timer"] = NSNull() }
        var plan = json["plan"] as! [String: Any]
        plan["fixed"] = (plan["fixed"] as! [[String: Any]]).map { given -> [String: Any] in
            var e = given
            if e["title"] as? String == "Chem lab" { edit(&e) }
            return e
        } + also
        json["plan"] = plan
    })
}

await test("now and next: never an event you hid, aren't going to, or a break pauses (23 Dec, the last audit)") {
    let at = { (local: String) in Words.date(local, in: ny)! }
    let off: [(String, (inout [String: Any]) -> Void)] = [
        ("one you're not going to", { $0["left_out"] = "skipped" }), ("one a break pauses", { $0["left_out"] = "paused" }),
        // (one on a calendar you hid that counts as busy ends your free time, unnamed: its own test, 24 Dec)
        ("a hidden calendar's", { $0["calendar"] = "Clubs"; $0["hidden_calendar"] = "Clubs"; $0["left_out"] = "calendar" }),
        ("one your filter hides", { $0["filtered"] = true })]
    for (what, edit) in off {
        let s = withLab(edit)
        let before = Glance.of(s, at: at("2026-10-19T11:30"))
        check(before.title == "Late show" && !before.then.contains { $0.title == "Chem lab" }, "\(what): not next: \(before)")
        check(s.nextAfter("2026-10-19T11:30", besides: [])?.title == "Late show", "\(what): not the Now sheet's next")
        let during = Glance.of(s, at: at("2026-10-19T13:30"))
        check(during.kind == .next && during.title == "Late show", "\(what): not on now: \(during)")
        if case .free(let next) = Day.now(s, at: "2026-10-19T13:30") { check(next?.title != "Chem lab", "\(what): free") }
        else { check(false, "\(what): the Now bar has it on: \(Day.now(s, at: "2026-10-19T13:30"))") }
        check(!GlanceFeed.make(s, from: at93947).entries.contains { $0.date == at("2026-10-19T13:00") }, "\(what): no change at 1pm")
        let timing = withLab(edit, timed: true)
        check(!Glance.of(timing, at: at93947).then.contains { $0.title == "Chem lab" }, "\(what): not after what's timed")
    }
}

await test("an event whose time stays yours neither ends your free time nor is next, as on the Mac (24 Dec, the user's answer)") {
    // One you work through, or marked free, and the others the Mac plans over. The phone had it next on purpose; the Mac's
    // Now bar goes past it (tests/commands/test_now_as_the_plan_has_it.py), and shows it as on now while nothing else is.
    let at = { (local: String) in Words.date(local, in: ny)! }
    for why in ["through", "free", "reminder", "calendar"] {
        let s = withLab { $0["left_out"] = why }
        let before = Glance.of(s, at: at("2026-10-19T11:30"))
        check(before.title == "Late show" && !before.then.contains { $0.title == "Chem lab" }, "\(why): the widgets' next: \(before)")
        check(s.nextAfter("2026-10-19T11:30", besides: [])?.title == "Late show", "\(why): the Now sheet's next")
        if case .free(let next) = Day.now(s, at: "2026-10-19T11:30") { check(next == nil, "\(why): free until \(next?.start ?? "-")") }  // the show is after midnight
        else { check(false, "\(why): free at 11:30: \(Day.now(s, at: "2026-10-19T11:30"))") }
        let during = Glance.of(s, at: at("2026-10-19T13:30"))
        check(during.kind == .on && during.title == "Chem lab" && during.then.first?.title == "Late show", "\(why): still on: \(during)")
        // the Lock Screen's timer, with the 11am block timed too: past the lab, to the show
        let timing = withLab({ $0["left_out"] = why }, timed: true)
        check(!Glance.of(timing, at: at93947).then.contains { $0.title == "Chem lab" }, "\(why): not after what's timed")
        check(TimerState.of(timing, at: at("2026-10-19T12:30"))?.nextTitle == "Late show", "\(why): the Lock Screen's then")
        // the widgets still change as it begins and ends, to say it's on
        let moments = GlanceFeed.make(s, from: at93947).entries.map(\.date)
        check(moments.contains(at("2026-10-19T13:00")) && moments.contains(at("2026-10-19T15:00")), "\(why): on, then over")
    }
    // Friday would give it to work, and you had marked it free: its time is yours either way
    let asked = withLab { $0["left_out"] = "free"; $0["gives_way_to"] = "Essay" }
    check(asked.nextAfter("2026-10-19T11:30", besides: [])?.title == "Late show", "marked free, with a suggestion on it")
    // your calendar still draws it, its look as before
    let drawn = withLab { $0["left_out"] = "through" }.day("2026-10-19").first { $0.title == "Chem lab" }
    check(drawn?.held == "open" && drawn?.isFixed == true, "drawn as before: \(String(describing: drawn))")
}

await test("one that takes your time still ends it, and comes first while both are on (24 Dec)") {
    let at = { (local: String) in Words.date(local, in: ny)! }
    let lab = ((fixture["plan"] as! [String: Any])["fixed"] as! [[String: Any]]).first { $0["title"] as? String == "Chem lab" }!
    let plain = withLab { _ in }
    check(plain.nextAfter("2026-10-19T11:30", besides: [])?.title == "Chem lab", "an event as it is: next")
    if case .free(let next) = Day.now(plain, at: "2026-10-19T11:30") { check(next?.title == "Chem lab", "and ends free time") }
    let proposed = withLab { $0["gives_way_to"] = "Essay" }  // not decided yet: still yours to go to
    check(proposed.nextAfter("2026-10-19T11:30", besides: [])?.title == "Chem lab", "one Friday only suggests giving to work")
    // a talk at 2pm, inside the lab you work through from 1 to 3
    let talk = lab.merging(["id": 9003, "title": "Talk", "start": "2026-10-19T14:00", "end": "2026-10-19T14:30"]) { $1 }
    let both = withLab({ $0["left_out"] = "through" }, also: [talk])
    let early = Glance.of(both, at: at("2026-10-19T11:30"))
    check(early.title == "Talk" && early.at == "2026-10-19T14:00", "next is the talk: \(early)")
    check(Glance.of(both, at: at("2026-10-19T13:30")).then.first?.title == "Talk", "during the lab too")
    check(Glance.of(both, at: at("2026-10-19T14:10")).title == "Talk", "the talk over the lab, though it began later")
    if case .on(let block) = Day.now(both, at: "2026-10-19T14:10") { check(block.title == "Talk", "the Now bar too: \(block.title)") }
    else { check(false, "the talk is on at 2:10pm") }
    check(Glance.of(both, at: at("2026-10-19T14:40")).title == "Chem lab", "the lab again once it's over")
}

await test("next: an event on two calendars is said once (23 Dec, the last audit)") {
    let lab = ((fixture["plan"] as! [String: Any])["fixed"] as! [[String: Any]]).first { $0["title"] as? String == "Chem lab" }!
    let s = withLab({ _ in }, also: [lab.merging(["id": 9001, "calendar": "Work"]) { $1 }])
    let g = Glance.of(s, at: Words.date("2026-10-19T11:30", in: ny)!)
    check(([g.title] + g.then.map(\.title)).filter { $0 == "Chem lab" }.count == 1, "once: \(g)")
}

await test("widgets: right for the week without the Mac, a day given at a time (23 Dec, the last audit)") {
    let at = { (local: String) in Words.date(local, in: ny)! }
    let lab = ((fixture["plan"] as! [String: Any])["fixed"] as! [[String: Any]]).first { $0["title"] as? String == "Chem lab" }!
    let talk = lab.merging(["id": 9002, "title": "Talk", "start": "2026-10-22T10:00", "end": "2026-10-22T11:00"]) { $1 }
    let feed = GlanceFeed.make(withLab({ _ in }, also: [talk]), from: at93947)
    check(feed.entries.contains { $0.date == at("2026-10-22T10:00") } && feed.entries.contains { $0.date == at("2026-10-22T11:00") },
          "Thursday's talk, left on Monday")
    let monday = feed.timeline(from: at93947)
    check(monday.entries.first?.date == at93947 && monday.entries.allSatisfy { $0.date < at93947.addingTimeInterval(86_400) },
          "a day of it at a time: \(monday.entries.map(\.date))")
    check(monday.again >= at93947.addingTimeInterval(3600) && monday.again <= at93947.addingTimeInterval(86_400), "asked again within the day")
    let wednesday = feed.timeline(from: at("2026-10-21T20:00"))
    check(wednesday.entries.first?.glance.title == "Talk" && wednesday.entries.first?.date == at("2026-10-21T20:00"),
          "Wednesday night, the phone off the network since Monday: \(wednesday.entries.map(\.glance.title))")
    check(wednesday.entries.contains { $0.glance.kind == .on && $0.glance.title == "Talk" && $0.date == at("2026-10-22T10:00") }, "on at 10am")
    let after = feed.timeline(from: at("2026-10-23T09:00"))
    check(after.entries.map(\.glance.kind) == [.nothing], "nothing left: \(after.entries.map(\.glance.kind))")
    check(after.again == at("2026-10-23T10:00"), "asked in an hour, never at once over and over: \(after.again)")
    let soon = feed.timeline(from: at("2026-10-22T10:55"))
    check(soon.again == at("2026-10-22T11:55"), "its last moment 5 minutes off: still an hour")
    check(GlanceFeed().timeline(from: at93947).entries.isEmpty, "none left by the app: none")
}

await test("glances say times by your Clock setting (23 Dec, the last audit: always 12-hour)") {
    let day = snapshotOf(changed { $0["clock"] = "24h" }), half = snapshotOf(changed { $0["clock"] = "12h" })
    check(Glance.of(day, at: at93947).words.clockTime("2026-10-19T13:00") == "13:00", "a widget's, 24-hour")
    check(Glance.of(half, at: at93947).words.clockTime("2026-10-19T13:00") == "1pm", "12-hour")
    check(TimerState.of(day, at: at93947)?.words.clockTime("2026-10-19T13:00") == "13:00", "the live timer's")
    check(LiveTimerStep.of(running: TimerState.of(half, at: at93947), wanted: TimerState.of(day, at: at93947), open: false)
          == .update(TimerState.of(day, at: at93947)!), "changed in Settings: the live timer changes")
    let kept = try JSONSerialization.data(withJSONObject: ["kind": "nothing", "title": "", "isEvent": false, "shade": ["ink": [:]], "more": 0, "then": []] as [String: Any])
    check((try? JSONDecoder().decode(Glance.self, from: kept))?.words.clockTime("2026-10-19T13:00") == "1pm", "one left before this: read, as before")
}

await test("what's next on another day says its day (23 Dec, the user's yes: on a Friday night, Monday's 9am event said only \"9am\")") {
    let at = { (local: String) in Words.date(local, in: ny)! }
    let lab = ((fixture["plan"] as! [String: Any])["fixed"] as! [[String: Any]]).first { $0["title"] as? String == "Chem lab" }!
    let event = { (id: Int, title: String, start: String, end: String) in lab.merging(["id": id, "title": title, "start": start, "end": end]) { $1 } }
    let talk = event(9002, "Talk", "2026-10-22T10:00", "2026-10-22T11:00")
    let s = withLab({ _ in }, also: [talk])
    let said = { (s: Snapshot, now: String) -> String in let g = Glance.of(s, at: at(now)); return "\(g.title) \(g.at.map(g.when) ?? "-")" }
    check(said(s, "2026-10-19T11:30") == "Chem lab 1pm", "today: its time alone: \(said(s, "2026-10-19T11:30"))")
    check(said(s, "2026-10-21T20:00") == "Talk Thu 10am", "the night before: \(said(s, "2026-10-21T20:00"))")
    check(said(s, "2026-10-22T00:00") == "Talk 10am", "from midnight it's today: \(said(s, "2026-10-22T00:00"))")
    let clock24 = snapshotOf(changed { json in
        json["timer"] = NSNull(); json["clock"] = "24h"
        var plan = json["plan"] as! [String: Any]; plan["fixed"] = [talk]; plan["blocks"] = [[String: Any]](); json["plan"] = plan
    })
    check(said(clock24, "2026-10-19T11:30") == "Talk Thu 10:00", "by your Clock: \(said(clock24, "2026-10-19T11:30"))")
    let small = withLab({ _ in }, also: [event(9003, "Night bus", "2026-10-21T01:00", "2026-10-21T02:00"), event(9004, "Flight", "2026-10-21T04:00", "2026-10-21T08:00")])
    check(said(small, "2026-10-20T23:30") == "Night bus Wed 1am", "after midnight is the next day: \(said(small, "2026-10-20T23:30"))")
    check(said(small, "2026-10-21T02:30") == "Flight 4am", "at your day's start, its time, never \"end of day\": \(said(small, "2026-10-21T02:30"))")
    let g = Glance.of(small, at: at("2026-10-20T23:30"))
    check(g.then.first.map { g.when($0.at) } == "Wed 4am", "what's after it, too: \(g.then.map { g.when($0.at) })")
    check(g.day(g.at!) == "Wed" && Glance.of(small, at: at("2026-10-21T02:30")).day("2026-10-21T04:00") == nil, "the round one's two lines")
    check(Words().at("2026-11-06T17:00", today: "2026-10-19") == "Nov 6, 5pm", "over a week off: its date, a weekday would be the wrong one: \(Words().at("2026-11-06T17:00", today: "2026-10-19"))")
    check(Words().at("2026-10-26T09:00", today: "2026-10-19") == "Oct 26, 9am", "a week off exactly: not \"Mon\", today's own name")
    check(Words().at("2026-10-19T09:00", today: nil) == "9am", "one left before this, with no day known: its time, as before")

    let feed = GlanceFeed.make(s, from: at93947)
    let words = { (moment: Date) -> String? in feed.timeline(from: moment).entries.first.flatMap { e in e.glance.at.map(e.glance.when) } }
    check(words(at("2026-10-21T20:00")) == "Thu 10am" && words(at("2026-10-22T07:00")) == "10am", "a widget left alone since Monday changes at midnight")
    check(feed.entries.contains { $0.date == at("2026-10-22T00:00") }, "that midnight is one of its moments")
    check(feed.entries.last?.date == at("2026-10-22T11:00"), "none after the last thing: \(String(describing: feed.entries.last?.date))")

    let night = snapshotOf(changed { json in  // timing, and nothing else until Thursday
        var plan = json["plan"] as! [String: Any]; plan["fixed"] = [talk]; plan["blocks"] = [[String: Any]](); json["plan"] = plan
    })
    check(TimerState.of(night, at: at93947)?.next == "Talk, Thu 10am", "the live timer: \(String(describing: TimerState.of(night, at: at93947)?.next))")
    check(TimerState.of(snapshotOf(fixture), at: at93947)?.next == "Call the bank at 11am", "today, as before")
    check(TimerState(title: "Essay").next == nil, "nothing next: nothing said")
    check(TimerState(title: "Essay", nextTitle: "Talk", nextAt: "2026-10-22T10:00").next == "Talk at 10am", "one started before this")
}

await test("with no window drawn, what's shown is still heard as it changes (23 Dec, the last audit)") {
    // iOS starts Friday in the background, with no window, for Pause or Done on the live timer and for iCloud's push
    let zone = MemoryZone()
    let phone = Phone(store: SlowZone(zone))
    var heard: [Snapshot?] = []
    let hearing = phone.onShown { heard.append($0) }
    zone.macSaves(fixture)
    await phone.refresh()
    await Task.yield()
    try await Task.sleep(nanoseconds: 5_000_000)
    check(heard.last??.timer?.itemId == 1, "the push's snapshot: the essay timed")
    let before = heard.count
    let pausing = Task { await phone.stop(1, done: false) }
    try await Task.sleep(nanoseconds: 8_000_000)  // iCloud takes 20 ms to save it
    check(heard.count > before && heard.last??.timer == nil, "Pause: heard at once, before iCloud has it")
    await pausing.value
    let after = heard.count
    await phone.refresh()
    try await Task.sleep(nanoseconds: 5_000_000)
    check(heard.count == after, "nothing new: nothing said again (\(heard.count - after))")
    hearing.cancel()
}

// MARK: - the audit of 23 Dec: what the phone shows of its own changes

await test("done while its time is on: the Now bar moves on at once, timed or not (23 Dec, the audit)") {
    // Done at 2:40pm on a 2–3pm block left it whole: the Now bar, its sheet and the widgets said "Now, until 3pm" again,
    // with Start and Done on it, until the Mac's next plan
    let s = snapshotOf(fixture)  // History essay 9–11am, timed since 9; Call the bank at 11
    var untimed = s
    untimed.timer = nil
    let at = "2026-10-19T09:40"
    for (how, after) in [("untimed", Phone.apply(.done(itemId: 1, at: at), to: untimed, local: -1)),
                         ("timed, ticked off", Phone.apply(.done(itemId: 1, at: at), to: s, local: -1)),
                         ("Stop and done", Phone.apply(.stopped(itemId: nil, done: true, at: at), to: s, local: -1)),
                         ("its own Done", Phone.apply(.stopped(itemId: 1, done: true, at: at), to: s, local: -1))] {
        for minute in [at, "2026-10-19T10:30"] {
            if case .free(let next) = Day.now(after, at: minute) {
                check(next?.title == "Call the bank", "\(how), \(minute): what's next: \(String(describing: next?.title))")
            } else {
                check(false, "\(how), \(minute): \(Day.now(after, at: minute))")
            }
        }
        let kept = after.plan.blocks.filter { $0.itemId == 1 }
        check(kept.map { "\($0.start)–\($0.end)" } == ["2026-10-19T09:00–\(at)"], "\(how): what's behind you stays, to the tap: \(kept)")
    }
    let after = Phone.apply(.done(itemId: 1, at: "2026-10-19T11:30"), to: untimed, local: -1)
    check(after.plan.blocks.first { $0.itemId == 1 }?.end == "2026-10-19T11:00", "a block over before the tap: as it was")
}

await test("the main timer marked done: the one beside it goes on, two or three timed (23 Dec, the audit)") {
    // it moved up twice: with one alongside the Now bar showed nothing timed and the Lock Screen's live timer ended for
    // good; with two, one of them went
    var two = snapshotOf(fixture)  // History essay
    two.alongside = [Snapshot.Timer(itemId: 5, title: "Call the bank", started: "2026-10-19T09:10", minutes: 0)]
    let three = snapshotOf(threeTimed)
    for named in [nil, 1] as [Int?] {
        let one = Phone.apply(.stopped(itemId: named, done: true, at: "2026-10-19T09:40"), to: two, local: -1)
        check(one.timer?.itemId == 5 && one.alongside?.isEmpty == true, "one beside it: the main one now: \(String(describing: one.timer))")
        check(!one.todos.contains { $0.id == 1 }, "and the first is done")
        let left = Phone.apply(.stopped(itemId: named, done: true, at: "2026-10-19T09:40"), to: three, local: -1)
        check(left.timer?.itemId == 4 && left.alongside?.map(\.itemId) == [5], "two beside it: both go on: \(String(describing: left.timer))")
    }
    let beside = Phone.apply(.stopped(itemId: 5, done: true, at: "2026-10-19T09:40"), to: two, local: -1)
    check(beside.timer?.itemId == 1 && beside.alongside?.isEmpty == true, "the one alongside done: the main one stays")
    let at = Words.date("2026-10-19T09:40", in: ny)!
    let wanted = TimerState.of(Phone.apply(.stopped(itemId: 1, done: true, at: "2026-10-19T09:40"), to: two, local: -1), at: at)
    check(LiveTimerStep.of(running: TimerState.of(two, at: at), wanted: wanted, open: false) == .update(wanted ?? TimerState(title: "")),
          "the Lock Screen's goes on with it: \(String(describing: wanted))")
}

await test("the deadlines on the calendar follow what's ticked off or deleted on the phone (23 Dec, the audit)") {
    // "3 due" counted and listed a to-do done on the phone until the Mac answered
    let s = snapshotOf(fixture)  // Huge report (4) and History essay (1) due
    @MainActor func due(_ change: Change) -> [Int] { (Phone.apply(change, to: s, local: -1).dues ?? []).map(\.itemId) }
    check(due(.done(itemId: 1, at: "2026-10-19T09:40")) == [4], "done")
    check(due(.stopped(itemId: nil, done: true, at: "2026-10-19T09:40")) == [4], "stopped and done")
    check(due(.dropped(itemId: 4)) == [1], "deleted")
    check(due(.skipped(key: "T4@x", itemId: 4)) == [1], "that time skipped")
    check(due(.settled(key: "T1@2026-10-19T09:00", done: true)) == [4, 1], "one past block settled: still due")
    check(due(.stopped(itemId: nil, done: false, at: "2026-10-19T09:40")) == [4, 1], "paused: still due")
    let back = Phone.apply(.reopened(itemId: 1), to: Phone.apply(.done(itemId: 1, at: "2026-10-19T09:40"), to: s, local: -1), local: -2)
    check((back.dues ?? []).map(\.itemId).sorted() == [1, 4], "opened again: due again: \(back.dues ?? [])")
    var repeating = s
    repeating.todos = repeating.todos.map { t in var t = t; t.seriesId = 7; return t }
    let ended = Phone.apply(.seriesFrom(seriesId: 7, start: "2026-10-21T00:00", ended: false), to: repeating, local: -1)
    check((ended.dues ?? []).map(\.itemId) == [4], "a repeat's times from one on: theirs go: \(ended.dues ?? [])")
}

await test("Pause counts what was just timed toward the to-do, at once (23 Dec, the audit)") {
    // 40 minutes in, Pause: its card said "Start" and the whole length still to do, beside the sitting on the calendar
    let s = snapshotOf(fixture)  // History essay: 2h, timed since 9
    func essay(_ after: Snapshot) -> Snapshot.Todo? { after.todos.first { $0.id == 1 } ?? after.doneToday?.first { $0.id == 1 } }
    let paused = essay(Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T09:40"), to: s, local: -1))
    check(paused?.doneMin == 40 && paused?.remainingMin == 80, "40m done, 1h 20m left: \(String(describing: paused))")
    let twice = Phone.apply(.started(itemId: 1, title: "History essay", at: "2026-10-19T10:00"),
                            to: Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T09:40"), to: s, local: -1), local: -2)
    let more = essay(Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T10:15"), to: twice, local: -3))
    check(more?.doneMin == 55 && more?.remainingMin == 65, "and 15 more: \(String(describing: more))")
    let switched = essay(Phone.apply(.started(itemId: 4, title: "Huge report", at: "2026-10-19T09:30"), to: s, local: -1))
    check(switched?.doneMin == 30 && switched?.remainingMin == 90, "Switch stops it too: \(String(describing: switched))")
    let over = essay(Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T12:00"), to: s, local: -1))
    check(over?.doneMin == 180 && over?.remainingMin == 0, "over its length: nothing left, never below: \(String(describing: over))")
    let short = essay(Phone.apply(.stopped(itemId: nil, done: false, at: "2026-10-19T09:04"), to: s, local: -1))
    check(short?.doneMin == s.todos.first { $0.id == 1 }?.doneMin && short?.remainingMin == 120, "4 minutes: too short to count, as on the Mac")
    let done = Phone.apply(.stopped(itemId: nil, done: true, at: "2026-10-19T09:40"), to: s, local: -1).doneToday?.first
    check(done?.id == 1 && done?.doneMin == 40, "done with it: its card says so: \(String(describing: done))")
}

await test("a time you worked opens its own card, not the planned block it covered (23 Dec, the audit)") {
    // a sitting 9:05–9:45 inside a planned 9–11 block opened the block: its hours, "Friday decides", Start, Pin, Delete
    var s = snapshotOf(fixture)
    let sitting = Snapshot.Block(key: "S1@2026-10-19T09:05", itemId: 1, title: "History essay", start: "2026-10-19T09:05",
                                 end: "2026-10-19T09:45", look: "sitting")
    let meal = Snapshot.Block(key: "M3", itemId: 5, title: "Lunch", start: "2026-10-19T11:00", end: "2026-10-19T11:10",
                              state: "done", look: "meal")
    for block in [sitting, meal] {
        check(s.live(block) == block, "itself: \(s.live(block))")
    }
    check(Day.cardKind(of: s.live(sitting)) == "timed" && Day.cardKind(of: s.live(meal)) == "meal", "timed; eaten")
    let running = s.timing(now: "2026-10-19T09:20").first!
    check(s.live(running, now: "2026-10-19T09:31").end == "2026-10-19T09:31", "timing: it grows with its card open")
    check(s.live(running, now: "2026-10-19T09:31").look == "running", "never the planned one")
    s.timer = nil
    check(s.live(running, now: "2026-10-19T09:31") == running, "stopped: as it opened")
    let planned = s.plan.blocks.first { $0.itemId == 1 }!
    check(s.live(planned, now: "2026-10-19T09:31") == planned, "a planned one: as before")
}

await test("a meal skipped on the phone is that day's, however late the Mac gets it (23 Dec, the audit)") {
    // only its kind was sent: Monday's dinner skipped at 9pm, the Mac opened on Tuesday, and Tuesday's was skipped
    defer { Clock.hold(nil) }
    for (now, day) in [("2026-10-19T21:00", "2026-10-19"), ("2026-10-20T01:30", "2026-10-19"), ("2026-10-20T04:00", "2026-10-20")] {
        let (phone, zone) = await linked()
        Clock.hold(Words.date(now, in: ny))
        await phone.mealSkip("dinner")
        check(input(zone.commands[0])["date"] as? String == day, "\(now): \(input(zone.commands[0]))")
        check(phone.shown?.meals?.days?.first?.date == day, "\(now): shown on the same day: \(phone.shown?.meals?.days ?? [])")
    }
}

await test("a Mac still on Friday 0.8.0 takes Start: the tap's time goes only to one that knows it (23 Dec, the audit)") {
    // 0.8.0's Start refuses `at`: with the newest phone every Start was refused. Its snapshot has none of these three
    let zone = MemoryZone()
    zone.macSaves(changed { $0["look"] = nil; $0["week_start"] = nil; $0["past_from"] = nil })
    let phone = Phone(store: zone)
    await phone.refresh()
    await phone.start(5, "Call the bank")
    await phone.startAlongside(4, "Huge report")
    let starts = zone.commands.filter { $0.fields["name"] == "start" }.map(input)
    check(starts.count == 2 && starts.allSatisfy { $0["at"] == nil }, "no time with either: \(starts)")
    await phone.stop(done: false)
    check(input(zone.commands.first { $0.fields["name"] == "stop" }!)["at"] != nil, "Stop took one then already")
}

// MARK: - the audit of 23 Dec: what's said

await test("a refusal is always said: no answer beside it, nor the next change, takes its place (23 Dec, the audit)") {
    // three answers in one read: the refused change went from the screen, and the toast was the last one's "Added"
    let (phone, zone) = await linked()
    await phone.add("One")
    await phone.add("Two")
    await phone.add("Three")
    let sent = zone.inOrder
    zone.macAnswers(sent[0], ok: true, message: "Added One", id: 1)
    zone.macAnswers(sent[1], ok: false, message: "Two: no")
    zone.macAnswers(sent[2], ok: true, message: "Added Three", id: 3)
    await phone.refresh()
    let refused = Said(message: "Two: no", ok: false, undo: nil), last = Said(message: "Added Three", ok: true, undo: 3)
    check(phone.said == refused, "the refusal first: \(String(describing: phone.said))")
    phone.dismiss(refused)
    phone.dismiss(refused)  // the calendar's toast and a sheet's, both up: each takes down the one it showed
    check(phone.said == last, "then the last thing done, with its Undo: \(String(describing: phone.said))")
    await phone.add("Four")
    check(phone.said == nil, "a new change: what was done before is old")
    zone.macAnswers(zone.commands[0], ok: false, message: "Four: no")
    await phone.refresh()
    await phone.add("Five")
    check(phone.said?.message == "Four: no", "a new change before a refusal was read: still said")
    zone.macAnswers(zone.commands[0], ok: false, message: "Five: no")
    await phone.refresh()
    check(phone.said?.message == "Four: no", "the first refusal first")
    phone.dismiss(phone.said)
    check(phone.said?.message == "Five: no", "then the next")
    phone.dismiss(phone.said)
    check(phone.said == nil, "all said")
}

await test("Going on an optional event, or an event edited and moved, shows whole at once (23 Dec, the audit)") {
    // each is two commands, and the second waited for iCloud to have the first: the circle stayed empty, and Friday
    // closed meanwhile lost it
    let zone = MemoryZone()
    zone.macSaves(changed { json in
        var plan = json["plan"] as! [String: Any], fixed = plan["fixed"] as! [[String: Any]]
        fixed[0]["optional"] = true
        plan["fixed"] = fixed
        json["plan"] = plan
        json["calendar_targets"] = [["id": "home", "name": "Home", "via": "mac", "account": "iCloud", "color": "violet"]]
    })
    let keep = MemoryKeep()
    let slow = SlowZone(zone)
    let phone = Phone(store: slow, keep: keep)
    await phone.refresh()
    let lab = phone.shown!.plan.fixed.first { $0.title == "Chem lab" }!
    let going = Task { await phone.choose(lab, "going") }
    try await Task.sleep(nanoseconds: 5_000_000)  // iCloud takes 20 ms for the first
    check(phone.shown!.plan.fixed.first { $0.id == lab.id }?.going == true, "going, at once")
    check(keep.kept?.sent.map(\.name) == ["event_keep", "event_choice"], "both kept: closed now, both still go: \(keep.kept?.sent.map(\.name) ?? [])")
    await going.value
    check(zone.inOrder.map { $0.fields["name"] } == ["event_keep", "event_choice"], "sent in order")
    let saving = Task {
        await phone.editEvent(lab, title: "Lab", start: lab.start ?? "", end: lab.end ?? "", location: lab.location ?? "",
                              notes: lab.notes ?? "", alert: lab.alertMin, calendar: "home")
    }
    try await Task.sleep(nanoseconds: 5_000_000)
    let now = phone.shown!.plan.fixed.first { $0.id == lab.id }
    check(now?.title == "Lab" && now?.calendar == "Home", "its title and its calendar, at once: \(String(describing: now))")
    await saving.value
    check(Array(zone.inOrder.compactMap { $0.fields["name"] }.suffix(2)) == ["edit", "event_calendar"], "sent in order")
    await phone.editEvent(now!, title: "Lab", start: lab.start ?? "", end: lab.end ?? "", location: lab.location ?? "",
                          notes: lab.notes ?? "", alert: lab.alertMin, calendar: "")
    check(zone.inOrder.last?.fields["name"] == "event_calendar" && zone.commands.count == 5, "only moved: only that sent")
}

// MARK: - the audit of 23 Dec: the zone, read and written

await test("a read asked for during another waits for one that began after it (23 Dec, the audit)") {
    // the push's read returned at once while a round was going, and iOS was told Friday was done before it had the plan
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let slow = SlowZone(zone)
    slow.late = true
    let phone = Phone(store: slow)
    let first = Task { await phone.refresh() }
    try await Task.sleep(nanoseconds: 10_000_000)  // the zone has answered the first, its answer on the way
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:05" })
    async let push: Void = phone.refresh()
    async let another: Void = phone.refresh()
    _ = await (push, another)
    check(phone.shown?.made == "2026-10-19T09:05", "read when it returns: \(phone.shown?.made ?? "nothing")")
    check(zone.asked.count == 2, "one more round for both that asked: \(zone.asked.count)")
    await first.value
    // whoever began a round leaving (a window closed) doesn't take the round with it
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:10" })
    let closed = Task { await phone.refresh() }
    try await Task.sleep(nanoseconds: 10_000_000)
    closed.cancel()
    await phone.refresh()
    check(phone.reachable && phone.shown?.made == "2026-10-19T09:10", "still read: \(phone.shown?.made ?? "")")
}

await test("a read that hangs doesn't hold up whoever waits for it for good (23 Dec, the audit)") {
    let zone = MemoryZone()
    let slow = SlowZone(zone)
    slow.reading = 1_000
    let was = Phone.patience
    Phone.patience = 0.05
    defer { Phone.patience = was }
    let phone = Phone(store: slow)
    let began = Date()
    let first = Task { await phone.refresh() }
    try await Task.sleep(nanoseconds: 5_000_000)
    await phone.refresh()
    check(Date().timeIntervalSince(began) < 0.6, "a push's read gives iOS its answer in time: \(Date().timeIntervalSince(began)) s")
    await first.value
}

await test("changes reach the zone in the order they were made (23 Dec, the audit)") {
    // Start in a tunnel waited for the next round; Pause just out of it was saved at once, before it: the Mac said
    // "isn't being timed", then started the timer, and it ran on
    let (phone, zone) = await linked()
    zone.offline = true
    await phone.start(5, "Call the bank")
    zone.offline = false
    await phone.stop(5, done: false)
    check(zone.inOrder.map { $0.fields["name"] } == ["start", "stop"], "Start, then Pause: \(zone.inOrder.map { $0.fields["name"] ?? "" })")
    check(phone.sent.allSatisfy(\.saved) && phone.unsent == nil, "all sent")
    // two quick taps, the first one's save the slower
    let quick = MemoryZone()
    quick.macSaves(fixture)
    let slow = SlowZone(quick)
    let second = Phone(store: slow)
    await second.refresh()
    slow.takes = [40, 1]
    let one = Task { await second.done(5) }
    try await Task.sleep(nanoseconds: 5_000_000)
    await second.reopen(5)
    await one.value
    check(quick.inOrder.map { $0.fields["name"] } == ["done", "reopen"], "in the order tapped: \(quick.inOrder.map { $0.fields["name"] ?? "" })")
    check(slow.saves == 2, "each saved once: \(slow.saves)")
}

await test("one change iCloud won't take doesn't hold back the others, and says why (23 Dec, the audit)") {
    let (phone, zone) = await linked()
    zone.never = ["done"]
    await phone.done(1)
    check(phone.unsent != nil, "said")
    await phone.add("Milk")
    check(zone.inOrder.map { $0.fields["name"] } == ["add"], "the next goes: \(zone.inOrder.map { $0.fields["name"] ?? "" })")
    check(phone.unsent != nil && phone.sent.first?.saved == false, "and the first still says why it isn't sent")
    zone.never = []
    await phone.refresh()
    check(zone.commands.count == 2 && phone.unsent == nil, "asked again each round, until it goes")
}

await test("two phones on one iCloud: each takes out only its own answers (23 Dec, the audit)") {
    // a second iPhone, or an iPad, read an answer first and deleted it: the change stayed "Sending" on the first for good
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let mine = Phone(store: zone), other = Phone(store: zone)
    await mine.refresh()
    await other.refresh()
    await mine.add("Milk")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added Milk", id: 41)
    await other.refresh()
    check(zone.records.keys.contains { $0.hasPrefix("result/") }, "the other leaves it")
    check(other.said == nil, "and says nothing of it")
    await mine.refresh()
    check(mine.said?.undo == 41 && mine.sent[0].answered, "mine hears it")
    check(!zone.records.keys.contains { $0.hasPrefix("result/") }, "and takes it out")
    // a question's answer too
    let asking = Task { await mine.ask("why_not", ["key": "x"], within: 5) }
    while zone.commands.isEmpty { try await Task.sleep(nanoseconds: 2_000_000) }
    zone.macAnswers(zone.commands[0], answer: ["total": 3])
    await other.refresh()
    await mine.refresh()
    if case .answer = await asking.value {} else { check(false, "answered") }
    check(!zone.records.keys.contains { $0.hasPrefix("result/") }, "and taken out")
}

await test("a question given up is withdrawn, and an answer that still comes is taken out (23 Dec, the audit)") {
    // its Command stayed: the Mac, waking later, planned the week again for nobody, before anything else
    let (phone, zone) = await linked()
    let unheard = await phone.ask("why_not", ["key": "x"], within: 0.02)
    try await Task.sleep(nanoseconds: 10_000_000)
    check(unheard == .unanswered && zone.commands.isEmpty, "out of time: withdrawn: \(zone.commands.map(\.name))")
    let stopped = Task { await phone.ask("other_way", ["seed": 1], within: 5) }
    while zone.commands.isEmpty { try await Task.sleep(nanoseconds: 2_000_000) }
    let question = zone.commands[0]
    let began = Date()
    stopped.cancel()  // Stop, on Other ways
    check(await stopped.value == .unanswered && Date().timeIntervalSince(began) < 1, "Stop: over at once")
    try await Task.sleep(nanoseconds: 10_000_000)
    check(zone.commands.isEmpty, "Stop: withdrawn")
    zone.macAnswers(question, answer: ["total": 3])  // the Mac had begun on it
    await phone.refresh()
    check(!zone.records.keys.contains { $0.hasPrefix("result/") } && phone.said == nil, "its answer, late: taken out, unsaid")
}

await test("a change whose answer was lost goes again by itself, in order, and settles (23 Dec, the audit)") {
    // an answer deleted by an older Friday on another device, or a zone made again: it stayed over every later plan
    defer { Clock.hold(nil) }
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let keep = MemoryKeep()
    let phone = Phone(store: zone, keep: keep)
    await phone.refresh()
    Clock.hold(Words.date("2026-10-19T09:01", in: ny))
    await phone.add("One")
    await phone.add("Two")
    let names = zone.inOrder.map(\.name)
    for name in names { try await zone.delete(name) }  // run, and their answers gone
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:02" })
    await phone.refresh()
    check(zone.commands.isEmpty, "a minute after: the Mac may not have read them yet")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:12" })
    Clock.hold(Words.date("2026-10-19T09:12", in: ny))
    await phone.refresh()
    check(zone.inOrder.map(\.name) == names, "clearly later, still no answer: sent again, the same ids, in order: \(zone.inOrder.map(\.name))")
    await phone.refresh()
    zone.macAnswers(zone.inOrder[0], ok: true, message: "Added One", id: 7)
    zone.macAnswers(zone.inOrder[0], ok: true, message: "Added Two", id: 8)
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:13" })
    await phone.refresh()
    check(phone.sent.isEmpty, "answered, and in the plan: \(phone.sent)")
    // what an older Friday kept (no time it was sent): stuck since, it's healed too
    let old = Phone(store: zone, keep: keep)
    await old.add("Stuck")
    var kept = try JSONSerialization.jsonObject(with: JSONEncoder().encode(keep.kept!)) as! [String: Any]
    kept["sent"] = (kept["sent"] as! [[String: Any]]).map { s in s.filter { $0.key != "savedAt" } }
    keep.kept = try JSONDecoder().decode(Kept.self, from: JSONSerialization.data(withJSONObject: kept))
    for command in zone.commands { try await zone.delete(command.name) }
    let updated = Phone(store: zone, keep: keep)
    check(updated.sent.count == 1 && updated.sent[0].saved, "read as it was kept")
    await updated.refresh()
    Clock.hold(Words.date("2026-10-19T09:30", in: ny))
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:30" })
    await updated.refresh()
    check(zone.commands.count == 1, "sent again")
}

await test("Friday on two Macs: the phone keeps to one, and a change goes to the Mac whose plan it was made on (23 Dec, the audit)") {
    // whichever Mac read a change first ran it against its own numbers: another to-do was done, moved or deleted
    defer { Clock.hold(nil) }
    let zone = MemoryZone()
    zone.macSaves(fixture)
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:01"; $0["timer"] = NSNull() }, mac: "mac-2")
    let first = Phone(store: zone)
    await first.refresh()
    check(first.shown?.made == "2026-10-19T09:01", "a first look: the newest")
    let one = MemoryZone()
    one.macSaves(fixture)
    let phone = Phone(store: one)
    await phone.refresh()
    Clock.hold(Words.date("2026-10-19T09:02", in: ny))
    await phone.done(5)
    check(one.commands[0].name.hasSuffix("@mac-1"), "named for its Mac: \(one.commands[0].name)")
    one.macSaves(changed { $0["made"] = "2026-10-19T09:10" }, mac: "mac-2")
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:00", "the other Mac's, a little newer: not shown, both are on")
    one.macSaves(changed { $0["made"] = "2026-10-19T09:11" })
    one.macSaves(changed { $0["made"] = "2026-10-19T09:20" }, mac: "mac-2")
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:11", "still its own")
    one.macAnswers(one.commands[0], ok: true, message: "Marked done", id: 9, generation: 90_000)
    await phone.refresh()
    check(phone.said?.undo == 9, "answered by its own")
    one.macSaves(changed { $0["made"] = "2026-10-19T09:30"; $0["generation"] = 99_999 }, mac: "mac-2")
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:30", "its own quiet for longer than a Mac that's on ever is: the other")
    let bank = { phone.shown?.plan.blocks.contains { $0.itemId == 5 } }
    check(bank() == true, "a change made on the first isn't drawn on this one's plan")
    check(phone.sent.count == 1, "nor taken for made by it")
    check(phone.said?.undo == nil, "nor undone on it")
    await phone.drop(4)
    check(one.commands[0].name.hasSuffix("@mac-2"), "and what's changed now goes to this one")
    one.macSaves(changed { $0["made"] = "2026-10-19T09:50"; $0["generation"] = 1 })
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:50" && bank() == false,
          "back to the first: its change is on it again until its plan has it")
    let asking = Task { await phone.ask("why_not", ["key": "x"], within: 5) }
    while !one.commands.contains(where: { $0.fields["name"] == "why_not" }) { try await Task.sleep(nanoseconds: 2_000_000) }
    check(one.commands.contains { $0.fields["name"] == "why_not" && $0.name.hasSuffix("@mac-1") }, "a question too")
    asking.cancel()
}

await test("add and done go with when they were tapped, and every change with its zone, to a Mac that takes them (23 Dec, the audit)") {
    // "Call mom tomorrow 3pm" typed on Monday with the Mac shut became Wednesday's when it opened on Tuesday; done on
    // Monday evening was Tuesday morning's; and after a flight every tap was read on the new zone's clock
    defer { Clock.hold(nil) }
    let zone = MemoryZone()
    zone.macSaves(changed { $0["taps"] = true })
    let phone = Phone(store: zone)
    await phone.refresh()
    Clock.hold(Words.date("2026-10-19T21:00", in: ny)!.addingTimeInterval(7))
    await phone.add("Call mom tomorrow 3pm")
    await phone.done(5)
    await phone.stop(done: true)
    await phone.sleepMark("done")
    let said = Dictionary(zone.commands.map { ($0.fields["name"]!, input($0)) }, uniquingKeysWith: { a, _ in a })
    for name in ["add", "done", "stop"] {
        check(said[name]?["at"] as? String == "2026-10-19T21:00:07", "\(name): \(said[name] ?? [:])")
    }
    check(said.count == 4 && said.values.allSatisfy { $0["zone"] as? String == ny }, "each its zone: \(said)")
    let event = EventDraft(title: "Dinner", start: "2026-10-20T18:00", end: "2026-10-20T19:00")
    await phone.addEvent(event)
    let dinner = zone.commands.map(input).first { $0["title"] as? String == "Dinner" }
    check(dinner?["at"] as? String == "2026-10-19T21:00:07", "an event, its repeat's words too: \(dinner ?? [:])")
    let old = MemoryZone()
    old.macSaves(changed { $0["taps"] = nil })
    let before = Phone(store: old)
    await before.refresh()
    await before.add("Milk")
    await before.done(5)
    check(old.commands.map(input).allSatisfy { $0["at"] == nil && $0["zone"] == nil }, "an older Mac refuses them: not sent")
}

await test("the hour that comes twice in autumn: the Mac's newer plan is the newer one (23 Dec, the audit)") {
    // made at 1:50am, then at 1:05am an hour's change later: taken for older, and the phone kept the old plan
    let zone = MemoryZone()
    zone.macSaves(changed { $0["made"] = "2026-11-01T01:50"; $0["made_utc"] = "2026-11-01T05:50Z" })
    let phone = Phone(store: zone)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-11-01T01:05"; $0["made_utc"] = "2026-11-01T06:05Z" })
    await phone.refresh()
    check(phone.shown?.made == "2026-11-01T01:05", "the second 1:05: \(phone.shown?.made ?? "")")
    zone.macSaves(changed { $0["made"] = "2026-11-01T01:55"; $0["made_utc"] = "2026-11-01T05:55Z" })
    await phone.refresh()
    check(phone.shown?.made == "2026-11-01T01:05", "the first 1:55, late: older")
}

await test("the Mac's widgets (21 Dec): the iPhone's timeline, from the snapshot Friday on the Mac leaves") {
    let s = snapshotOf(changed { $0["timer"] = NSNull() })
    let later = at93947.addingTimeInterval(20 * 60)  // 9:20, past the feed's first moment
    let shown = MacGlanceFeed.timeline(s, from: later).entries
    check(shown.first?.date == later, "what's showing now, from now: \(String(describing: shown.first?.date))")
    check(shown.first?.glance == Glance.of(s, at: later), "as Glance says now")
    check(shown.dropFirst().allSatisfy { $0.date > later }, "then each moment after")
    check(shown == GlanceFeed.make(s, from: later).timeline(from: later).entries, "the phone's own")
    let file = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("friday-mac-glances-\(UUID().uuidString)")
    try? LinkZone.packed(try JSONSerialization.data(withJSONObject: fixture))!.write(to: file, atomically: true, encoding: .utf8)
    check(MacGlanceFeed.snapshot(at: file)?.today == "2026-10-19", "read as Friday on the Mac left it")
    check(MacGlanceFeed.snapshot(at: file.appendingPathExtension("none")) == nil, "none left yet: nothing")
    try? FileManager.default.removeItem(at: file)
}

await test("live timer: started only while Friday is open, kept as what's timed changes, ended when nothing is (20 Dec)") {
    let s = snapshotOf(fixture)
    let essay = TimerState.of(s, at: at93947)!
    let bank = TimerState.of(snapshotOf(threeTimed), at: at93947)!
    check(LiveTimerStep.of(running: nil, wanted: essay, open: true) == .start(essay), "open: started")
    check(LiveTimerStep.of(running: nil, wanted: essay, open: false) == .none, "in the background iOS doesn't let it start")
    check(LiveTimerStep.of(running: essay, wanted: essay, open: false) == .none, "the same: left as it is")
    check(LiveTimerStep.of(running: essay, wanted: bank, open: false) == .update(bank), "switched: kept, in the background too")
    check(LiveTimerStep.of(running: essay, wanted: nil, open: false) == .end, "nothing timed: ended")
    check(LiveTimerStep.of(running: nil, wanted: nil, open: true) == .none, "nothing either way")
}

// MARK: - the audit of 23 Dec: the calendar's screens

await test("a hold or a touch with no drag moves nothing, a block over midnight on either day too (23 Dec, the audit)") {
    // an event 10pm–1am held on its second day went to 12–3am, and a touch on its first day's bottom dot cut it at
    // midnight, both saved to its calendar: the day's hours pushed it, not only stopped it
    let day = Day.Axis(start: 0, end: 1440), late = Day.Axis(start: 420, end: 1440)
    let seen: [(String, Int, Int, Day.Axis)] = [
        ("its second day", -120, 60, day), ("its first day", 1320, 1500, late), ("a middle day", -300, 1800, day),
        ("a 10-minute event", 600, 610, late), ("a day's own block", 600, 660, late)]
    for (what, start, end, axis) in seen {
        check(Day.clamped(0, start: start, end: end, axis: axis) == 0, "\(what), held: \(Day.clamped(0, start: start, end: end, axis: axis))")
        for (name, edge) in [("top", Day.Edge.top), ("bottom", .bottom)] {
            let by = Day.clamped(0, edge: edge, start: start, end: end, axis: axis)
            check(by == 0, "\(what), its \(name) touched: \(by)")
        }
    }
    // dragged for real, the day's hours stop it and never push it the other way
    check(Day.clamped(-60, start: -120, end: 60, axis: day) == 0, "earlier, from its second day: stays, never later")
    check(Day.clamped(60, start: -120, end: 60, axis: day) == 60, "later: as dragged")
    check(Day.clamped(60, start: 1320, end: 1500, axis: late) == 0, "later, from its first day: stays, never earlier")
    check(Day.clamped(-60, start: 1320, end: 1500, axis: late) == -60, "earlier: as dragged")
    check(Day.clamped(-60, edge: .top, start: -120, end: 60, axis: day) == 0 && Day.clamped(30, edge: .top, start: -120, end: 60, axis: day) == 30,
          "its start, from its second day")
    check(Day.clamped(60, edge: .bottom, start: 1320, end: 1500, axis: late) == 0 && Day.clamped(-30, edge: .bottom, start: 1320, end: 1500, axis: late) == -30,
          "its end, from its first day")
    check(Day.clamped(-15, edge: .bottom, start: 600, end: 610, axis: late) == 0 && Day.clamped(15, edge: .bottom, start: 600, end: 610, axis: late) == 15,
          "a 10-minute event's end: never shorter still, longer as dragged")
    // an edge to drag is on the day it falls on: at midnight there's none
    check(Day.has(.top, start: 1320, end: 1500) && !Day.has(.bottom, start: 1320, end: 1500), "its first day has its start alone")
    check(!Day.has(.top, start: -120, end: 60) && Day.has(.bottom, start: -120, end: 60), "its second day its end alone")
    check(Day.has(.top, start: 0, end: 1440) && Day.has(.bottom, start: 0, end: 1440), "midnight to midnight: both")
}

await test("an event under 15 minutes moves, its length kept; an edge still stops at a quarter hour (23 Dec, the audit)") {
    // a 10-minute event dragged an hour later snapped back with no word: the least length was asked of a move too
    check(Day.saves(start: 60, end: 60, length: 10), "moved")
    check(Day.saves(start: -15, end: -15, length: 5), "earlier by 15 minutes, as VoiceOver moves it")
    check(!Day.saves(start: 0, end: -15, length: 10) && !Day.saves(start: 15, end: 0, length: 5), "made shorter than that: no")
    check(Day.saves(start: 0, end: 15, length: 25) && Day.saves(start: 15, end: 0, length: 15), "an edge, long enough")
}

await test("today chosen in the month or by a glance follows the clock past midnight (23 Dec, the audit)") {
    // tapped in Month, or opened by "Show on the calendar", today was kept as its date: next morning it was yesterday
    check(Day.keeping("2026-10-19", today: "2026-10-19") == nil, "today: whatever today is")
    check(Day.keeping("2026-10-20", today: "2026-10-19") == "2026-10-20" && Day.keeping("2026-10-18", today: "2026-10-19") == "2026-10-18",
          "another day: that one")
}

await test("a swipe from a day past the phone's reach goes to the day beside it, and the strip shows its week (23 Dec, the audit)") {
    // from February 2028, opened in Month, a swipe back went to four weeks ago; from before the past, a swipe on did nothing
    let today = "2026-12-23", first = "2026-11-25"
    let step = { (day: String, by: Int) in Day.stepped(day, by: by, today: today, earliest: first) }
    check(step("2028-02-01", -1) == "2028-01-31", "back from past the year: \(step("2028-02-01", -1) ?? "none")")
    check(step("2028-02-01", -7) == "2028-01-25", "a week back")
    check(step("2028-02-01", 1) == nil, "further off: no")
    check(step("2026-10-05", 1) == "2026-10-06" && step("2026-10-05", 7) == "2026-10-12", "on from before the past: \(step("2026-10-05", 1) ?? "none")")
    check(step("2026-10-05", -1) == nil, "further back: no")
    check(step("2026-12-24", -7) == "2026-12-17" && step("2026-11-28", -7) == first, "inside it: as before")
    check(step("2027-12-23", 1) == nil && step("2027-12-24", -1) == "2027-12-23", "the year's last day, and back to it")
    // the strip's page: none for a day outside, whose own week it shows instead
    let weeks = Day.weeks(today: today, earliest: first)
    check(Day.weekIndex("2028-02-01", today: today, earliest: first) == nil && Day.weekIndex("2026-10-05", today: today, earliest: first) == nil,
          "no page of it")
    for day in [today, first, "2027-12-23", "2026-12-01"] {
        let at = Day.weekIndex(day, today: today, earliest: first)
        check(at.map { weeks.indices.contains($0) && weeks[$0] <= day } == true, "\(day) has its page: \(at ?? -1) of \(weeks.count)")
    }
}

await test("a snack or a second lunch is eaten, never \"Sending to your Mac\" (23 Dec, the audit)") {
    // a meal of no routine has a negative id, as what's added here has: its tile and its card said it was being sent, for good
    var s = snapshotOf(fixture)
    s.meals = Snapshot.Meals(on: true, eating: .init(id: 9, kind: "snack", date: "2026-10-19", start: "2026-10-19T09:20"),
                             days: [.init(date: "2026-10-19", meals: [.init(id: 8, kind: "lunch", date: "2026-10-19", start: "2026-10-19T08:00", end: "2026-10-19T08:50")])])
    let meals = s.day("2026-10-19", showing: Showing(), now: "2026-10-19T09:30").filter { $0.look == "meal" || $0.look == "eating" }
    check(meals.count == 2 && meals.allSatisfy { $0.itemId < 0 }, "both, of no routine: \(meals)")
    check(meals.allSatisfy { !$0.isSending }, "the Mac has them")
    s = Phone.apply(.addedEvent(title: "Tea", start: "2026-10-19T17:00", end: "2026-10-19T18:00"), to: s, local: -1)
    check(s.day("2026-10-19").first { $0.title == "Tea" }?.isSending == true, "an event just added here: sending")
    check(s.plan.blocks.allSatisfy { !$0.isSending }, "the plan's own: not")
}

await test("an all-day event opens its card, which says its days and follows it (23 Dec, the audit)") {
    // it was plain text everywhere: one added on the wrong day couldn't be changed or deleted on the phone
    var s = snapshotOf(fixture)
    s.plan.fixed.append(Snapshot.Event(id: 70, title: "Fall break", start: "2026-10-19T00:00", end: "2026-10-22T00:00"))
    s.plan.fixed.append(Snapshot.Event(id: 74, title: "Holiday", start: "2026-10-20T00:00", end: "2026-10-21T00:00"))
    let block = { (id: Int) in s.plan.fixed.first { $0.id == id }.flatMap(Snapshot.block(of:))! }
    let holiday = block(74), away = block(70)
    check(holiday.isAllDay && away.isAllDay && !s.day("2026-10-19").contains(where: \.isAllDay), "told from one at a time")
    let words = s.words
    check(words.cardTime(holiday) == "Tuesday, Oct 20 · all day", words.cardTime(holiday))
    check(words.cardTime(away) == "Monday, Oct 19 to Wednesday, Oct 21 · all day", "its last day is the one before its end: \(words.cardTime(away))")
    let lab = s.day("2026-10-19").first { $0.title == "Chem lab" }!
    check(words.cardTime(lab) == "Monday, Oct 19 · 1–3pm", "one at a time: as before: \(words.cardTime(lab))")
    // 24 Dec, the audit: a trip from Friday 5pm to Sunday 2pm read "5–2pm", as if it ended the same day
    let from = { (start: String, end: String) in words.cardTime(Snapshot.block(of: Snapshot.Event(id: 80, title: "Trip", start: start, end: end))!) }
    check(from("2026-10-23T17:00", "2026-10-25T14:00") == "Friday, Oct 23 · 5pm–Sunday, Oct 25, 2pm", from("2026-10-23T17:00", "2026-10-25T14:00"))
    check(from("2026-10-23T17:00", "2026-10-24T17:00") == "Friday, Oct 23 · 5pm–Saturday, Oct 24, 5pm", "a whole day long: \(from("2026-10-23T17:00", "2026-10-24T17:00"))")
    check(from("2026-10-23T22:00", "2026-10-24T01:00") == "Friday, Oct 23 · 10pm–1am", "a night out, its two times: \(from("2026-10-23T22:00", "2026-10-24T01:00"))")
    // its card reads it as it is now: renamed, moved, given a time
    @MainActor func edit(_ title: String?, _ start: String?, _ end: String?) -> Snapshot.Block {
        Phone.apply(.eventEdited(eventId: 74, title: title, start: start, end: end, location: nil, notes: nil), to: s, local: -1).live(holiday)
    }
    check(edit("Diwali", nil, nil).title == "Diwali", "renamed: \(edit("Diwali", nil, nil).title)")
    check(edit(nil, "2026-10-21T00:00", "2026-10-22T00:00").start == "2026-10-21T00:00", "moved")
    let timed = edit(nil, "2026-10-20T09:00", "2026-10-20T10:00")
    check(!timed.isAllDay && words.cardTime(timed) == "Tuesday, Oct 20 · 9–10am", "given a time: \(words.cardTime(timed))")
    let whole = Phone.apply(.eventEdited(eventId: lab.itemId, title: nil, start: "2026-10-19T00:00", end: "2026-10-20T00:00", location: nil, notes: nil), to: s, local: -1).live(lab)
    check(whole.isAllDay, "one at a time made all day: \(whole)")
    check(s.event(of: holiday)?.title == "Holiday" && Day.cardKind(of: holiday) == "fixed", "its event, for Edit and Delete")
}

await test("a day's list has its all-day events first, and only an empty day says nothing's planned (23 Dec, the audit)") {
    // View, List: a day with a birthday and nothing else said "Nothing planned."
    var s = snapshotOf(fixture)
    s.plan.fixed.append(Snapshot.Event(id: 70, title: "Birthday", start: "2026-10-23T00:00", end: "2026-10-24T00:00", calendar: "Family"))
    s.plan.fixed.append(Snapshot.Event(id: 71, title: "Trip", start: "2026-10-19T00:00", end: "2026-10-20T00:00"))
    check(s.listed("2026-10-23").map(\.title) == ["Birthday"], "\(s.listed("2026-10-23").map(\.title))")
    check(s.listed("2026-10-19").map(\.title) == ["Trip", "History essay", "Call the bank", "Chem lab"], "first: \(s.listed("2026-10-19").map(\.title))")
    check(s.listed("2026-10-24").isEmpty, "not the day it ends")
    check(s.words.listTime(s.listed("2026-10-23").first ?? s.plan.blocks[0]) == "all-day", "its time: \(s.words.listTime(s.listed("2026-10-23").first ?? s.plan.blocks[0]))")
    check(s.words.listTime(s.listed("2026-10-19").last!) == "1–3pm", "the others': as before")
    var none = Showing()
    none.calendars["Family"] = false
    check(s.listed("2026-10-23", showing: none).isEmpty, "a calendar switched off: not listed")
}

await test("two days shown: an all-day event on only one says which (23 Dec, the audit)") {
    var s = snapshotOf(fixture)
    s.plan.fixed.append(Snapshot.Event(id: 70, title: "Fall break", start: "2026-10-19T00:00", end: "2026-10-21T00:00"))
    s.plan.fixed.append(Snapshot.Event(id: 74, title: "Holiday", start: "2026-10-20T00:00", end: "2026-10-21T00:00"))
    s.plan.fixed.append(Snapshot.Event(id: 75, title: "Retreat", start: "2026-10-17T00:00", end: "2026-10-20T00:00"))
    let both = ["2026-10-19", "2026-10-20"]
    let titles = s.allDay(both).compactMap(Snapshot.block(of:)).map { s.allDayTitle($0, among: both) }
    check(titles.sorted() == ["Fall break", "Mon · Retreat", "Tue · Holiday"], "\(titles)")
    let one = s.allDay("2026-10-20").compactMap(Snapshot.block(of:)).map { s.allDayTitle($0, among: ["2026-10-20"]) }
    check(one.sorted() == ["Fall break", "Holiday"], "one day shown: its name alone: \(one)")
}

await test("month: an all-day event counts among a day's things, one you're not going to doesn't (23 Dec, the audit)") {
    // VoiceOver read "0 things" for a day with a dot
    var s = snapshotOf(fixture)
    s.plan.blocks = []
    s.plan.fixed = [Snapshot.Event(id: 70, title: "Birthday", start: "2026-10-23T00:00", end: "2026-10-24T00:00")]
    check(MonthMarks().of(s, Showing()).day("2026-10-23").things == 1, "\(MonthMarks().of(s, Showing()).day("2026-10-23"))")
    s.plan.fixed.append(Snapshot.Event(id: 71, title: "Lunch", start: "2026-10-23T12:00", end: "2026-10-23T13:00"))
    var off = Snapshot.Event(id: 72, title: "Gym", start: "2026-10-23T18:00", end: "2026-10-23T19:00")
    off.leftOut = "skipped"
    s.plan.fixed.append(off)
    let mark = MonthMarks().of(s, Showing()).day("2026-10-23")
    check(mark.things == 2, "the birthday and lunch, not the gym you skip: \(mark)")
}

await test("a break day's work is never named with a time as next (23 Dec, the audit)") {
    // a Light break: the widget, the live timer and the Now sheet said "then Reading 2pm", while its day is a list
    let away: [String: Any] = ["id": 1, "name": "Long weekend", "mode": "light", "day_n": 1, "days": 3, "work_min": 120,
                               "keep_sleep": false, "things": 1, "ticked": 0]
    let day: [String: Any] = ["date": "2026-10-19", "cap_hours": 10.0, "bedtime": "2026-10-19T22:00",
                              "core": "2026-10-19T23:00", "wake": "2026-10-20T07:30", "vacation": away]
    let list: [String: Any] = ["date": "2026-10-19", "vacation": away, "items": [["item_id": 5, "title": "Call the bank", "area": NSNull(),
        "preset": "Errand", "ticked": false, "done": false, "timed_min": 0]] as [[String: Any]]]
    let on = { (timed: Bool) in snapshotOf(changed { json in
        json["days"] = [day]; json["break_days"] = [list]
        if !timed { json["timer"] = NSNull() }
    }) }
    let g = Glance.of(on(false), at: at93947)
    check(g.kind == .breakDay && g.then.map(\.title) == ["Chem lab", "Late show"], "its events alone: \(g.then.map(\.title))")
    check(TimerState.of(on(true), at: at93947)?.nextTitle == "Chem lab", "the live timer: \(TimerState.of(on(true), at: at93947)?.nextTitle ?? "-")")
    check(on(true).nextAfter("2026-10-19T09:39", besides: [1])?.title == "Chem lab", "the Now sheet")
    let eve = Glance.of(on(false), at: Words.date("2026-10-18T22:00", in: ny)!)
    check(eve.kind == .next && eve.title == "Chem lab", "the evening before, its first event: \(eve.title)")
    check(snapshotOf(fixture).nextAfter("2026-10-19T09:39", besides: [1])?.title == "Call the bank", "no break: its work, as before")
}

await test("the night before a break is drawn and said, the night after its last day isn't (24 Dec, the audit)") {
    // bed at 2:30am: work planned at 12:15am on a break's first date was on no day, though Friday planned it there: the
    // phone went by the date, Friday by the planning day, which runs to your day start
    let on = { (away: [String], times: [(String, String)]) -> Snapshot in
        snapshotOf(changed { json in
            json["timer"] = NSNull()
            json["days"] = ["2026-10-19", "2026-10-20", "2026-10-21"].map { date -> [String: Any] in
                let v: [String: Any] = ["id": 1, "name": "Long weekend", "mode": "off", "day_n": 1, "days": 1, "work_min": 0, "keep_sleep": false, "things": 0, "ticked": 0]
                return ["date": date, "cap_hours": 10.0, "bedtime": "\(date)T22:00", "core": "\(date)T23:00", "wake": "\(Words.adding(1, to: date)!)T07:30",
                        "vacation": away.contains(date) ? v : NSNull()]
            }
            var plan = json["plan"] as! [String: Any]
            let one = (plan["blocks"] as! [[String: Any]])[0]
            plan["blocks"] = times.map { start, end -> [String: Any] in
                var b = one
                (b["key"], b["start"], b["end"]) = ("T1@\(start)", start, end)
                return b
            }
            plan["fixed"] = [[String: Any]]()
            json["plan"] = plan
        })
    }
    let night = [("2026-10-20T00:15", "2026-10-20T02:15"), ("2026-10-20T14:00", "2026-10-20T15:00")]
    let eve = on(["2026-10-20"], night)
    check(eve.day("2026-10-20").map(\.start) == ["2026-10-20T00:15"], "the eve's night is drawn, the break's afternoon isn't: \(eve.day("2026-10-20").map(\.start))")
    check(eve.nextAfter("2026-10-19T23:00", besides: [])?.start == "2026-10-20T00:15", "and it's what's next: \(eve.nextAfter("2026-10-19T23:00", besides: [])?.start ?? "-")")
    if case .on(let block) = Day.now(eve, at: "2026-10-20T00:30") { check(block.start == "2026-10-20T00:15", block.start) } else { check(false, "at 12:30am you're on it") }
    let last = on(["2026-10-19"], night)
    check(last.day("2026-10-20").map(\.start) == ["2026-10-20T14:00"], "the night after the break's last day is still the break's: \(last.day("2026-10-20").map(\.start))")
    check(last.nextAfter("2026-10-19T23:00", besides: [])?.start == "2026-10-20T14:00", "nor said as next")
}

await test("a new event's day changed after its repeat: it repeats on the new day (23 Dec, the audit)") {
    // "Every week on Wednesday", then Starts to Thursday: on Thursday once and on Wednesdays after, the row left blank
    func moved(_ row: Int, _ to: String) -> EventDraft {
        var d = EventDraft(title: "Club", start: "2026-10-21T15:00", end: "2026-10-21T16:00")
        d.every = d.repeatChoices[row].value
        d.move(to: to)
        return d
    }
    for row in 0..<6 {
        let d = moved(row, "2026-10-22T15:00")
        check(d.every == d.repeatChoices[row].value, "row \(row): \(d.every)")
        check(moved(row, "2026-10-21T18:00").every == EventDraft(start: "2026-10-21T18:00", end: "2026-10-21T19:00").repeatChoices[row].value, "row \(row), its time alone changed")
    }
    check(moved(2, "2026-10-22T15:00").every == "rrule:FREQ=WEEKLY;BYDAY=TH", "weekly: \(moved(2, "2026-10-22T15:00").every)")
    check(moved(3, "2026-10-24T15:00").every == "rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=SA", "every other week")
    check(moved(5, "2026-11-03T15:00").every == "rrule:FREQ=MONTHLY;BYMONTHDAY=3", "monthly, another month")
    check(moved(1, "2026-10-22T15:00").every == "rrule:FREQ=DAILY" && moved(0, "2026-10-22T15:00").every.isEmpty, "every day, or never: as they are")
    var own = EventDraft(title: "Club", start: "2026-10-21T15:00", end: "2026-10-21T16:00")
    own.every = "rrule:FREQ=YEARLY"
    own.move(to: "2026-10-22T15:00")
    check(own.every == "rrule:FREQ=YEARLY", "a rule none of the choices has: left alone")
    var day = moved(2, "2026-10-22T15:00")
    day.setAllDay(true)
    day.move(to: "2026-10-23T00:00")
    check(day.every == "rrule:FREQ=WEEKLY;BYDAY=FR", "all day, its day changed: \(day.every)")
}

await test("a due ticked off comes back when the Mac refuses or it's undone (23 Dec, the audit)") {
    // the Due row kept its own list of what was ticked: after Undo the line stayed crossed out, its circle dead. It draws
    // the snapshot's dues alone, so they have to say it
    defer { Clock.hold(nil) }
    atFixture()
    let (phone, zone) = await linked()
    let due = { (phone.shown?.dues ?? []).map(\.itemId).sorted() }
    check(due() == [1, 4], "both due: \(due())")
    await phone.done(4)
    check(due() == [1], "ticked: gone at once")
    zone.macAnswers(zone.commands[0], ok: false, message: "That's done already")
    await phone.refresh()
    check(due() == [1, 4], "refused: due again: \(due())")
    phone.dismiss(phone.said)
    await phone.done(4)
    zone.macAnswers(zone.commands[0], ok: true, message: "Done", id: 77, generation: 9)
    await phone.refresh()
    await phone.undo(phone.said!)
    check(due() == [1, 4], "undone: due again: \(due())")
}

await test("a day with nothing on it says so by today's date, and not when it has an all-day event (23 Dec, the audit)") {
    // it went by the day the Mac last sent, and called a holiday's day empty
    var s = snapshotOf(changed { $0["timer"] = NSNull() })  // made on the 19th
    s.plan.fixed.append(Snapshot.Event(id: 70, title: "Holiday", start: "2026-10-23T00:00", end: "2026-10-24T00:00"))
    let words = { (days: [String], now: String) in s.nothingOn(days, showing: Showing(), now: now) }
    check(words(["2026-10-24"], "2026-10-19T09:00") == "Nothing planned.", "\(words(["2026-10-24"], "2026-10-19T09:00") ?? "-")")
    check(words(["2026-10-23"], "2026-10-19T09:00") == nil, "a holiday: something is on it")
    check(words(["2026-10-23", "2026-10-24"], "2026-10-19T09:00") == nil && words(["2026-10-19"], "2026-10-19T09:00") == nil, "one of two days has something")
    check(words(["2026-10-28"], "2026-10-23T09:00") == "Nothing planned.", "within the week, by the phone's day: \(words(["2026-10-28"], "2026-10-23T09:00") ?? "-")")
    s.pastFrom = "2026-10-19"
    check(words(["2026-10-17"], "2026-10-26T09:00")?.hasPrefix("Before Mon, Oct 19") == true, "past what it has: \(words(["2026-10-17"], "2026-10-26T09:00") ?? "-")")
}

await test("a tile's words grow with the phone's text size, as far as the tile has room (23 Dec, the audit)") {
    // at any text size they stayed 11 to 13 points
    let usual: [(Double, Double, Day.TileText)] = [(60, 300, .init(title: 13, time: 11, lines: 2)), (120, 300, .init(title: 13, time: 11, lines: 5)),
        (30, 300, .init(title: 13, time: 11, lines: 1)), (15, 300, .init(title: 11.5, time: 11, lines: 1)), (60, 70, .init(title: 11.5, time: 11, lines: 2)),
        (44, 300, .init(title: 13, time: 11, lines: 2))]
    for (height, width, was) in usual {
        check(Day.tileText(height: height, width: width, grown: 1) == was, "\(height)×\(width) at the usual size: as it was: \(Day.tileText(height: height, width: width, grown: 1))")
        check(Day.tileText(height: height, width: width, grown: 0.85) == was, "a smaller text size: never smaller than that")
        for grown in stride(from: 1.1, through: 3.5, by: 0.2) {
            let t = Day.tileText(height: height, width: width, grown: grown)
            check(t.title >= was.title && t.time >= was.time && t.lines >= 1, "\(grown): never smaller: \(t)")
            let words = Double(t.lines) * t.title * 1.2 + (height >= 44 ? t.time * 1.2 : 0)
            if t.title > was.title { check(words <= max(height - 2, 18) - (height < 30 ? 2 : 8), "\(height)×\(width) at \(grown): within the tile: \(t) is \(words)") }
        }
    }
    check(Day.tileText(height: 120, width: 300, grown: 1.5) == .init(title: 19.5, time: 16.5, lines: 3), "two hours at half as large again: \(Day.tileText(height: 120, width: 300, grown: 1.5))")
    check(Day.tileText(height: 60, width: 300, grown: 1.3).title > 16, "an hour, two steps up: \(Day.tileText(height: 60, width: 300, grown: 1.3))")
    check(Day.tileText(height: 240, width: 70, grown: 2).title < 13, "a narrow one: a word still fits: \(Day.tileText(height: 240, width: 70, grown: 2))")
    check(Day.tileText(height: 300, width: 340, grown: 3.5).title <= 24, "never past what a tile reads at")
}

await test("a running timer's card offers no Pin, Lock or Might not happen (23 Dec, the audit)") {
    // pinned, it said so and nothing changed: its stretch is what has happened, not a planned time
    let kind = { (edit: (inout Snapshot.Block) -> Void) -> String in
        var b = Snapshot.Block(key: "T1@2026-10-19T09:00", itemId: 1, title: "Essay", start: "2026-10-19T09:00", end: "2026-10-19T11:00")
        edit(&b)
        return Day.cardKind(of: b)
    }
    check(!Day.pinnable(kind { $0.look = "running" }), "timing now")
    for over in [kind { $0.look = "sitting" }, kind { $0.look = "meal" }, kind { $0.look = "eating" }, kind { $0.state = "missed" }, kind { $0.state = "done" }, kind { $0.fixed = true }] {
        check(!Day.pinnable(over), over)
    }
    for ahead in [kind { _ in }, kind { $0.pinned = "locked" }, kind { $0.pinned = "preferred" }, kind { $0.tentative = true }] {
        check(Day.pinnable(ahead), ahead)
    }
}

// MARK: - the audit of 23 Dec: the phone's other screens

await test("the sleep tap goes by the phone's clock once the Mac sleeps (23 Dec, the audit)") {
    // the Mac closed at 4pm, or just after you went to bed: it had offered nothing yet, so the phone never could
    typealias Sleep = Snapshot.Sleep
    let at4 = { (sleep: Sleep, made: String) -> Snapshot in
        var s = snapshotOf(changed { $0["made"] = made; $0["timer"] = NSNull() })
        s.sleep = sleep
        return s
    }
    let last = Sleep.Night(date: "2026-10-18", bed: "2026-10-18T23:20", up: "2026-10-19T07:30")
    let day = at4(Sleep(on: true, up: "2026-10-19T07:30", ready: "2026-10-19T08:30", nights: [last]), "2026-10-19T16:00")
    check(day.sleepTap(at: "2026-10-19T16:05") == nil, "4pm: nothing yet")
    check(day.sleepQuiet(at: "2026-10-19T16:05").hasSuffix("Friday asks again this evening."), "this evening's still to come")
    check(day.sleepTap(at: "2026-10-19T18:30") == "done", "the evening: done with work (from 6pm)")
    check(day.sleepTap(at: "2026-10-19T23:00") == "done" && day.sleepTap(at: "2026-10-20T00:30") == "done", "that night too")
    check(day.sleepTap(at: "2026-10-20T04:10") == nil || day.sleepTap(at: "2026-10-20T04:10") == "up", "the day turned")
    check(day.sleepTap(at: "2026-10-20T08:00") == "up", "nothing tapped that night: up, in the morning")
    check(day.sleepTap(at: "2026-10-20T16:00") == nil, "not in the afternoon")
    // timing work: not "done with work" yet
    var working = day
    working.timer = snapshotOf(fixture).timer
    check(working.sleepTap(at: "2026-10-19T20:00") == nil, "still working")
    // to bed at 11:30pm, the Mac asleep within the hour: its last plan asks nothing
    let tonight = Sleep.Night(date: "2026-10-19", bed: "2026-10-19T23:30")
    let bed = at4(Sleep(on: true, up: "2026-10-19T07:30", ready: "2026-10-19T08:30", nights: [tonight, last]), "2026-10-19T23:31")
    check(bed.sleepTap(at: "2026-10-19T23:35") == nil && bed.sleepTap(at: "2026-10-20T00:20") == nil, "just gone to bed")
    check(bed.sleepQuiet(at: "2026-10-19T23:35") == "Nothing to mark now. Friday asks in the morning.", bed.sleepQuiet(at: "2026-10-19T23:35"))
    check(bed.sleepTap(at: "2026-10-20T07:30") == "up", "up in the morning")
    check(bed.sleepTap(at: "2026-10-20T20:00") != "up", "not into the next evening")
    // each tap here goes on to the next, the Mac still asleep
    let up = Phone.apply(.sleepMarked(kind: "up", at: "2026-10-20T07:30"), to: bed, local: -1)
    check(up.sleepTap(at: "2026-10-20T07:40") == "ready", "up: then ready to work")
    check(up.sleepTap(at: "2026-10-20T13:00") == nil, "hours later: not any more")
    check(up.sleep?.nights?.first?.up == "2026-10-20T07:30" && up.sleep?.nights?.count == 2, "in that night's row")
    let ready = Phone.apply(.sleepMarked(kind: "ready", at: "2026-10-20T08:20"), to: up, local: -2)
    check(ready.sleepTap(at: "2026-10-20T09:00") == nil, "ready: nothing till the evening")
    let done = Phone.apply(.sleepMarked(kind: "done", at: "2026-10-19T21:00"), to: day, local: -1)
    check(done.sleepTap(at: "2026-10-19T21:05") == "bed", "done with work: to bed next")
    let gone = Phone.apply(.sleepMarked(kind: "bed", at: "2026-10-19T23:10"), to: done, local: -2)
    check(gone.sleepTap(at: "2026-10-19T23:15") == nil, "in bed: asked in the morning")
    check(gone.sleepQuiet(at: "2026-10-19T23:15").hasSuffix("Friday asks in the morning."), gone.sleepQuiet(at: "2026-10-19T23:15"))
    check(gone.sleepTap(at: "2026-10-20T06:00") == "up", "and it is")
    check(gone.sleep?.nights?.first == Sleep.Night(date: "2026-10-19", bed: "2026-10-19T23:10"), "in Recent nights at once")
    // the Mac heard just now: what it says, its learned hours in it
    var fresh = at4(Sleep(on: true, next: "ready", up: "2026-10-19T07:30", nights: [last]), "2026-10-19T13:00")
    check(fresh.sleepTap(at: "2026-10-19T13:05") == "ready", "its word, while its plan is new")
    fresh.sleep?.next = nil
    check(fresh.sleepTap(at: "2026-10-19T13:05") == nil, "its nothing too")
    var away = day  // a break that doesn't keep your sleep: no tap asked for, as the Mac's
    away.days = day.days?.map { d in
        var d = d
        if d.date == "2026-10-19" { d.vacation = .init(id: 1, name: "Trip", mode: "off", dayN: 1, days: 1, workMin: 0, keepSleep: false) }
        return d
    }
    check(away.sleepTap(at: "2026-10-19T19:00") == nil && away.sleepTap(at: "2026-10-20T08:00") == "up", "on a break")
    var none = day
    none.days = nil
    check(none.sleepTap(at: "2026-10-19T19:00") == "done" && none.sleepTap(at: "2026-10-20T08:00") == "up", "a Mac that sends no bedtimes")
    none.sleep = nil
    check(none.sleepTap(at: "2026-10-19T19:00") == nil, "not tracked")
}

await test("a time picked for a timer is the last such time gone by, over midnight too (23 Dec, the audit)") {
    // a wheel of hours and minutes kept today: 11:30pm picked at 8am was tonight, and sprang back to now
    check(Words.lately("2026-10-20T23:30", now: "2026-10-20T08:00") == "2026-10-19T23:30", "last night's")
    check(Words.lately("2026-10-20T23:50", now: "2026-10-20T00:20") == "2026-10-19T23:50", "just past midnight")
    check(Words.lately("2026-10-19T01:00", now: "2026-10-20T08:00") == "2026-10-20T01:00", "the wheel on yesterday: today's")
    check(Words.lately("2026-10-20T07:59", now: "2026-10-20T08:00") == "2026-10-20T07:59", "today's")
    check(Words.lately("2026-10-20T08:00", now: "2026-10-20T08:00") == "2026-10-20T08:00", "now is now")
    check(Words.lately("2026-03-01T23:00", now: "2026-03-01T08:00") == "2026-02-28T23:00", "over a month's end")
    let words = Words(clock: "12h")
    let stop = { words.pickedWords($0, started: "2026-10-19T22:00", stopping: true, now: "2026-10-20T08:00") }
    check(stop("2026-10-20T07:00") == (nil, true), "after it started, today: nothing to say")
    check(stop("2026-10-19T23:30") == ("Yesterday, 11:30pm", true), "\(stop("2026-10-19T23:30"))")
    check(stop("2026-10-19T21:30") == ("You started at 10pm yesterday. Pick a time after that.", false), "\(stop("2026-10-19T21:30"))")
    check(stop("2026-10-19T22:00").ok == false, "the start itself: no time at all")
    let same = words.pickedWords("2026-10-20T07:00", started: "2026-10-20T07:30", stopping: true, now: "2026-10-20T08:00")
    check(same == ("You started at 7:30am. Pick a time after that.", false), "\(same)")
    let start = words.pickedWords("2026-10-19T21:00", started: "2026-10-19T22:00", stopping: false, now: "2026-10-20T08:00")
    check(start == ("Yesterday, 9pm", true), "when you started: any time gone by, \(start)")
}

await test("the Inbox says what waits in the Mac's, as its alert did (23 Dec, the audit)") {
    // "New in your Inbox" for a suggestion, then the phone's Inbox: "Nothing waiting."
    let inbox = { (asked: Bool, n: Int?) -> String? in
        snapshotOf(changed { json in
            if !asked { json["decisions"] = [] }
            json["suggestions"] = n.map { $0 as Any } ?? NSNull()
        }).inboxWords
    }
    // 24 Dec, the audit: with a gap in the day or two copies waiting on the Mac it said "Nothing waiting." too: it can't
    // know, so it says only what it does
    let none = "No questions for you here. Anything else is in Friday's Inbox on your Mac."
    check(inbox(false, 0) == none && inbox(false, nil) == none, "\(inbox(false, 0) ?? "-")")
    check(inbox(false, 1) == "1 suggestion waits in Friday's Inbox on your Mac.", "\(inbox(false, 1) ?? "-")")
    check(inbox(false, 3) == "3 suggestions wait in Friday's Inbox on your Mac.", "\(inbox(false, 3) ?? "-")")
    check(inbox(true, 2) == "2 suggestions wait in Friday's Inbox on your Mac.", "under your questions too")
    check(inbox(true, 0) == nil, "questions alone")
}

await test("each thing said is its own: the same words twice are two, and said aloud once each (23 Dec, the audit)") {
    // the toast's six seconds went by its words: a second answer's toast went at once, its Undo with it
    let (phone, zone) = await linked()
    await phone.add("Milk")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added Milk", id: 1)
    await phone.refresh()
    let first = phone.said!
    check(phone.saysAloud(first), "said aloud")
    check(!phone.saysAloud(first), "not again by the sheet's toast over it")
    await phone.add("Milk")
    zone.macAnswers(zone.commands[0], ok: true, message: "Added Milk", id: 2)
    await phone.refresh()
    let second = phone.said!
    check(second.id != first.id, "its own six seconds")
    check(phone.saysAloud(second), "and said aloud")
    check(phone.said?.id == second.id && phone.saysAloud(phone.said!) == false, "read again: the same one")
}

await test("an empty To-do says what the view leaves out (23 Dec, the audit)") {
    // grouped by Due with nothing due this week, or everything left overdue and hidden: "Nothing to do", with a tick
    let now = "2026-10-19T09:00", today = "2026-10-19"
    let list = { (todos: [[String: Any]]) in snapshotOf(changed { $0["todos"] = todos; $0["next"] = [String: Any]() }) }
    let essay: [String: Any] = ["id": 1, "title": "Essay", "preset": "Assignment"]
    let late = essay.merging(["due": "2026-10-18T12:00", "firmness": "hard"]) { $1 }
    let far = essay.merging(["due": "2026-11-30T12:00"]) { $1 }
    let words = { (s: Snapshot, view: ListView) -> Lists.Empty? in
        s.todoGroups(view, today: today, now: now).isEmpty ? s.todoEmpty(view, today: today, now: now) : nil
    }
    let due = ListView(group: "Due"), when = ListView()
    var hiding = when, both = due
    hiding.hideOverdue = true
    both.hideOverdue = true
    let nothing = Lists.Empty(title: "Nothing to do", words: "Add a to-do with +, as you would on your Mac.")
    check(words(list([]), when) == nothing && words(list([]), due) == nothing && words(list([]), hiding) == nothing, "none at all")
    for todo in [essay, far] {
        let said = words(list([todo]), due)
        check(said == Lists.Empty(title: "Nothing due in the next week, and nothing overdue that still matters."), "\(String(describing: said))")
    }
    let hidden = Lists.Empty(title: "Only overdue to-dos, and they're hidden", showsOverdue: true)
    check(words(list([late]), hiding) == hidden, "\(String(describing: words(list([late]), hiding)))")
    check(words(list([late]), both) == hidden, "in Due too")
    let mixed = words(list([late, far.merging(["id": 2]) { $1 }]), both)
    check(mixed == Lists.Empty(title: "Nothing due in the next week, and what's overdue is hidden", showsOverdue: true), "\(String(describing: mixed))")
    check(words(list([late]), when) == nil && words(list([late]), due) == nil, "shown: nothing to say")
}

await test("the Due view: one due as your day starts is under the day before, in its place (24 Dec, the audit)") {
    let due = { (id: Int, at: String) -> [String: Any] in ["id": id, "title": "T\(id)", "preset": "Assignment", "due": at, "firmness": "hard"] }
    let groups = { (todos: [[String: Any]], now: String) -> [String] in
        snapshotOf(changed { $0["todos"] = todos; $0["next"] = [String: Any]() })
            .todoGroups(ListView(group: "Due"), today: String(now.prefix(10)), now: now).map { "\($0.name): \($0.todos.map(\.id))" }
    }
    let nights = groups([due(1, "2026-10-21T03:00"), due(2, "2026-10-21T04:00"), due(3, "2026-10-21T09:00")], "2026-10-19T09:00")
    check(nights == ["Tomorrow: [2]", "Wed 21: [1, 3]"], "\(nights)")
    let after = groups([due(1, "2026-10-20T03:00"), due(2, "2026-10-20T04:00"), due(3, "2026-10-20T09:00")], "2026-10-20T01:00")
    check(after == ["Today: [1, 2, 3]"], "past midnight, still today's: \(after)")
}

await test("why iCloud can't be reached is said with a plan on the phone too, and once (23 Dec, the audit)") {
    // signed out, the banner said "goes when it's back", and nothing said to sign in; the first screen said it twice
    let sign = "Sign in to iCloud in Settings on this iPhone, with the Apple ID your Mac uses."
    let offline = "This iPhone isn't online.", busy = "iCloud is busy. Friday tries again by itself."
    let banner = { Phone.cloudWords(iCloud: $0, failed: $1, reachable: $2) }
    check(banner(nil, nil, true) == nil && banner(sign, nil, true) == nil, "reached: nothing")
    check(banner(sign, "iCloud can't be reached right now.", false) == "\(sign) What you change waits here.", "\(banner(sign, nil, false) ?? "-")")
    check(banner(nil, offline, false) == "\(offline) What you change waits here.", "\(banner(nil, offline, false) ?? "-")")
    check(banner(nil, nil, false) == "Can't reach iCloud. What you change waits here and goes when it's back.", "no reason known")
    let first = { Phone.firstWords(iCloud: $0, failed: $1) }
    check(first(nil, nil) == nil && first(sign, offline) == sign, "the account first")
    check(first(nil, "iCloud can't be reached right now.") == "iCloud can't be reached right now. Friday keeps trying.",
          first(nil, "iCloud can't be reached right now.") ?? "-")
    check(first(nil, busy) == busy, first(nil, busy) ?? "-")
    check(first(nil, offline) == "Can't reach iCloud right now: \(offline) Friday keeps trying.", first(nil, offline) ?? "-")
}

await test("a meal after midnight stays on the day you're living (23 Dec, the audit)") {
    // at 12:30am dinner left Today's list, and a snack eaten then went as the Mac answered
    var s = snapshotOf(fixture)
    let dinner = Snapshot.Meals.Meal(id: 1, kind: "dinner", date: "2026-10-19", start: "2026-10-19T18:00", end: "2026-10-19T18:40")
    s.meals = Snapshot.Meals(on: true, eating: nil, days: [.init(date: "2026-10-19", meals: [dinner])], next: nil)
    check(s.mealsToday(at: "2026-10-19T19:00") == [dinner] && s.mealsToday(at: "2026-10-20T00:30") == [dinner], "dinner, past midnight")
    check(s.mealsToday(at: "2026-10-20T04:00").isEmpty, "a new day from 4am")
    var night = Phone.apply(.mealStarted(kind: "snack", at: "2026-10-20T00:30"), to: s, local: -1)
    night = Phone.apply(.mealEnded(at: "2026-10-20T00:40"), to: night, local: -2)
    check(night.mealsToday(at: "2026-10-20T00:45").map(\.kind) == ["dinner", "snack"], "\(night.meals?.days ?? [])")
    let noon = Phone.apply(.mealStarted(kind: "lunch", at: "2026-10-20T12:30"), to: s, local: -1)
    check(noon.meals?.eating?.date == "2026-10-20", "by day, its own")
}

await test("other ways: stopped says so, one sitting is one, and old ones are planned afresh (23 Dec, the audit)") {
    let began = nine
    var finding = OtherWays.Finding(began: began)
    let way = OtherWays.Way(weights: [:], seed: 1, summary: "Earlier", blocks: [], hours: 2, sessions: 1, late: [:], ruleTotals: [:], signature: "a")
    check(OtherWays.heading(finding.stopped(), now: began).0 == "Stopped.", OtherWays.heading(finding.stopped(), now: began).0)
    let one = finding.found(way, tries: 6, wanted: 2, now: began).stopped()
    check(OtherWays.heading(one, now: began).0 == "Stopped: the ways found so far.", OtherWays.heading(one, now: began).0)
    check(OtherWays.tags(way)[1] == "1 sitting", OtherWays.tags(way)[1])
    let after = { began.addingTimeInterval($0 * 60) }
    check(OtherWays.stale(nil, now: began), "none yet")
    check(!OtherWays.stale(finding, now: after(30)), "still planning")
    check(OtherWays.stale(finding.failed("Friday on your Mac didn't answer."), now: began), "an old failure isn't news")
    finding.state = .done
    check(!OtherWays.stale(finding, now: after(5)) && OtherWays.stale(finding, now: after(11)), "found over ten minutes ago: your week moved on")
    check(OtherWays.stale(one, now: after(11)) && !OtherWays.stale(one, now: after(5)), "stopped, the same")
}

await test("Return adds a to-do; lines pasted wait to be looked at (23 Dec, the audit)") {
    // "Buy milk" and "Call mom" pasted were one to-do, "Buy milkCall mom", added before you could look
    check(Lists.typed("Buy milk", "Buy milk\n") == ("Buy milk", true), "Return")
    check(Lists.typed("Buy milk", "Buy\n milk") == ("Buy milk", true), "Return in the middle")
    check(Lists.typed("Buy mil", "Buy milk") == ("Buy milk", false), "a letter")
    for lines in ["Buy milk\nCall mom", "Buy milk\r\nCall mom", "Buy milk\n\nCall mom"] {
        check(Lists.typed("", lines) == ("Buy milk Call mom", false), "pasted: \(Lists.typed("", lines))")
    }
    check(Lists.typed("Tue: ", "Tue: Buy milk\nCall mom") == ("Tue: Buy milk Call mom", false), "after what was there")
    check(Lists.typed("", "Buy milk\n").adds == false, "one line, copied with its end")
}

await test("Return adds a to-do when it comes with the last letters, however fast you type (30 Dec)") {
    // the last letter and Return in one change read as pasted: "Call the dentist" stayed in the box, not added
    for was in ["Call the dentis", "Call the ", "C"] {
        check(Lists.typed(was, "Call the dentist\n") == ("Call the dentist", true), "Return with what came after \(was)")
    }
    check(Lists.typed("Buy milk", "Buy milk\n\n") == ("Buy milk", true), "Return twice")
    check(Lists.typed("Buy mil", "Buy milk\r\n") == ("Buy milk", true), "a keyboard's own line end")
    for (was, now) in [("Buy ", "Buy milk\nCall mom"), ("Buy ", "Buy milk\nCall mom\n"), ("Buy milk", "Call mom\n")] {
        check(!Lists.typed(was, now).adds, "pasted, so it waits: \(was) to \(now)")
    }
}

await test("a widget with no plan yet says to open Friday, never a made-up next thing (23 Dec, the audit)") {
    let none = Glance.noPlan
    check(none.kind == .nothing && none.nothingWords == "Open Friday to see your day", "\(none.kind) \(none.title)")
    check(Glance().nothingWords == "Nothing planned", "a plan with nothing on it")
}

await test("a widget's ring is drawn as of its own moment, red past the estimate (23 Dec, the audit)") {
    // iOS draws a widget's moments ahead: those made for past the estimate were drawn before it, as a full ring
    let from = Date().addingTimeInterval(-1800), to = from.addingTimeInterval(3600)  // half way through, now
    check(Glance.ring(from: from, to: to, at: Date()) == .running, "now: it runs by itself")
    check(Glance.ring(from: from, to: to, at: to) == .still(1), "the moment it runs out: \(Glance.ring(from: from, to: to, at: to))")
    check(Glance.ring(from: from, to: to, at: to.addingTimeInterval(900)) == .still(1.25), "15 minutes over: the extra")
    let gone = Date().addingTimeInterval(-7200)  // an estimate already over, an entry from before it
    check(Glance.ring(from: gone, to: gone.addingTimeInterval(3600), at: gone.addingTimeInterval(1800)) == .running, "not by the clock it's drawn at")
    check(Glance.ring(from: from, to: to, at: Date(), past: true) != .running, "the live timer, stale")
    check(Glance.ring(from: from, to: nil, at: Date()) == .still(nil) && Glance.ring(from: nil, to: nil, at: Date()) == .still(nil), "no estimate")
}

await test("a glance's tap goes to what it says, or today (23 Dec, the audit)") {
    let link = { GlanceLink(URL(string: $0)!) }
    check(link("friday://now") == .now && link("friday://today") == .today && link("friday://day/2026-10-20") == .day("2026-10-20"), "each")
    check(link("friday://day/soon") == .today && link("friday://day") == .today, "no such day: today")
    check(link("https://friday-scheduler.com") == nil, "not one of ours")
}

await test("an event whose calendar can't be changed here says which it is, in its card and as you edit (23 Dec, the audit)") {
    // Edit offered the calendars, the pick did nothing, and one Friday doesn't write to said "Only Friday"
    var s = snapshotOf(fixture)
    s.calendarTargets = [Snapshot.Target(id: "w", name: "Work", via: "google", account: nil, color: nil)]
    var e = s.plan.fixed.first { $0.title == "Chem lab" }!
    e.calendar = nil
    check(s.calendarWords(e) == nil, "only in Friday: to be picked")
    e.calendar = "Work"
    e.savesToCalendar = true
    check(s.calendarWords(e) == nil, "one Friday writes to: to be picked")
    e.calendarRepeat = true
    check(s.calendarWords(e) == "Work · its repeat moves there", s.calendarWords(e) ?? "-")
    e.calendarRepeat = nil
    e.calendar = "Holidays"
    check(s.calendarWords(e) == "Holidays", s.calendarWords(e) ?? "-")
}

await test("a break day's empty list says so for whichever day it is (23 Dec, the audit)") {
    // opened from the band of a day next week: "Off: nothing planned today."
    let v = { (mode: String) in Snapshot.Break(id: 1, name: "Fall break", mode: mode, dayN: 1, days: 2, workMin: 60, things: 0, ticked: 0) }
    check(Lists.breakEmpty(v("off")) == "Off: nothing to do.", Lists.breakEmpty(v("off")))
    check(Lists.breakEmpty(v("light")) == "Nothing to do.", Lists.breakEmpty(v("light")))
}

// MARK: - the second audit, 24 Dec: the zone, and what a change shows at once

await test("an answer read with a plan saved just before it: the change stays till a plan has it (24 Dec, the audit)") {
    // the answers of a read were heard before its plans: a to-do just added, or a Pause, went from the screen for
    // seconds while the toast said it was done
    let (phone, zone) = await linked()
    await phone.add("Milk")
    await phone.stop(done: false)
    let sent = zone.inOrder
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:01" })  // the round before the answers
    zone.macAnswers(sent[0], ok: true, message: "Added Milk", id: 1)
    zone.macAnswers(sent[1], ok: true, message: "Timer stopped", id: 2)
    await phone.refresh()
    check(phone.shown!.todos.contains { $0.title == "Milk" }, "added: still there")
    check(phone.shown!.timer == nil, "paused: still paused")
    check(!zone.records.keys.contains { $0.hasPrefix("result/") }, "the answers taken out")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:02"; $0["timer"] = NSNull() })
    await phone.refresh()
    check(phone.sent.isEmpty, "a plan made after them: in it now: \(phone.sent.map(\.name))")
    // done, shown on the plan's blocks: its to-do doesn't come back open with a plan from before the answer
    await phone.done(5)
    let done = zone.commands[0]
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:03"; $0["timer"] = NSNull() })
    zone.macAnswers(done, ok: true, message: "Marked done", id: 3, generation: 90_000)
    await phone.refresh()
    check(!phone.shown!.todos.contains { $0.id == 5 }, "done: still off the list")
    // another Mac's plan is weighed after all of it
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:40" }, mac: "mac-2")
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:39"; $0["generation"] = 90_001 })
    await phone.refresh()
    check(phone.shown?.made == "2026-10-19T09:39", "its own, though the other's came before it: \(phone.shown?.made ?? "")")
}

await test("opened again before the next plan came, what the Mac has made still shows (24 Dec, the audit)") {
    // the kept plan was taken for one just come: it dropped every change answered since it was made, so offline the
    // to-do just added wasn't there, and the timer just started had stopped
    let keep = MemoryKeep(), zone = MemoryZone()
    zone.macSaves(fixture)
    let first = Phone(store: zone, keep: keep)
    await first.refresh()
    await first.add("Milk")
    await first.done(5)
    for command in zone.inOrder { zone.macAnswers(command, ok: true, message: "Done", id: 1, generation: 90_000) }
    await first.refresh()
    zone.offline = true
    let again = Phone(store: zone, keep: keep)
    check(again.shown?.todos.contains { $0.title == "Milk" } == true, "the to-do added")
    check(again.shown?.todos.contains { $0.id == 5 } == false, "the one done, off the list")
    check(again.sent.count == 2 && again.shown?.made == "2026-10-19T09:00", "both kept: \(again.sent.map(\.name))")
    await again.refresh()
    zone.offline = false
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:01"; $0["generation"] = 90_000 })
    await again.refresh()
    check(again.sent.isEmpty, "and gone once a plan has them")
    // what a kept plan is still weighed by: a shape this phone doesn't know
    keep.kept = Kept(snapshot: ["version": "99", "body": "x"], token: nil, sent: [], counter: 0)
    check(Phone(store: zone, keep: keep).newerMac, "a newer Friday's: said")
    keep.kept = Kept(snapshot: ["version": "1", "body": "x"], token: nil, sent: [], counter: 0)
    let odd = Phone(store: zone, keep: keep)
    check(odd.unreadable && odd.shown == nil, "one it can't read: said")
}

await test("a refusal read while Friday was closed is said when it opens (24 Dec, the audit)") {
    // the change went, its words were only in memory, and iOS had closed Friday by the time it was opened
    let keep = MemoryKeep(), zone = MemoryZone()
    zone.macSaves(fixture)
    let behind = Phone(store: zone, keep: keep)
    await behind.refresh()
    await behind.add("One")
    await behind.add("Two")
    let sent = zone.inOrder
    zone.macAnswers(sent[0], ok: false, message: "One: no")
    zone.macAnswers(sent[1], ok: false, message: "Two: no")
    await behind.refresh()  // iCloud's push, with no window
    let opened = Phone(store: zone, keep: keep)
    check(opened.said == Said(message: "One: no", ok: false, undo: nil), "said: \(String(describing: opened.said))")
    opened.dismiss(opened.said)
    check(opened.said?.message == "Two: no", "then the next")
    let third = Phone(store: zone, keep: keep)
    check(third.said?.message == "Two: no", "one seen isn't said again: \(String(describing: third.said))")
    third.dismiss(third.said)
    check(Phone(store: zone, keep: keep).said == nil, "all seen")
    // a file kept by the Friday before this says none
    var kept = try JSONSerialization.jsonObject(with: JSONEncoder().encode(keep.kept!)) as! [String: Any]
    kept["refused"] = nil
    let old = try JSONDecoder().decode(Kept.self, from: JSONSerialization.data(withJSONObject: kept))
    check(old.snapshot != nil && old.refused == nil, "an older kept file still reads")
}

await test("a change iCloud lost for now isn't overtaken by the next (24 Dec, the audit)") {
    // anything but "offline" or "busy" was taken for iCloud refusing that change for good: the Start's save was lost,
    // the Pause after it went, and the Mac paused nothing, then started a timer that ran on
    let (phone, zone) = await linked()
    zone.offline = true
    await phone.start(5, "Call the bank")
    zone.offline = false
    zone.failing = [MemoryZone.Lost()]
    await phone.stop(5, done: false)
    check(zone.commands.isEmpty && phone.unsent != nil, "the next waits too: \(zone.inOrder.map { $0.fields["name"] ?? "" })")
    await phone.refresh()
    check(zone.inOrder.map { $0.fields["name"] } == ["start", "stop"] && phone.unsent == nil, "in the order tapped: \(zone.inOrder.map { $0.fields["name"] ?? "" })")
    // the zone gone (Friday's data deleted in iCloud's settings): the save after makes it again, so the same change goes
    let (second, made) = await linked()
    made.offline = true
    await second.start(5, "Call the bank")
    made.offline = false
    made.failing = [MemoryZone.Gone()]
    await second.stop(5, done: false)
    check(made.inOrder.map { $0.fields["name"] } == ["start", "stop"], "asked once more at once: \(made.inOrder.map { $0.fields["name"] ?? "" })")
    check(second.unsent == nil, "nothing to say: \(second.unsent ?? "")")
    made.failing = [MemoryZone.Gone(), MemoryZone.Gone(), MemoryZone.Gone()]
    await second.add("Milk")
    check(made.failing.count == 1 && made.commands.count == 2, "once more, never over and over")
}

await test("another Mac's plan shown with changes still waiting for the first: said (24 Dec, the audit)") {
    // a new Mac set up from the old one: what was added meanwhile went from the phone without a word
    defer { Clock.hold(nil) }
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let phone = Phone(store: zone)
    await phone.refresh()
    Clock.hold(Words.date("2026-10-19T09:02", in: ny))
    await phone.add("Milk")
    await phone.add("Bread")
    zone.macSaves(changed { $0["made"] = "2026-10-19T12:00" }, mac: "mac-2")
    await phone.refresh()
    check(phone.said?.ok == false && phone.said?.message == Phone.waitingWords(2), "said: \(String(describing: phone.said))")
    check(Phone.waitingWords(2) == "This is another Mac's plan now. Your last 2 changes wait for the Mac they were made on.", Phone.waitingWords(2))
    check(Phone.waitingWords(1) == "This is another Mac's plan now. Your last change waits for the Mac it was made on.", Phone.waitingWords(1))
    phone.dismiss(phone.said)
    await phone.refresh()
    zone.macSaves(changed { $0["made"] = "2026-10-19T12:05" }, mac: "mac-2")
    await phone.refresh()
    check(phone.said == nil, "once")
    // the new Mac, set up from the old one, makes them (Mac/Sources/PhoneLink.swift): answered first, nothing waits
    let moved = MemoryZone()
    moved.macSaves(fixture)
    let kept = Phone(store: moved)
    await kept.refresh()
    await kept.add("Milk")
    moved.macAnswers(moved.commands[0], ok: true, message: "Added Milk", id: 4)
    moved.macSaves(changed { $0["made"] = "2026-10-19T12:00" }, mac: "mac-2")
    await kept.refresh()
    check(kept.said == nil || kept.said?.ok == true, "made: no word of waiting: \(String(describing: kept.said))")
}

await test("a late answer from the Mac before offers no Undo on the one that shows (24 Dec, the audit)") {
    // command numbers are each Mac's own: the Undo went to the second Mac with the first one's
    defer { Clock.hold(nil) }
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let phone = Phone(store: zone)
    await phone.refresh()
    Clock.hold(Words.date("2026-10-19T09:02", in: ny))
    await phone.done(5)
    let sent = zone.commands[0]
    zone.macSaves(changed { $0["made"] = "2026-10-19T09:30" }, mac: "mac-2")
    await phone.refresh()
    phone.dismiss(phone.said)
    zone.macAnswers(sent, ok: true, message: "Marked done", id: 9)
    await phone.refresh()
    check(phone.said?.message == "Marked done" && phone.said?.undo == nil, "said, without Undo: \(String(describing: phone.said))")
}

await test("what the phone tells you follows what it shows: an event moved, deleted, added, skipped (24 Dec, the audit)") {
    // with the Mac asleep, an event deleted on the phone still rang, one moved rang at its old time, a new one never
    atFixture()
    defer { Clock.hold(nil) }
    let told = { (p: Phone) in (p.telling?.events ?? []).map { "\($0.title) \($0.at)" } }
    let (phone, zone) = await linked()
    zone.offline = true
    let was = ["Chem lab 2026-10-19T12:50:00-04:00", "Late show 2026-10-20T00:20:00-04:00"]
    check(told(phone) == was, "nothing changed here: as the Mac says: \(told(phone))")
    check(phone.telling == phone.shown?.notifications, "to the letter")
    let lab = phone.shown!.plan.fixed.first { $0.title == "Chem lab" }!
    let show = phone.shown!.plan.fixed.first { $0.title == "Late show" }!
    await phone.retime(lab.id, title: lab.title, to: "2026-10-19T17:00", "2026-10-19T19:00")
    check(told(phone) == ["Chem lab 2026-10-19T16:50:00-04:00", was[1]], "moved: its alert too: \(told(phone))")
    check(phone.telling?.events.first?.start == "2026-10-19T17:00", "and the time it says")
    var edited = phone.shown!.plan.fixed.first { $0.id == lab.id }!
    await phone.editEvent(edited, title: "Lab", start: "2026-10-19T17:00", end: "2026-10-19T19:00", location: "Baker 200", notes: "", alert: 30)
    let now = phone.telling?.events.first { $0.id == lab.id }
    check(now == Telling.Event(id: lab.id, title: "Lab", start: "2026-10-19T17:00", at: "2026-10-19T16:30:00-04:00", allDay: false,
                               location: "Baker 200"), "renamed, elsewhere, its alert changed: \(String(describing: now))")
    edited = phone.shown!.plan.fixed.first { $0.id == lab.id }!
    await phone.editEvent(edited, title: "Lab", start: "2026-10-19T17:00", end: "2026-10-19T19:00", location: "Baker 200", notes: "", alert: nil)
    check(told(phone) == [was[1]], "no alert: none: \(told(phone))")
    await phone.drop(show.id)
    check(told(phone) == [], "deleted: none")

    let (second, away) = await linked()
    away.offline = true
    var draft = EventDraft(start: "2026-10-19T17:00", end: "2026-10-19T18:00")
    draft.title = "Study group"
    await second.addEvent(draft)
    check(told(second).contains("Study group 2026-10-19T16:50:00-04:00"), "added: it rings: \(told(second))")
    var whole = EventDraft.on("2026-10-22", now: "2026-10-19T09:00")
    whole.title = "Remy's birthday"
    whole.setAllDay(true)
    await second.addEvent(whole)
    let birthday = second.telling?.events.first { $0.title == "Remy's birthday" }
    check(birthday?.at == "2026-10-21T09:00:00-04:00" && birthday?.allDay == true, "all day: the day before at 9am: \(String(describing: birthday))")
    draft.alert = nil
    draft.title = "Quiet"
    await second.addEvent(draft)
    check(!told(second).contains { $0.hasPrefix("Quiet") }, "added with no alert: none")
    await second.choose(second.shown!.plan.fixed.first { $0.id == lab.id }!, "skip")
    check(!told(second).contains { $0.hasPrefix("Chem lab") }, "skipped: none")
    await second.choose(second.shown!.plan.fixed.first { $0.id == lab.id }!, "going")
    check(told(second).contains(was[0]), "going after all: again")
    let alerts = second.telling!.events.compactMap(Telling.moment)
    check(alerts == alerts.sorted(), "nearest first")
    // an event whose alert has gone by isn't told again
    await second.retime(show.id, title: "Late show", to: "2026-10-19T09:05", "2026-10-19T10:00")
    check(!told(second).contains { $0.hasPrefix("Late show") }, "its alert already past: none")
}

await test("what the phone tells you leaves a calendar's alert to that calendar (24 Dec, the audit)") {
    atFixture()
    defer { Clock.hold(nil) }
    let targets: [[String: Any]] = [["id": "home", "name": "Home", "via": "mac", "account": "iCloud", "color": "violet"]]
    let event = { (id: Int, title: String, saves: Bool) -> [String: Any] in
        var e = ((fixture["plan"] as! [String: Any])["fixed"] as! [[String: Any]])[0]
        (e["id"], e["title"], e["calendar"], e["saves_to_calendar"]) = (id, title, saves ? "Home" : "Holidays", saves)
        return e
    }
    let zone = MemoryZone()
    zone.macSaves(changed { json in
        var plan = json["plan"] as! [String: Any]
        plan["fixed"] = (plan["fixed"] as! [[String: Any]]) + [event(20, "Dentist", true), event(21, "Parade", false), event(22, "Match", false)]
        json["plan"] = plan
        json["calendar_targets"] = targets
        var said = json["notifications"] as! [String: Any]  // Match: its alert set in Friday, on a calendar that never hears of it
        said["events"] = (said["events"] as! [[String: Any]]) + [["id": 22, "title": "Match", "start": "2026-10-19T13:00", "at": "2026-10-19T12:50:00-04:00", "all_day": false]]
        json["notifications"] = said
    })
    let phone = Phone(store: zone)
    await phone.refresh()
    zone.offline = true
    let at = { (title: String) in phone.telling?.events.first { $0.title == title }?.at }
    let now = { (id: Int) in phone.shown!.plan.fixed.first { $0.id == id }! }
    for id in [20, 21, 22] { await phone.retime(id, title: now(id).title, to: "2026-10-19T17:00", "2026-10-19T18:00") }
    check(at("Dentist") == nil, "saved to its calendar, which rings: not here too")
    check(at("Parade") == nil, "on a calendar whose alert it is: not here either")
    check(at("Match") == "2026-10-19T16:50:00-04:00", "one that was Friday's to ring still is, moved: \(at("Match") ?? "none")")
    let parade = now(21)
    await phone.editEvent(parade, title: parade.title, start: parade.start!, end: parade.end!, location: "", notes: "", alert: 60)
    check(at("Parade") == "2026-10-19T16:00:00-04:00", "an alert set here on it is Friday's to ring: \(at("Parade") ?? "none")")
    let lab = now(2)
    await phone.moveCalendar(lab, to: "home")
    check(at("Chem lab") == nil, "moved to a calendar: that one rings")
    await phone.moveCalendar(now(20), to: "")
    check(at("Dentist") == "2026-10-19T16:50:00-04:00", "taken off one: Friday's")
    var draft = EventDraft(start: "2026-10-19T17:00", end: "2026-10-19T18:00")
    draft.title = "Tea"
    draft.calendar = "home"
    await phone.addEvent(draft)
    check(at("Tea") == nil, "added to a calendar: that one rings")
    check(phone.shown!.plan.fixed.first { $0.title == "Tea" }?.calendar == "Home", "and says which")
}

await test("Skip it or I'm going on an optional event shows on the calendar at once (24 Dec, the audit)") {
    // it stayed dotted with "Skip?", and on in the Now bar, until the Mac's next plan
    let zone = MemoryZone()
    zone.macSaves(changed { json in
        var plan = json["plan"] as! [String: Any], fixed = plan["fixed"] as! [[String: Any]]
        (fixed[0]["optional"], fixed[0]["gives_way_to"]) = (true, "History essay")
        plan["fixed"] = fixed
        json["plan"] = plan
    })
    let phone = Phone(store: zone)
    await phone.refresh()
    zone.offline = true
    let lab = { phone.shown!.plan.fixed.first { $0.title == "Chem lab" }! }
    check(Day.held(lab()) == "proposed", "asked")
    await phone.choose(lab(), "skip")
    check(Day.held(lab()) == "off" && lab().givesWayTo == nil && lab().going == false, "skipped: crossed out")
    await phone.choose(lab(), "through")
    check(Day.held(lab()) == "open", "worked through: its time free")
    await phone.choose(lab(), "going")
    check(Day.held(lab()) == nil && lab().going == true, "going: as any event")
}

await test("the card of what you were timing says so once it's paused, and nothing once it's done (24 Dec, the audit)") {
    // it opened as the running tile and went on saying "Timing now" over Resume, its Delete hidden
    var b = Snapshot.Block(key: "R1", itemId: 1, title: "Essay", start: "2026-10-19T09:00", end: "2026-10-19T09:20", look: "running")
    check(Day.cardKind(of: b, timed: true) == "running" && Day.cardWords("running", done: false) == "Timing now", "timing")
    let paused = Day.cardKind(of: b, timed: false)
    check(paused == "paused" && Day.cardWords(paused, done: false) == "Paused", "paused: \(paused)")
    check(Day.cardWords(paused, done: true) == nil, "done: no words of its own")
    check(!Day.pinnable(paused), "no Pin or Lock: its stretch is what has happened")
    for kind in ["planned", "preferred", "locked", "tentative"] {
        check(Day.cardWords(kind, done: true) == nil && Day.cardWords(kind, done: false) != nil, "\(kind), done: how it was planned is over")
    }
    check(Day.cardWords("timed", done: true) == "Timed · when you worked on it", "a sitting of a done one: still when you worked on it")
    check(Day.cardWords("fixed", done: false) == "Fixed time", "an event's")
    b.look = nil
    check(Day.cardKind(of: b, timed: false) == "planned" && Day.cardKind(of: b, timed: true) == "planned", "a planned one: as before")
}

await test("just gone to bed, the card asks nothing, the Mac's plan new or not (24 Dec, the audit)") {
    // the button under the finger became "I'm up": a second tap had you up seconds after going to bed
    var s = snapshotOf(changed { $0["made"] = "2026-10-19T23:25"; $0["timer"] = NSNull() })
    s.sleep = Snapshot.Sleep(on: true, next: "bed", up: "2026-10-19T07:30", done: "2026-10-19T23:00")
    check(s.sleepTap(at: "2026-10-19T23:30") == "bed", "the Mac's plan, minutes old: going to bed")
    let bed = Phone.apply(.sleepMarked(kind: "bed", at: "2026-10-19T23:30"), to: s, local: -1)
    check(bed.sleepTap(at: "2026-10-19T23:30") == nil, "in bed: nothing to tap: \(bed.sleepTap(at: "2026-10-19T23:30") ?? "nil")")
    check(bed.sleepQuiet(at: "2026-10-19T23:30").hasSuffix("Friday asks in the morning."), bed.sleepQuiet(at: "2026-10-19T23:30"))
    check(bed.sleepTap(at: "2026-10-20T07:30") == "up", "in the morning: up")
}

await test("widgets are drawn again only when what they'd show changes (24 Dec, the audit)") {
    // the Mac saves an unchanged plan every ten minutes, and each push had iOS draw them again: it allows a few dozen a day
    let s = snapshotOf(changed { $0["timer"] = NSNull() })
    let feed = GlanceFeed.make(s, from: nine)
    let later = nine.addingTimeInterval(600)
    var beat = s
    beat.made = "2026-10-19T09:10"
    check(!GlanceFeed.make(beat, from: later).redraws(feed, at: later), "the same plan ten minutes on")
    let tomorrow = nine.addingTimeInterval(26 * 3600)
    check(!GlanceFeed.make(s, from: tomorrow).redraws(feed, at: tomorrow), "and a day on: the moments between have passed")
    var moved = s
    moved.plan.fixed[0].start = "2026-10-19T14:00"
    check(GlanceFeed.make(moved, from: later).redraws(feed, at: later), "an event moved")
    var dark = s
    dark.look = Snapshot.LookOut.standard
    dark.look?.theme = "Dark"
    check(GlanceFeed.make(dark, from: later).redraws(feed, at: later), "Friday's Appearance changed")
    check(feed.redraws(nil, at: nine), "none left before: drawn")
    let left = try JSONDecoder().decode(GlanceFeed.self, from: JSONEncoder().encode(feed))
    check(!GlanceFeed.make(s, from: later).redraws(left, at: later), "read back from where the widgets have it")
    let far = nine.addingTimeInterval(30 * 3600)
    var ahead = s
    ahead.plan.fixed.append(Snapshot.Event(id: 90, title: "Dinner", start: "2026-10-20T19:00", end: "2026-10-20T20:00", preset: "Event"))
    check(GlanceFeed.make(ahead, from: far).redraws(GlanceFeed.make(s, from: far), at: far), "something new today")
    let timing = GlanceFeed.make(snapshotOf(fixture), from: nine)
    check(!GlanceFeed.make(snapshotOf(fixture), from: later).redraws(timing, at: later), "a timer running on: iOS counts it by itself")
}

// MARK: - the second audit, 24 Dec: the screens

/// The fixture with a day of it on a break.
func onBreak(_ dates: [String], mode: String = "light", keepSleep: Bool = false, _ edit: @escaping (inout [String: Any]) -> Void = { _ in }) -> Snapshot {
    snapshotOf(changed { json in
        json["timer"] = NSNull()
        json["days"] = (json["days"] as! [[String: Any]]).map { given -> [String: Any] in
            var d = given
            if dates.contains(d["date"] as! String) {
                d["vacation"] = ["id": 1, "name": "Fall break", "mode": mode, "day_n": 1, "days": 3, "work_min": 120,
                                 "keep_sleep": keepSleep, "things": 2, "ticked": 0] as [String: Any]
            }
            return d
        }
        edit(&json)
    })
}

await test("what starts at your day start is said by its own day and time (24 Dec, the audit)") {
    // a flight on Wednesday at 4am was "Tue, end of day": that's how a due then is said
    let words = Words(), today = "2026-10-20"
    check(words.startWhen("2026-10-21T04:00", today: today) == "Wed 4am", words.startWhen("2026-10-21T04:00", today: today))
    check(words.startWhen("2026-10-20T04:00", today: today) == "4am", words.startWhen("2026-10-20T04:00", today: today))
    check(words.startWhen("2026-11-06T04:00", today: today) == "Fri, Nov 6, 4am", words.startWhen("2026-11-06T04:00", today: today))
    for at in ["2026-10-20T14:30", "2026-10-22T14:00", "2026-10-26T23:00", "2026-11-06T17:00", "2026-10-12T09:00", "2026-10-22"] {
        check(words.startWhen(at, today: today) == words.when(at, today: today), "the rest as `when` has it: \(words.startWhen(at, today: today))")
    }
    check(words.when("2026-10-21T04:00", today: today) == "Tue, end of day", "a due: still")
    let cost = Elsewhere.cost(.init(key: "T1", toStart: "2026-10-21T04:00", wall: nil, difference: [:], total: 90), words, today: today)
    check(cost == "Wed 4am costs 0.9 points more:", cost)
}

await test("a due said by its day alone is the day it's due (24 Dec, the audit)") {
    let words = Words(), today = "2026-10-19"
    check(words.dueBy("2026-10-20T04:00", today: today) == "Mon", "as Monday ends: \(words.dueBy("2026-10-20T04:00", today: today))")
    check(words.dueBy("2026-10-20T02:00", today: today) == "Tue", "2am is that day's")
    check(words.dueBy("2026-10-21T23:00", today: today) == "Wed", "\(words.dueBy("2026-10-21T23:00", today: today))")
    check(words.dueBy("2026-11-06T04:00", today: today) == "Thu, Nov 5", words.dueBy("2026-11-06T04:00", today: today))
    check(words.dueBy("2026-11-06", today: today) == "Fri, Nov 6", "a bare date")
}

await test("an event over days says the day it ends (24 Dec, the audit)") {
    // Friday 5pm to Sunday 2pm read "Friday, Oct 23 · 5–2pm"
    let card = { (start: String, end: String) in
        Words().cardTime(Snapshot.Block(key: "F1@\(start)", itemId: 1, title: "Retreat", start: start, end: end, fixed: true)) }
    check(card("2026-10-23T17:00", "2026-10-25T14:00") == "Friday, Oct 23 · 5pm–Sunday, Oct 25, 2pm", card("2026-10-23T17:00", "2026-10-25T14:00"))
    check(card("2026-10-23T17:00", "2026-10-24T17:00") == "Friday, Oct 23 · 5pm–Saturday, Oct 24, 5pm", "a whole day long")
    check(card("2026-10-23T23:00", "2026-10-24T01:00") == "Friday, Oct 23 · 11pm–1am", "over one midnight: as before: \(card("2026-10-23T23:00", "2026-10-24T01:00"))")
}

await test("Forgot to stop: the first such time after you started (24 Dec, the audit)") {
    // on since Monday 10am, "11am" picked on Tuesday at noon was Tuesday's: 25 hours of work never done
    let words = Words(), started = "2026-10-19T10:00", noon = "2026-10-20T12:00"
    let at = Words.stopped("2026-10-20T11:00", started: started)
    check(at == "2026-10-19T11:00", "Monday's: \(at)")
    check(words.pickedWords(at, started: started, stopping: true, now: noon) == ("Yesterday, 11am", true), "and it says so")
    check(Words.stopped("2026-10-20T09:00", started: started) == "2026-10-20T09:00", "before the start on the clock: the next day's")
    check(Words.stopped("2026-10-20T10:00", started: started) == "2026-10-20T10:00", "the start's own time: a day on")
    let late = Words.stopped("2026-10-22T11:00", started: started)
    check(late == "2026-10-19T11:00", "three days on: \(late)")
    check(words.pickedWords(late, started: started, stopping: true, now: "2026-10-22T12:00") == ("Monday, 11am", true),
          "\(words.pickedWords(late, started: started, stopping: true, now: "2026-10-22T12:00"))")
    let old = words.pickedWords(late, started: started, stopping: true, now: "2026-10-29T12:00")
    check(old == ("Monday, Oct 19, 11am", true), "ten days on, by its date: \(old)")
    // a time still to come, or before the start: said, never sent
    let said = { (picked: String, started: String, now: String) in
        words.pickedWords(Words.stopped(picked, started: started), started: started, stopping: true, now: now) }
    let ahead = said("2026-10-19T11:00", "2026-10-19T09:00", "2026-10-19T10:00")
    check(ahead == ("It's only 10am. Pick a time before that.", false), "\(ahead)")
    let before = said("2026-10-20T21:30", "2026-10-19T22:00", "2026-10-20T08:00")
    check(before == ("You started at 10pm yesterday. Pick a time after that.", false), "\(before)")
    let same = said("2026-10-19T08:30", "2026-10-19T09:00", "2026-10-19T10:00")
    check(same == ("You started at 9am. Pick a time after that.", false), "\(same)")
    check(said("2026-10-19T10:00", "2026-10-19T09:00", "2026-10-19T10:00") == (nil, true), "now is now")
    check(said("2026-10-20T23:30", "2026-10-19T22:00", "2026-10-20T08:00") == ("Yesterday, 11:30pm", true), "last night's")
}

await test("Forgot to go to bed: once it's morning, or you've said you're up, the sleep card stops asking (24 Dec, the audit)") {
    // Done with work at 11:30pm, asleep without another tap: "Heading to sleep?" went on till 7:30am, after "I'm up" too
    var s = snapshotOf(changed { $0["made"] = "2026-10-19T23:31"; $0["timer"] = NSNull() })  // up at 7:30am, by its days
    s.sleep = Snapshot.Sleep(on: true, up: "2026-10-19T07:30", ready: "2026-10-19T08:30", done: "2026-10-19T22:30")
    check(s.sleepTap(at: "2026-10-19T23:50") == "bed" && s.sleepTap(at: "2026-10-20T02:00") == "bed", "the night: still to bed")
    s.sleep?.done = "2026-10-20T00:30"
    check(s.sleepTap(at: "2026-10-20T07:20") == "bed", "before it's time to get up: as before")
    check(s.sleepTap(at: "2026-10-20T07:40") == "up", "time to get up: \(s.sleepTap(at: "2026-10-20T07:40") ?? "nil")")
    s.sleep?.up = "2026-10-20T06:45"
    check(s.sleepTap(at: "2026-10-20T06:50") == "ready", "up already: \(s.sleepTap(at: "2026-10-20T06:50") ?? "nil")")
    s.sleep?.up = "2026-10-19T07:30"
    s.sleep?.done = "2026-10-20T07:00"  // a night of work: time to get up is no morning yet
    check(s.sleepTap(at: "2026-10-20T07:40") == "bed", "worked till 7am: \(s.sleepTap(at: "2026-10-20T07:40") ?? "nil")")
    check(s.sleepTap(at: "2026-10-20T11:30") == "up", "four hours on: up")
}

await test("a break that leaves sleep out says so on the sleep card (24 Dec, the audit)") {
    // it promised "Friday asks again this evening", and never does on those days
    let on = { (keep: Bool) in
        var s = onBreak(["2026-10-19"], keepSleep: keep)
        s.sleep = Snapshot.Sleep(on: true, up: "2026-10-19T07:30", ready: "2026-10-19T08:30")
        return s
    }
    check(on(false).sleepQuiet(at: "2026-10-19T14:00") == "Sleep isn't tracked on this break.", on(false).sleepQuiet(at: "2026-10-19T14:00"))
    check(on(false).sleepQuiet(at: "2026-10-20T01:00") == "Sleep isn't tracked on this break.", "that night too")
    check(on(false).sleepQuiet(at: "2026-10-20T14:00").hasSuffix("again this evening."), "back from it: asked")
    check(on(true).sleepQuiet(at: "2026-10-19T14:00").hasSuffix("again this evening."), "a break that keeps your sleep: asked")
}

await test("Meals asks by the phone's clock once the Mac sleeps (24 Dec, the audit)") {
    // the Mac's last word at 7pm was dinner: at 8am the card still asked "Dinner?", and Skip skipped that evening's
    typealias Meals = Snapshot.Meals
    var s = snapshotOf(changed { $0["made"] = "2026-10-19T19:00"; $0["timer"] = NSNull() })
    s.meals = Meals(on: true, days: [], next: "dinner")
    let at = { (time: String) in s.mealTap(at: time) }
    check(at("2026-10-19T19:05") == "dinner", "its word, while its plan is new")
    check(at("2026-10-19T19:30") == "dinner" && at("2026-10-19T20:59") == "dinner", "dinner's time, that evening")
    check(at("2026-10-19T21:00") == nil && at("2026-10-20T03:00") == nil && at("2026-10-20T05:59") == nil, "past it: nothing")
    check(at("2026-10-20T08:00") == "breakfast", "the next morning: \(at("2026-10-20T08:00") ?? "nil")")
    check(at("2026-10-20T10:30") == nil && at("2026-10-20T11:00") == "lunch" && at("2026-10-20T14:29") == "lunch", "lunch")
    check(at("2026-10-20T14:30") == nil && at("2026-10-20T17:00") == "dinner", "between: nothing")
    s.meals?.days = [Meals.MealDay(date: "2026-10-20", meals: [.init(id: 1, kind: "breakfast", date: "2026-10-20", start: "2026-10-20T07:30", end: "2026-10-20T07:50")])]
    check(s.mealTap(at: "2026-10-20T08:00") == nil, "eaten already")
    let skipped = Phone.apply(.mealSkipped(kind: "lunch", day: "2026-10-20"), to: s, local: -1)
    check(skipped.mealTap(at: "2026-10-20T12:00") == nil && skipped.mealTap(at: "2026-10-20T18:00") == "dinner", "skipped: that one alone")
    let eating = Phone.apply(.mealStarted(kind: "lunch", at: "2026-10-20T12:00"), to: s, local: -1)
    check(eating.mealTap(at: "2026-10-20T12:20") == nil, "eating")
    s.meals?.on = false
    check(s.mealTap(at: "2026-10-20T18:00") == nil, "not tracked")
}

await test("Meals once the Mac sleeps: your own mealtimes, and a break that doesn't plan meals (24 Dec, the audit)") {
    typealias Meals = Snapshot.Meals
    let routine = { (id: Int, day: String, status: String) -> Snapshot.Todo in
        var t = Snapshot.Todo(id: id, title: "Dinner", preset: "Routine", due: "\(day)T22:00")
        (t.release, t.seriesId, t.status) = ("\(day)T19:30", 40, status)
        return t
    }
    var s = snapshotOf(changed { $0["made"] = "2026-10-19T16:00"; $0["timer"] = NSNull() })
    s.meals = Meals(on: true, days: [], next: nil, routines: ["dinner": 41])
    s.todos += [routine(41, "2026-10-19", "todo"), routine(42, "2026-10-20", "todo")]
    check(s.mealTap(at: "2026-10-19T18:00") == nil, "before your dinner's time: \(s.mealTap(at: "2026-10-19T18:00") ?? "nil")")
    check(s.mealTap(at: "2026-10-19T21:30") == "dinner", "in it, past the usual hours")
    check(s.mealTap(at: "2026-10-20T18:00") == nil && s.mealTap(at: "2026-10-20T20:00") == "dinner", "the next day's")
    let done = Phone.apply(.done(itemId: 41, at: "2026-10-19T19:40"), to: s, local: -1)
    check(done.mealTap(at: "2026-10-19T20:00") == nil, "ticked off: had")
    // on a break: only one that plans meals has them
    var away = onBreak(["2026-10-19"])
    away.meals = Meals(on: true, days: [], next: nil)
    check(away.mealTap(at: "2026-10-19T18:00") == nil && away.mealTap(at: "2026-10-20T18:00") == "dinner", "a break without meals")
    away.days = away.days?.map { d in var d = d; d.vacation?.planMeals = true; return d }
    check(away.mealTap(at: "2026-10-19T18:00") == "dinner", "one that plans them")
}

await test("Hide overdue leaves a repeat's coming time (24 Dec, the audit)") {
    // last week's problem set still open hid this week's with it: only one time of a repeat is listed, the overdue one
    let hw = { (id: Int, due: String) -> [String: Any] in
        ["id": id, "title": "Problem set", "preset": "Assignment", "due": due, "firmness": "hard", "series_id": 7] }
    let s = snapshotOf(changed { json in
        json["todos"] = [hw(11, "2026-10-16T17:00"), hw(12, "2026-10-23T17:00")]
        json["next"] = [String: Any]()
    })
    let now = "2026-10-19T09:00", today = "2026-10-19"
    for group in ["When", "Tag", "Kind", "Due"] {
        var view = ListView(group: group)
        let rows = { (view: ListView) in s.todoGroups(view, today: today, now: now).flatMap(\.todos).map(\.id) }
        check(rows(view) == (group == "Due" ? [11, 12] : [11]), "\(group), all: \(rows(view))")
        view.hideOverdue = true
        check(rows(view) == [12], "\(group), overdue hidden: this week's: \(rows(view))")
    }
}

await test("Due lists every deadline of the week, a long-term one's too (24 Dec, the audit)") {
    // due tomorrow on the Long term list: under Tomorrow on the Mac, nowhere on the phone
    let one = { (id: Int, due: String?) -> [String: Any] in
        ["id": id, "title": "Thesis \(id)", "preset": "Assignment", "due": due.map { $0 as Any } ?? NSNull(), "firmness": "hard", "long_term": true] }
    let list = { (todos: [[String: Any]]) in snapshotOf(changed { $0["todos"] = todos; $0["next"] = [String: Any]() }) }
    let now = "2026-10-19T09:00", today = "2026-10-19", due = ListView(group: "Due")
    let groups = list([one(1, "2026-10-20T17:00"), one(2, "2026-10-18T17:00")]).todoGroups(due, today: today, now: now)
    check(groups.map(\.name) == ["Overdue", "Tomorrow"], "\(groups.map(\.name))")
    check(list([one(1, "2026-10-20T17:00")]).todoGroups(ListView(), today: today, now: now).isEmpty, "by when: the Short term list, as before")
    let far = list([one(3, "2027-05-01T17:00")]).todoEmpty(due, today: today, now: now)
    check(far.title == "Nothing due in the next week, and nothing overdue that still matters.", "only a far one: \(far)")
    check(list([]).todoEmpty(due, today: today, now: now).title == "Nothing to do", "none at all")
}

await test("a finished to-do's row isn't overdue, and has nothing left (24 Dec, the audit)") {
    let late = Snapshot.Todo(id: 1, title: "Essay", preset: "Assignment", due: "2026-10-19T14:00", status: "done", remainingMin: 120)
    let done = Lists.row(late, done: true, now: "2026-10-19T15:00"), open = Lists.row(late, done: false, now: "2026-10-19T15:00")
    check(done.overdue == false && done.left == nil, "done: \(done)")
    check(open.overdue && open.left == 120, "open: \(open)")
}

await test("a break day never says nothing's planned: its list does (24 Dec, the audit)") {
    // over a band saying "2 things to do"
    let s = onBreak(["2026-10-21"])
    let words = { (days: [String]) in s.nothingOn(days, showing: Showing(), now: "2026-10-19T09:00") }
    check(words(["2026-10-21"]) == nil && words(["2026-10-21", "2026-10-22"]) == nil, "\(words(["2026-10-21"]) ?? "-")")
    check(words(["2026-10-22"]) == "Nothing planned.", "an ordinary one: \(words(["2026-10-22"]) ?? "nil")")
}

await test("work on a break day is on its list, with no time (24 Dec, the audit)") {
    let s = onBreak(["2026-10-19", "2026-10-22", "2026-11-06"])
    let words = { (at: String) in s.listWords(on: at, today: "2026-10-19") }
    check(words("2026-10-19T14:00") == "today's list", words("2026-10-19T14:00") ?? "nil")
    check(words("2026-10-22T14:00") == "Thu's list", words("2026-10-22T14:00") ?? "nil")
    check(words("2026-11-06T14:00") == "Fri, Nov 6's list", words("2026-11-06T14:00") ?? "nil")
    check(words("2026-10-20T14:00") == nil, "an ordinary day: its time")
}

await test("a day chosen ahead is let go once it's today, or gone by (24 Dec, the audit)") {
    // tomorrow, looked at in the evening: two days later the calendar opened on yesterday
    let still = { (day: String?, chosen: String, today: String) in Day.still(day, chosenOn: chosen, today: today) }
    check(still("2026-10-20", "2026-10-19", "2026-10-19") == "2026-10-20", "that evening: as chosen")
    check(still("2026-10-20", "2026-10-19", "2026-10-20") == nil, "the day itself: today")
    check(still("2026-10-20", "2026-10-19", "2026-10-21") == nil, "passed meanwhile: today")
    check(still("2026-10-16", "2026-10-19", "2026-10-20") == "2026-10-16", "a past day looked up: stays")
    check(still("2026-10-30", "2026-10-19", "2026-10-21") == "2026-10-30", "one further on: stays")
    check(still(nil, "2026-10-19", "2026-10-21") == nil, "today, all along")
}

await test("a new event after 11pm starts at midnight, not in the past (24 Dec, the audit)") {
    let draft = EventDraft.on("2026-10-31", now: "2026-10-31T23:40")
    check(draft.start == "2026-11-01T00:00" && draft.end == "2026-11-01T01:00", "\(draft.start) to \(draft.end)")
    check(EventDraft.on("2026-10-31", now: "2026-10-31T22:59").start == "2026-10-31T23:00", "at 10:59pm: 11pm")
    check(EventDraft.on("2026-11-01", now: "2026-10-31T23:40").start == "2026-11-01T09:00", "another day: 9am")
}

await test("All-day on and off again puts an event's times back, and on covers its days (24 Dec, the audit)") {
    // a look at it made a 2pm event one at 9am, and a weekend away only its Friday
    var draft = EventDraft(title: "Lab", start: "2026-10-19T14:00", end: "2026-10-19T15:30")
    draft.setAllDay(true)
    check(draft.start == "2026-10-19T00:00" && draft.end == "2026-10-20T00:00", "all day")
    draft.setAllDay(false)
    check(draft.start == "2026-10-19T14:00" && draft.end == "2026-10-19T15:30", "back: \(draft.start) to \(draft.end)")
    draft.setAllDay(true)
    draft.move(to: "2026-10-21T00:00")
    draft.setAllDay(false)
    check(draft.start == "2026-10-21T14:00" && draft.end == "2026-10-21T15:30", "on the day it's on now: \(draft.start) to \(draft.end)")
    var away = EventDraft(title: "Retreat", start: "2026-10-23T17:00", end: "2026-10-25T14:00")
    away.setAllDay(true)
    check(away.start == "2026-10-23T00:00" && away.end == "2026-10-26T00:00", "Friday to Sunday: \(away.start) to \(away.end)")
    away.setAllDay(false)
    check(away.start == "2026-10-23T17:00" && away.end == "2026-10-25T14:00", "and back: \(away.start) to \(away.end)")
    for end in ["2026-10-24T00:00", "2026-10-24T01:30"] {
        var night = EventDraft(title: "Show", start: "2026-10-23T21:00", end: end)
        night.setAllDay(true)
        check(night.end == "2026-10-24T00:00", "an evening's, that day alone: \(night.end)")
    }
    var birthday = EventDraft(title: "Birthday", allDay: true, start: "2026-10-23T00:00", end: "2026-10-24T00:00")
    birthday.setAllDay(false)
    check(birthday.start == "2026-10-23T09:00" && birthday.end == "2026-10-23T10:00", "never had a time: 9 to 10")
    var trip = EventDraft(title: "Trip", allDay: true, start: "2026-10-23T00:00", end: "2026-10-26T00:00")
    trip.setAllDay(false)
    check(trip.start == "2026-10-23T09:00" && trip.end == "2026-10-25T10:00", "its days kept: \(trip.start) to \(trip.end)")
    trip.setAllDay(true)
    check(trip.end == "2026-10-26T00:00", "all three, on again: \(trip.end)")
}

await test("an event that ends before it starts says why it can't be saved (24 Dec, the audit)") {
    let wrong = { (start: String, end: String) in EventDraft(title: "Lab", start: start, end: end).wrongTimes }
    check(wrong("2026-10-19T14:00", "2026-10-19T13:00") == "It ends before it starts.", wrong("2026-10-19T14:00", "2026-10-19T13:00") ?? "nil")
    check(wrong("2026-10-19T14:00", "2026-10-19T14:00") == "It ends as it starts.", wrong("2026-10-19T14:00", "2026-10-19T14:00") ?? "nil")
    check(wrong("2026-10-19T14:00", "2026-10-19T15:00") == nil, "right: nothing")
    var whole = EventDraft(title: "Trip", allDay: true, start: "2026-10-19T00:00", end: "2026-10-19T00:00")
    check(whole.wrongTimes == "It ends before it starts.", "all day, Ends set to the day before: \(whole.wrongTimes ?? "nil")")
    whole.end = "2026-10-20T00:00"
    check(whole.wrongTimes == nil, "one day: right")
}

await test("a day's all-day events fold past three (24 Dec, the audit)") {
    // a dozen of them left the hours no room
    check(Day.allDayRow(3, open: false) == (3, 0) && Day.allDayRow(1, open: false) == (1, 0), "up to three: all")
    check(Day.allDayRow(4, open: false) == (3, 1) && Day.allDayRow(12, open: false) == (3, 9), "\(Day.allDayRow(12, open: false))")
    check(Day.allDayRow(12, open: true) == (12, 0), "opened: all")
}

await test("an all-day event asks nothing of its time unless it keeps it (24 Dec, the audit)") {
    // a birthday's card said "Work keeps off its time"; skipped then gone to, it took the whole day
    var birthday = Snapshot.Event(id: 70, title: "Birthday", start: "2026-10-21T00:00", end: "2026-10-22T00:00")
    birthday.blocksTime = false
    check(!Day.choosable(birthday), "it holds no time: nothing to ask")
    birthday.leftOut = "free"
    check(!Day.choosable(birthday), "marked free in its calendar: the same")
    birthday.leftOut = nil
    birthday.blocksTime = nil
    check(!Day.choosable(birthday), "an older Friday doesn't say: not asked")
    var away = birthday
    away.blocksTime = true
    check(Day.choosable(away), "a whole day that's busy: asked")
    let lab = snapshotOf(fixture).plan.fixed.first { $0.title == "Chem lab" }!
    check(Day.choosable(lab), "at a time: as before")
    var s = snapshotOf(fixture)
    s.plan.fixed.append(away)
    let through = Phone.apply(.chose(eventId: 70, choice: "through"), to: s, local: -1).plan.fixed.last!
    check(through.blocksTime == false && through.leftOut == nil && !Day.choosable(through), "worked through: \(through)")
}

await test("a whole-day event you skip has the way back on its card, as the Mac's has (24 Dec, the user's answer)") {
    var away = Snapshot.Event(id: 70, title: "Fall break", start: "2026-10-21T00:00", end: "2026-10-23T00:00")
    away.blocksTime = true
    var s = snapshotOf(fixture)
    s.plan.fixed.append(away)
    check(Day.asksOnlyGoing(away), "going or not, and nothing of working through a day")
    s = Phone.apply(.chose(eventId: 70, choice: "skip"), to: s, local: -1)
    let skipped = s.plan.fixed.last!
    check(skipped.blocksTime == false && skipped.leftOut == "skipped" && Day.held(skipped) == "off", "crossed out: \(skipped)")
    check(Day.choosable(skipped) && Day.asksOnlyGoing(skipped), "its card still asks")
    let back = Phone.apply(.chose(eventId: 70, choice: "going"), to: s, local: -1).plan.fixed.last!
    check(back.blocksTime == true && back.leftOut == nil && Day.choosable(back), "going again, it keeps its day again: \(back)")
    var gym = away
    gym.optional = true
    check(!Day.asksOnlyGoing(gym), "an optional one keeps its three")
    let once = Phone.apply(.chose(eventId: 70, choice: "skip"), to: s, local: -1).plan.fixed.last!
    check(once == skipped, "said twice: the same")
    let lab = snapshotOf(fixture).plan.fixed.first { $0.title == "Chem lab" }!
    check(!Day.asksOnlyGoing(lab), "nor one at a time")
}

await test("work under way is said from when it began, not the last quarter hour (24 Dec, the audit)") {
    // the Mac's plan cuts a block at now, for its calendar: the Now sheet said "Now 9:45–11am, 5m gone"
    let s = snapshotOf(changed { json in
        json["timer"] = NSNull()
        var plan = json["plan"] as! [String: Any]
        let essay = (plan["blocks"] as! [[String: Any]]).first { $0["item_id"] as? Int == 1 }!
        let piece = { (from: String, to: String, state: Any) in
            essay.merging(["key": "T1@2026-10-19T\(from)", "start": "2026-10-19T\(from)", "end": "2026-10-19T\(to)", "state": state]) { $1 } }
        plan["blocks"] = [piece("08:00", "08:30", "missed"), piece("09:00", "09:30", "missed"), piece("09:30", "09:45", "done"), piece("09:45", "11:00", NSNull())]
        json["plan"] = plan
    })
    guard case .on(let block) = Day.now(s, at: "2026-10-19T09:50") else { return check(false, "\(Day.now(s, at: "2026-10-19T09:50"))") }
    check(block.start == "2026-10-19T09:00" && block.end == "2026-10-19T11:00", "from 9: \(block.start)")
    check(s.day("2026-10-19").map(\.start).contains("2026-10-19T09:45"), "the calendar's own: still in pieces")
    check(Glance.of(s, at: Words.date("2026-10-19T09:50", in: ny)!).at == "2026-10-19T11:00", "until 11, as before")
}

await test("not timing: what's next is the next block, the same task's too (24 Dec, the audit)") {
    // essay 9–11 and again 3:30: the Mac says "then Essay 3:30pm", the phone and its widgets skipped it
    let s = snapshotOf(changed { json in
        json["timer"] = NSNull()
        var plan = json["plan"] as! [String: Any]
        let essay = (plan["blocks"] as! [[String: Any]]).first { $0["item_id"] as? Int == 1 }!
        plan["blocks"] = [essay, essay.merging(["key": "T1@2026-10-19T11:30", "start": "2026-10-19T11:30", "end": "2026-10-19T12:30"]) { $1 }]
        json["plan"] = plan
    })
    let g = Glance.of(s, at: Words.date("2026-10-19T09:30", in: ny)!)
    check(g.kind == .on && g.then.first?.title == "History essay" && g.then.first?.at == "2026-10-19T11:30", "\(g.then)")
    var timing = s
    timing.timer = snapshotOf(fixture).timer
    check(Glance.of(timing, at: at93947).then.first?.title == "Chem lab", "timing it: the next other thing, as before")
}

await test("busy time on a calendar you hid ends your free time, unnamed (24 Dec, the audit)") {
    // the Mac: "Free until 2pm, then busy"; the phone said free straight through it
    let hidden = { (left: Any) in withLab { $0["calendar"] = "Clubs"; $0["hidden_calendar"] = "Clubs"; $0["left_out"] = left } }
    let busy = hidden(NSNull()), noon = Words.date("2026-10-19T12:00", in: ny)!
    guard case .free(let next) = Day.now(busy, at: "2026-10-19T12:00") else { return check(false, "free till it") }
    check(next?.title == "Busy" && next?.start == "2026-10-19T13:00" && next?.end == "2026-10-19T15:00", "\(String(describing: next))")
    let g = Glance.of(busy, at: noon)
    check(g.kind == .next && g.title == "Busy" && g.at == "2026-10-19T13:00" && g.isEvent && g.itemId == nil, "the widget: \(g)")
    check(g.then.first?.title == "Late show" && !"\(g)".contains("Chem lab") && !"\(g)".contains("Clubs"), "never named: \(g)")
    let feed = GlanceFeed.make(busy, from: noon)
    check(feed.entries.contains { $0.date == Words.date("2026-10-19T13:00", in: ny) && $0.glance.title == "Late show" }, "begun: what's next after it")
    if case .free(let after) = Day.now(busy, at: "2026-10-19T13:30") { check(after?.title != "Busy", "in it, or past it: as before") }
    for left in ["calendar", "skipped", "free"] {
        if case .free(let next) = Day.now(hidden(left), at: "2026-10-19T12:00") { check(next == nil, "\(left): takes none of your time: \(String(describing: next))") }
        check(Glance.of(hidden(left), at: noon).title == "Late show", "\(left): not on the widget")
    }
    let sooner = withLab({ $0["calendar"] = "Clubs"; $0["hidden_calendar"] = "Clubs" },
                         also: [["id": 90, "title": "Lunch", "when": "fixed", "start": "2026-10-19T12:30", "end": "2026-10-19T12:45", "preset": "Event"]])
    if case .free(let next) = Day.now(sooner, at: "2026-10-19T12:00") { check(next?.title == "Lunch", "something of yours before it: that") }
}

await test("the Now bar counts a timer from its second, as its sheet does (24 Dec, the audit)") {
    let s = snapshotOf(changed { json in
        var timer = json["timer"] as! [String: Any]
        timer["began"] = "2026-10-19T13:39:40Z"; timer["started"] = "2026-10-19T09:39"
        json["timer"] = timer
    })
    let moment = Words.date("2026-10-19T09:40", in: ny)!.addingTimeInterval(5), now = "2026-10-19T09:40"
    let ran = s.timed(at: moment).first!.ranMin
    check(ran == 0, "25 seconds in")
    let line = Day.line(s, Day.now(s, at: now), at: now, ran: ran)
    check(line.words == "0m of 2h done", line.words)
    check(Day.line(s, Day.now(s, at: now), at: now).words == "1m of 2h done", "with nothing to count by, the minute")
}

await test("Other ways' little week starts at the earliest work (24 Dec, the audit)") {
    // work at 6am was drawn at 8, over what was there; the Mac's was put right on 23 Dec
    let way = { (starts: [String]) in
        OtherWays.Way(weights: [:], seed: 1, summary: "", blocks: starts.map {
            Snapshot.Block(key: "T1@\($0)", itemId: 1, title: "Essay", start: $0, end: Words.shifted($0, by: 60)) },
            hours: 1, sessions: 1, late: [:], ruleTotals: [:])
    }
    let from = { (ways: [[String]]) in OtherWays.stripFrom(ways.map(way), today: "2026-10-19") }
    check(from([["2026-10-20T09:00"]]) == 480 && from([]) == 480, "8am")
    check(from([["2026-10-20T09:00"], ["2026-10-22T06:45"]]) == 360, "the earliest of any way, its hour: \(from([["2026-10-20T09:00"], ["2026-10-22T06:45"]]))")
    check(from([["2026-10-27T06:00"], ["2026-10-18T05:00"]]) == 480, "past the seven days, or before them: not drawn")
}

await test("Done's green is deep enough for its white word (24 Dec, the audit)") {
    for (name, paint) in Ink.pigments {
        for one in [paint.light, paint.dark] { check(Ink.contrast(0xffffff, Ink.deep(one)) >= 4.5, "\(name): \(Ink.contrast(0xffffff, Ink.deep(one)))") }
    }
    let green = Ink.deep(Ink.pigments["green"]!.light)
    check((green >> 8 & 0xff) > (green >> 16 & 0xff) + 40, "still green")
    check(Ink.deep(0x2a6c9c) == 0x2a6c9c, "one that's deep enough: as it is")
}

await test("another iCloud account starts afresh (24 Dec, the audit)") {
    // the last account's calendar stayed, and what was changed went to its Mac, which never reads the new one's iCloud
    atFixture()
    let zone = MemoryZone(), keep = MemoryKeep()
    zone.macSaves(fixture)
    let phone = Phone(store: zone, keep: keep)
    await phone.refresh()
    zone.offline = true
    await phone.add("Buy milk")
    check(phone.shown != nil && phone.sent.count == 1, "a plan, and a change waiting")
    phone.signedIn(as: nil)
    check(phone.shown != nil && phone.sent.count == 1, "offline or signed out: nothing goes")
    phone.signedIn(as: "_ada")
    check(phone.shown != nil && phone.sent.count == 1, "kept before accounts were: this one's")
    phone.signedIn(as: "_ada")
    check(phone.shown != nil && phone.sent.count == 1, "the same")
    check(keep.kept?.account == "_ada", "kept with it")
    let again = Phone(store: zone, keep: keep)
    again.signedIn(as: nil)
    check(again.shown != nil, "opened again offline")
    again.signedIn(as: "_bob")
    check(again.shown == nil && again.sent.isEmpty && again.said == nil && !again.looked, "another's: from the start")
    check(keep.kept?.snapshot == nil && keep.kept?.token == nil && keep.kept?.sent.isEmpty == true && keep.kept?.account == "_bob",
          "and so on the next launch")
    let other = MemoryZone()
    other.macSaves(fixture, mac: "mac-bob")
    let bobs = Phone(store: other, keep: keep)
    await bobs.refresh()
    check(other.asked == [nil] && bobs.shown != nil, "the new account's zone read whole")
}

await test("what's read of the last account as it changes is let go (24 Dec, the audit)") {
    atFixture()
    let slow = SlowZone(MemoryZone())
    slow.zone.macSaves(fixture)
    let phone = Phone(store: slow, keep: MemoryKeep())
    phone.signedIn(as: "_ada")
    let round = Task { await phone.refresh() }
    try await Task.sleep(nanoseconds: 10_000_000)
    phone.signedIn(as: "_bob")
    await round.value
    check(phone.shown == nil, "read as the account changed: not the new one's")
    await phone.refresh()
    check(phone.shown != nil, "read again, from the start")
}

/// Whether iCloud will wake the phone, each time it's asked.
@MainActor final class Waking {
    var times = 0
    let answers: [Bool]
    init(_ answers: [Bool]) { self.answers = answers }
    func asked() -> Bool { times += 1; return answers[min(times, answers.count) - 1] }
}

await test("the phone goes on asking iCloud to wake it until it will (24 Dec, the audit)") {
    // asked once as Friday opened, on a poor connection: the Mac's changes never woke it
    atFixture()
    let zone = MemoryZone()
    zone.macSaves(fixture)
    let phone = Phone(store: zone)
    let cloud = Waking([false, false, true])
    phone.linkUp = { cloud.asked() }
    zone.offline = true
    await phone.link()
    check(cloud.times == 1, "as Friday opens")
    await phone.refresh()
    check(cloud.times == 1, "the zone can't be read: not yet")
    zone.offline = false
    await phone.refresh()
    check(cloud.times == 2, "it answers: asked again")
    await phone.refresh()
    await phone.refresh()
    check(cloud.times == 3, "and no more once it's agreed: \(cloud.times)")
}

await test("a glance tapped leaves an event being edited open, and closes the rest (24 Dec, the audit)") {
    // the event's card closed under its Edit, and took what was typed with it
    let today = "2026-10-19", lab = snapshotOf(fixture).day("2026-10-19").first { $0.isFixed }!
    for link in [GlanceLink.now, .day("2026-10-22"), .today] {
        let place = Place()
        (place.block, place.writing) = (lab, true)
        place.follow(link, today: today)
        try await Task.sleep(nanoseconds: 700_000_000)
        check(place.block?.id == lab.id, "\(link): still being edited")
        check(!place.nowOpen, "\(link): the Now sheet doesn't come up behind it")
        check(place.day == (link == .day("2026-10-22") ? "2026-10-22" : nil), "\(link): the day behind it: \(place.day ?? "today")")
        place.writing = false  // saved, or let go: a glance closes the card again
        place.follow(.today, today: today)
        check(place.block == nil, "\(link): done with")
    }
    let adding = Place()
    adding.adding = .todo
    adding.follow(.now, today: today)
    try await Task.sleep(nanoseconds: 50_000_000)
    check(adding.adding != nil && !adding.nowOpen, "a to-do being written: the same")
    // Show, opened from the calendar, stayed over the day asked for, and kept the Now sheet from coming
    let show = Place()
    show.choosing = true
    show.follow(.now, today: today)
    check(!show.choosing && !show.nowOpen, "Show closes first")
    try await Task.sleep(nanoseconds: 700_000_000)
    check(show.nowOpen, "then the Now sheet")
    show.nowOpen = false
    show.choosing = true
    show.follow(.day("2026-10-22"), today: today)
    check(!show.choosing && show.day == "2026-10-22", "a day: over nothing")
    let plain = Place()
    plain.follow(.now, today: today)
    try await Task.sleep(nanoseconds: 50_000_000)
    check(plain.nowOpen, "nothing open: at once")
}

await test("the calendar's day follows the clock (24 Dec, the audit)") {
    // left on tomorrow in the evening, two days later it opened on yesterday
    let place = Place()
    place.show("2026-10-20", today: "2026-10-19")
    place.turned(to: "2026-10-19")
    check(place.day == "2026-10-20", "that evening: as chosen")
    place.turned(to: "2026-10-21")
    check(place.day == nil, "gone by meanwhile: \(place.day ?? "today")")
    place.show("2026-10-22", today: "2026-10-21")
    place.turned(to: "2026-10-22")
    check(place.day == nil, "come: \(place.day ?? "today")")
    place.show("2026-10-16", today: "2026-10-22")
    place.turned(to: "2026-10-23")
    check(place.day == "2026-10-16", "a day gone by, looked up: stays")
}

print(failures == 0 ? "All passed" : "\(failures) failed")
exit(failures == 0 ? 0 : 1)
