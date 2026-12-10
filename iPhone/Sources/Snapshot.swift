import Foundation

/// What Friday on your Mac says, as the phone shows it: the server's `phone_snapshot` (src/friday/commands/phone_link.py),
/// saved by the Mac app as the record snapshot/<mac> (LinkZone.swift). Only what the phone shows is read: the Mac may
/// add to it without the phone breaking. Times are local to the Mac's zone ("2026-10-19T14:30").
struct Snapshot: Decodable, Equatable {
    static let version = 1  // the shape this phone reads; a newer Mac's says so (`version`)

    var version: Int
    var made: String
    var generation: Int
    var timezone: String
    var dayStart: String
    var clock: String
    var today: String
    var now: Now
    var plan: Plan
    var todos: [Todo]
    var decisions: [Decision]
    var badge: Int
    var timer: Timer?
    var calendars: [Calendar]? = nil  // what the calendar draws (the Plan page's Show)
    var showPastPlan: Bool? = nil
    var filter: String? = nil  // what the categories' filter hides, by its label

    struct Calendar: Decodable, Equatable, Identifiable {
        var name: String
        var color: String?
        var hidden: Bool?  // hidden on the Mac
        var id: String { name }
    }

    struct Block: Decodable, Equatable, Identifiable {
        var key: String  // "T42@2026-10-20T14:00"
        var itemId: Int
        var title: String
        var preset: String?
        var start: String
        var end: String
        var fixed: Bool? = nil  // a class or event at its time, not planned work
        var paint: String? = nil  // an event's own paint (`Snapshot.day` sets it): the pigment's id
        var state: String? = nil  // a past block: done, timed, missed or gone (Friday's past plan)
        var id: String { key }
        var isFixed: Bool { fixed ?? false }
        /// Work you time and tick done here: not an event, and not a meal (eaten on the Mac's Now bar).
        var isWork: Bool { !isFixed && preset != "Routine" }
    }

    struct Now: Decodable, Equatable {
        var current: Block?
        var next: Block?
    }

    struct Event: Decodable, Equatable, Identifiable {  // a class or event at its time (the plan's `fixed`)
        var id: Int
        var title: String
        var start: String?
        var end: String?
        var preset: String?
        var color: String?  // its own paint, else Chroma's, else its category's, else its calendar's (as the web)
        var chromaColor: String?
        var categoryColor: String?
        var calendarColor: String?
        var calendar: String? = nil  // the calendar it came from; none: only Friday
        var hiddenCalendar: String? = nil  // on a calendar you hid on the Mac
        var filtered: Bool? = nil  // what the categories' filter hides
        var paint: String? { color ?? chromaColor ?? categoryColor ?? calendarColor }
        /// All day, as the Mac's pages tell it: from one midnight to a later one (web/src/shell/EventPane.tsx).
        var isAllDay: Bool {
            guard let start, let end else { return false }
            return start.hasSuffix("T00:00") && end.hasSuffix("T00:00") && end > start
        }
    }

    struct Plan: Decodable, Equatable {
        var blocks: [Block]
        var fixed: [Event]
    }

    struct Todo: Decodable, Equatable, Identifiable {
        var id: Int
        var title: String
        var preset: String?
        var when: String?  // "fixed" for an event
        var due: String?
        var release: String? = nil
        var seriesId: Int? = nil
        var longTerm: Bool? = nil
        var amount: String? = nil  // "open": ongoing, no end
        var waitingOn: [Int]? = nil  // unfinished items it waits on
        var status: String? = nil
        var remainingMin: Int? = nil
        var durationMin: Int? = nil
        var isOpen: Bool { (status ?? "todo") == "todo" && when != "fixed" }
    }

    struct LateItem: Decodable, Equatable {
        var itemId: Int
        var title: String
        var due: String?
        var hours: Double?
        var planned: Bool?
    }

    struct Decision: Decodable, Equatable, Identifiable {
        var key: String
        var kind: String  // "late", "lock", "learned", "break"
        var title: String
        var detail: String?
        var pinId: Int?
        var items: [LateItem]?
        var id: String { key }
        var late: [LateItem] { items ?? [] }
    }

    struct Timer: Decodable, Equatable {
        var itemId: Int?
        var title: String?
        var started: String?
        var minutes: Int?
    }

    /// A snapshot record's body: deflated JSON, base64 (LinkZone.packed); nil when it isn't one this phone reads.
    static func read(_ body: String) -> Snapshot? {
        guard let data = LinkZone.unpacked(body) else { return nil }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try? decoder.decode(Snapshot.self, from: data)
    }

    var words: Words { Words(clock: clock, dayStart: dayStart) }

    /// Open to-dos: what To-do lists, events aside.
    var openTodos: [Todo] { todos.filter(\.isOpen) }

    /// To-do as the Mac's To-do page lists it (web/src/lib/todo.ts), its Short term list: a repeat once, its next time,
    /// in the order work happens, by next block, then due; what you just added here, still on its way to the Mac,
    /// first. Meals and habits are left to Today and the week, where they happen (as the Mac's Due list leaves them).
    var todoList: [Todo] {
        var next: [Int: String] = [:]
        for block in plan.blocks where next[block.itemId].map({ block.start < $0 }) ?? true { next[block.itemId] = block.start }
        let key = { (t: Todo) in next[t.id] ?? t.release ?? t.due ?? "" }
        var rows: [Todo] = []
        var bySeries: [Int: Todo] = [:]
        for todo in openTodos where todo.longTerm != true && todo.preset != "Routine" && todo.preset != "Habit" {
            guard let series = todo.seriesId else { rows.append(todo); continue }
            if let kept = bySeries[series], key(kept) <= key(todo) { continue }
            bySeries[series] = todo
        }
        rows += bySeries.values
        let at = { (t: Todo) in next[t.id] ?? t.due ?? "~" }  // "~" after every date: none last
        return rows.sorted { a, b in
            if (a.id < 0) != (b.id < 0) { return a.id < 0 }
            return (at(a), a.id) < (at(b), b.id)
        }
    }

    /// Everything at a time on one planning day, in order, as anything but the calendar reads it (what's on now, the
    /// week's list's count): planned work and the events of calendars you show on the Mac.
    func day(_ date: String) -> [Block] { day(date, showing: Showing()) }

    /// A day as the calendar draws it, with your switches (the Mac's Show): Friday's plan and its past, each calendar,
    /// what the filter hides. An event on two calendars is drawn once.
    func day(_ date: String, showing: Showing) -> [Block] {
        let w = words
        let pastPlan = showing.pastPlan ?? showPastPlan ?? true
        let work = showing.plan
            ? plan.blocks.filter { w.planningDay($0.start) == date && (pastPlan || $0.state == nil) } : []
        var seen = Set<String>()
        let events = plan.fixed.compactMap { e -> Block? in
            guard let start = e.start, let end = e.end, w.planningDay(start) == date, !e.isAllDay,
                  showing.shows(e), seen.insert("\(e.title)\u{0}\(start)\u{0}\(end)").inserted else { return nil }
            return Block(key: "F\(e.id)@\(start)", itemId: e.id, title: e.title, preset: e.preset, start: start, end: end,
                         fixed: true, paint: e.paint)
        }
        return (work + events).sorted { ($0.start, $0.end, $0.title) < ($1.start, $1.end, $1.title) }
    }

    /// A day's all-day events, as Calendar's all-day row has them: each day from its first to the one before its end.
    func allDay(_ date: String, showing: Showing = Showing()) -> [Event] {
        var seen = Set<String>()
        return plan.fixed.filter { e in
            guard e.isAllDay, let start = e.start, let end = e.end, showing.shows(e) else { return false }
            return String(start.prefix(10)) <= date && date < String(end.prefix(10))
                && seen.insert("\(e.title)\u{0}\(start)").inserted
        }
    }

    /// The paint a block wears, as the Mac's pages paint it (web/src/theme/LookProvider.tsx KIND_PAINT): an event its
    /// own; work its kind's, everything towards finishing schoolwork one green, meals yellow, errands and personal
    /// to-dos Manganese Blue; anything else Payne's Gray.
    static func paint(of block: Block) -> String {
        if block.isFixed { return block.paint ?? "graphite" }
        return kindPaints[block.preset ?? ""] ?? "graphite"
    }

    static let kindPaints: [String: String] = [
        "Assignment": "green", "Reading": "green", "Exam prep": "green", "Project": "green", "Routine": "yellow",
        "Errand": "manganese", "Task": "manganese", "Work task": "blue", "Side project": "violet", "Habit": "purple",
        "Maybe": "graphite",
    ]

    /// The planning days the phone shows: today and the six after it.
    var week: [String] { (0..<7).compactMap { Words.adding($0, to: today) } }
}

/// What the calendar draws: the phone's own switches, as the Mac's Plan page has its Show (web/src/plan/shown.ts). Each
/// calendar is as the Mac shows it until you switch it here; only this iPhone's calendar changes, never the plan.
struct Showing: Codable, Equatable {
    var plan = true  // the time Friday gave your to-dos
    var pastPlan: Bool? = nil  // nil: as the Mac shows it
    var filtered = false  // what the categories' filter hides
    var calendars: [String: Bool] = [:]  // by name; "" is Only Friday (events not saved to a calendar)

    /// Whether an event is drawn: off while the filter hides it, else as its calendar is switched (a calendar you hid
    /// on the Mac starts off, every other on).
    func shows(_ event: Snapshot.Event) -> Bool {
        if event.filtered == true && !filtered { return false }
        let name = event.hiddenCalendar ?? event.calendar ?? ""
        return calendars[name] ?? (event.hiddenCalendar == nil)
    }

    func isOn(_ calendar: Snapshot.Calendar) -> Bool { calendars[calendar.name] ?? !(calendar.hidden ?? false) }
    var onlyFriday: Bool { calendars[""] ?? true }
}
