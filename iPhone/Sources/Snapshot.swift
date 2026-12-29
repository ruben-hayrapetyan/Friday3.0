import Foundation

/// What Friday on your Mac says, as the phone shows it: the server's `phone_snapshot` (src/friday/commands/phone_link.py),
/// saved by the Mac app as the record snapshot/<mac> (LinkZone.swift). Only what the phone shows is read: the Mac may
/// add to it without the phone breaking. Times are local to the Mac's zone ("2026-10-19T14:30").
struct Snapshot: Decodable, Equatable {
    static let version = 1  // the shape this phone reads; a newer Mac's says so (`version`)

    var version: Int
    var made: String
    var madeUtc: String? = nil  // the same moment in UTC, "2026-11-01T06:05Z" (23 Dec); none from an older Mac
    var taps: Bool? = nil  // the Mac takes when Add and Done were tapped, and a change's time zone (23 Dec)
    var alerts: Bool? = nil  // the Mac keeps events' alerts (21 Dec): an event's Alert row shows only then
    var notifications: Telling.Said? = nil  // what the phone tells you, as the Mac does (21 Dec)
    var generation: Int
    var provisional: Bool? = nil  // the Mac's quick placement while it plans again: not its plan yet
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
    // What else the Mac's pages draw (11 Dec): the timers alongside, today's meals, each tag's and kind's paint; and
    // To-do as the Mac lists it: the To-do page's choice, each to-do's next start, what's done today, the late work.
    var alongside: [Timer]? = nil
    var meals: Meals? = nil
    var paints: Paints? = nil
    var todoView: TodoView? = nil
    var next: [String: String]? = nil  // item id → its next block's start (past the week too)
    var doneToday: [Todo]? = nil
    var late: [LateItem]? = nil
    var calendarTargets: [Target]? = nil  // the calendars an event can be on (the Mac's event editor's list)
    // Past the week (11 Dec: "events far into the future don't show up"): Friday's plan to the end of its weeks, then
    // your calendars a year ahead as they are; taken into `plan` as it's read (taking(later:)), so every view has them
    var later: Plan? = nil
    // Before today (17 Dec, the owner: "swipe to see prev dates", "4 weeks back"): the Plan page's answer for the days
    // from `pastFrom` to today's start, taken into `plan` as it's read; none from a Mac that doesn't send it
    var past: Plan? = nil
    var pastFrom: String? = nil
    // How it looks: the Mac's as it's read, which a new phone starts out as; the phone's own in what's shown (Phone.look,
    // 29 Dec). And the week's first day. None from a Mac that doesn't send them: the phone's own
    var look: LookOut? = nil
    var pages: Bool? = nil  // your Mac answers Settings behind the eye (26 Dec); none from an older Friday
    var weekStart: String? = nil
    // Each day's sleep and break, from pastFrom to the end of the plan's weeks, and the deadlines a year ahead, as the
    // Mac's calendar says them (17 Dec: its breaks, deadlines and sleep bands on the phone); none from an older Mac
    var days: [CalendarDay]? = nil
    var dues: [Due]? = nil
    var breakDays: [BreakDay]? = nil  // each break day's list (vacation_day), to tick off (17 Dec: "Show + tick off")
    var rules: [String: String]? = nil  // each rule's sentence by its name (the Rules page's): Try elsewhere's costs

    /// A break day's list (VacationDayOut): what to get done that day, ticked off or not.
    struct BreakDay: Codable, Equatable {
        var date: String
        var vacation: Break? = nil
        var items: [BreakThing]
    }

    /// One thing on a break day's list (VacationThing): a task by name, no times.
    struct BreakThing: Codable, Equatable {
        var itemId: Int
        var title: String
        var area: String? = nil
        var preset: String? = nil
        var ticked: Bool
        var done: Bool
        var timedMin: Int
    }

    /// The break `date` is on, if any.
    func breakOn(_ date: String) -> Break? { days?.first { $0.date == date }?.vacation }

    /// A day as the Mac's calendar heads it (CalendarDay): its limit, its night (wind-down from `bedtime` to `core`,
    /// the core night to the next morning's `wake`) and the break it's on.
    struct CalendarDay: Codable, Equatable {
        var date: String
        var capHours: Double
        var pace: String? = nil
        var bedtime: String
        var core: String
        var wake: String
        var vacation: Break? = nil
    }

    /// The break a day is on (VacationDay): Off or Light (about workMin of work), which of its days, its list so far.
    struct Break: Codable, Equatable {
        var id: Int
        var name: String
        var mode: String
        var dayN: Int
        var days: Int
        var workMin: Int
        var keepSleep: Bool? = nil
        var planMeals: Bool? = nil  // none from an older Mac
        var things: Int? = nil
        var ticked: Int? = nil
    }

    /// A deadline, as the Mac's calendar marks it (DueMarker).
    struct Due: Codable, Equatable {
        var itemId: Int
        var title: String
        var due: String
    }

    /// Settings → Appearance, as Friday's settings keep it (`look`, src/friday/core/settings.py Look): the Mac's in what it
    /// sends, this phone's own once shown (Phone.look).
    struct LookOut: Codable, Equatable, Hashable {
        var theme: String
        var accentHue: Int
        var blocks: String
        var headFont: String
        var headWeight: String
        var hours: String
        var deadlines: String
        var todoRows: String
        // This phone's alone, never in what your Mac sends (its windows each have their own, of the Mac's): none is Off and
        // Glass, as the app was before there was a choice (29 Dec)
        var glow: String? = nil  // "Off", "Today" or "More"
        var panels: String? = nil  // "Glass", "Flat" or "Outline"

        static let standard = LookOut(theme: "Match system", accentHue: 255, blocks: "Soft", headFont: "Serif",
                                      headWeight: "Bold", hours: "Waking", deadlines: "Chips", todoRows: "Compact")
    }
    var ahead: [Event]? = nil
    var sleep: Sleep? = nil  // tracked sleep, for the Meals & sleep tab; none when you don't track it
    /// The moment it was made: in UTC, as a local time says it twice in autumn's repeated hour (23 Dec, the audit: a plan
    /// made at 1:05am after one at 1:50am was taken for the older); from an older Mac, its local time's.
    var moment: Date? { madeUtc.flatMap { Words.date($0, in: "UTC") } ?? Words.date(made, in: timezone) }
    static let aheadIDs = 1_000_000_000  // from here, an event of your calendar's that isn't Friday's yet (ahead, drawn)

    /// A work block as the plan has it now: pinned, locked or let go since its card opened (the card stays open and
    /// shows it); planned again around its time (a pinned block grows around where it was put, so its start and key
    /// change), the one of its task over most of that time; as it was when it's no longer there. An event's card reads
    /// its event, so it's itself; and so is what you timed or ate, never the planned block it covered (23 Dec, the audit:
    /// a sitting's card had that block's hours, with Start, Pin and Delete on time gone by), but what you're timing or
    /// eating at `now`, which goes on with its card open.
    func live(_ b: Block, now: String? = nil) -> Block {
        if b.isFixed {  // an event as it is now: edited, its title and times (13 Dec, the review: the card kept the old)
            let date = Words.calendarDay(b.start)
            let now = (plan.fixed + repeating(around: date)).filter { $0.id == b.itemId }
                .compactMap(Self.block(of:))
            return now.first { $0.key == b.key } ?? now.first ?? b
        }
        if b.look != nil { return (timing(now: now) + eaten(now: now)).first { $0.key == b.key && $0.look == b.look } ?? b }
        if let same = plan.blocks.first(where: { $0.key == b.key }) { return same }
        let overlap = { (o: Block) in
            Words.minutes(from: max(o.start, b.start), to: min(o.end, b.end)) ?? 0
        }
        return plan.blocks.filter { $0.itemId == b.itemId && overlap($0) > 0 }.max { overlap($0) < overlap($1) } ?? b
    }
    var repeats: [Repeat]? = nil  // your calendars' repeats past what was read time by time: drawn here (Repeats.swift)

    /// Your sleep, as the Mac's Now bar taps it: the tap to make now, this morning's and tonight's, the nap you're taking,
    /// the last week's nights.
    struct Sleep: Decodable, Equatable {
        var on: Bool
        var next: String? = nil  // "done", "bed", "up", "ready"
        var up: String? = nil
        var ready: String? = nil
        var done: String? = nil
        var nights: [Night]? = nil
        var napping: Nap? = nil
        var usualNapMin: Int? = nil

        struct Night: Decodable, Equatable {
            var date: String  // the evening's
            var bed: String? = nil
            var up: String? = nil
            var sleptMin: Int? = nil
        }

        struct Nap: Decodable, Equatable {
            var start: String
            var end: String? = nil
        }

        /// The Mac's Now bar's words for each tap (web/src/now/Dock.tsx TAPS): what it asks, and its button.
        static let taps: [String: (ask: String, button: String)] = [
            "up": ("Just up?", "I'm up"), "ready": ("Morning routine done?", "Ready to work"),
            "done": ("Done with work for the night?", "Done with work"), "bed": ("Heading to sleep?", "Going to bed"),
        ]
        /// To bed or up, in the nights at once, by the evening's date as the Mac files them: up, the night before's; to bed
        /// before noon, still the night before's.
        mutating func tap(_ kind: String, at: String) {
            let day = String(at.prefix(10)), before = kind == "up" || at < "\(day)T12:00"
            let date = before ? Words.adding(-1, to: day) ?? day : day
            var all = nights ?? []
            let i = all.firstIndex { $0.date == date } ?? { all.insert(Night(date: date), at: 0); return 0 }()
            if kind == "up" { all[i].up = at } else { all[i].bed = at }
            nights = all
        }

        /// The tap after one, as a night goes: done with work, to bed; up, ready to work. After going to bed nothing, for the
        /// hour the Mac asks nothing too (24 Dec, the audit: "I'm up" came under the finger that had just tapped to bed).
        static let after = ["done": "bed", "up": "ready"]
    }
    var suggestions: Int? = nil  // how many suggestions wait in the Mac's Inbox: they're answered there
    var newEventsTo: String? = nil  // where a new event goes: a calendar's id, "" only Friday, none: only Friday

    /// A calendar an event can be on: its id, name, the account it's in, its paint.
    struct Target: Decodable, Equatable, Identifiable {
        var id: String
        var name: String
        var via: String  // "google" or "mac"
        var account: String?
        var color: String?
    }

    /// An event's calendar as words, when it can't be changed here: a calendar's own repeat, or one on a calendar Friday
    /// doesn't write to. Its card and Edit both say it (23 Dec, the audit: Edit offered the calendars, and the pick did
    /// nothing).
    func calendarWords(_ e: Event) -> String? {
        guard !movable(e), let name = e.calendar else { return nil }
        return name + (e.calendarRepeat == true ? " · its repeat moves there" : "")
    }

    /// Whether an event's calendar can be changed here, and its target now: one only in Friday (nil), or on a
    /// calendar Friday writes to; not a calendar's own repeat, which moves in its calendar.
    func movable(_ e: Event) -> Bool {
        if e.calendarRepeat == true { return false }
        guard let name = e.calendar else { return true }
        return e.savesToCalendar == true && (calendarTargets ?? []).contains { $0.name == name }
    }

    struct Calendar: Decodable, Equatable, Identifiable {
        var name: String
        var color: String?
        var hidden: Bool?  // hidden on the Mac
        var id: String { name }
    }

    struct Block: Codable, Equatable, Identifiable {  // Codable: a picked way's, kept with what's unanswered
        var key: String  // "T42@2026-10-20T14:00"
        var itemId: Int
        var title: String
        var preset: String?
        var start: String
        var end: String
        var fixed: Bool? = nil  // a class or event at its time, not planned work
        var paint: String? = nil  // an event's own paint (`Snapshot.day` sets it): the pigment's id
        var state: String? = nil  // a past block: done, timed, missed or gone (Friday's past plan)
        var area: String? = nil  // its tag, for its paint
        var pinned: String? = nil  // "preferred" (pinned here) or "locked"
        var tentative: Bool? = nil  // might not happen: planned loosely
        var look: String? = nil  // drawn as: "sitting" (you timed it), "meal" (you ate it), "eating", "running" (timing now)
        // an event's say over its time, as the Mac's Plan page draws it: "off" (you're not going, or a break pauses it),
        // "proposed" (Friday would give it to work: yours to decide), "open" (its time free for work), "holds" (its
        // time is a task's)
        var held: String? = nil
        /// An event whose time stays yours: one you work through, one marked free (the Mac's `left_out`). It's on while
        /// nothing else is, and never what's next (24 Dec, the user's answer: as on the Mac, it doesn't end your free time).
        var open: Bool? = nil
        var id: String { key }
        var isFixed: Bool { fixed ?? false }
        /// Added here and still on its way to the Mac: not a meal of no routine, whose id is negative too (23 Dec, the
        /// audit: a snack said "Sending to your Mac" for good).
        var isSending: Bool { look == nil && itemId < 0 }
        /// An all-day event's, from one midnight to a later one.
        var isAllDay: Bool { isFixed && start.hasSuffix("T00:00") && end.hasSuffix("T00:00") && end > start }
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
        var leftOut: String? = nil  // why it doesn't hold its time: skipped, through, free, paused, calendar, filtered
        var blocksTime: Bool? = nil  // whether it keeps work off its time (24 Dec); none from an older Mac
        var givesWayTo: String? = nil  // the work Friday would skip it for
        var optional: Bool? = nil  // an optional event (gym): Friday's to give to work until you choose
        var going: Bool? = nil  // you said you're going this time
        var eventKind: String? = nil  // "shove": time you shoved
        var seriesId: Int? = nil
        var holds: Holds? = nil  // an event whose time is for a task
        var savesToCalendar: Bool? = nil  // changes made here are saved back to its calendar
        var location: String? = nil
        var notes: String? = nil
        var alertMin: Int? = nil  // its alert, minutes before it starts; none: no alert (21 Dec)
        var ahead: Bool? = nil  // on your calendar past Friday's weeks: shown as it is, not Friday's yet
        var calendarRepeat: Bool? = nil  // one of a calendar's own repeats: Delete asks whether it goes there too
        var paint: String? { color ?? chromaColor ?? categoryColor ?? calendarColor }

        struct Holds: Decodable, Equatable {
            var id: Int?
            var title: String?
        }
        /// All day, as the Mac's pages tell it: from one midnight to a later one (web/src/shell/EventPane.tsx).
        var isAllDay: Bool {
            guard let start, let end else { return false }
            return start.hasSuffix("T00:00") && end.hasSuffix("T00:00") && end > start
        }
    }

    struct Plan: Decodable, Equatable {
        var blocks: [Block]
        var fixed: [Event]
        var sessions: [Block]? = nil  // what you timed, when you did it (keys S<id>@<start>)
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
        var area: String? = nil  // its tag
        var parentId: Int? = nil  // the project it's a step of
        var doneMin: Int? = nil
        // 24 Dec, change 7: a length of Friday's moves with the work (planner/progress.py): whose it is, how much of it you
        // said is done, and what will be left after each further quarter hour of this sitting (none before then: yours)
        var lengthBy: String? = nil
        var background: Bool? = nil
        var share: Double? = nil
        var leftAfter: [Double]? = nil
        var firmness: String? = nil  // "hard": a deadline that holds
        var pointlessLate: Bool? = nil  // never planned after its due
        var fadingLate: Bool? = nil  // matters less the longer it's overdue
        var certainty: String? = nil  // "tentative": might not happen
        var isOpen: Bool { (status ?? "todo") == "todo" && when != "fixed" }
        /// Overdue work that still has to be done: a hard deadline that doesn't fade or stop mattering once passed.
        var stillMatters: Bool { firmness == "hard" && !(pointlessLate ?? false) && !(fadingLate ?? false) }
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
        var kind: String  // "late", "lock", "learned", "break", "length"
        var title: String
        var detail: String?
        var pinId: Int?
        var items: [LateItem]?
        var options: [Option]? = nil  // learned, length: its answers
        var update: String? = nil  // learned: "rule" or "learned", the side Friday would change
        var evidence: [Evidence]? = nil  // learned: where it comes from
        var start: String? = nil  // a break: its first day
        var end: String? = nil  // and its last
        var name: String? = nil  // what it would be called
        var id: String { key }
        var late: [LateItem] { items ?? [] }
        var answers: [Option] { options ?? [] }

        struct Option: Decodable, Equatable, Identifiable {
            var id: String
            var label: String
            var detail: String?
            var recommended: Bool?
        }

        struct Evidence: Decodable, Equatable {
            var label: String
            var text: String
        }
    }

    /// Meals as Insights → Meals has them: today's, each where you ate it, and the one you're eating.
    struct Meals: Decodable, Equatable {
        var on: Bool
        var eating: Meal? = nil
        var days: [MealDay]? = nil
        var next: String? = nil  // the meal it's time for, as the Mac's Now bar offers it ("Lunch?")
        var again: String? = nil  // the last one today, offered again ("Another dinner")
        var routines: [String: Int]? = nil  // today's routine for each meal, by item id: started, that meal eaten (18 Dec)

        struct Meal: Decodable, Equatable {
            var id: Int
            var kind: String
            var date: String
            var start: String?
            var end: String?
            var skipped: Bool?
            var itemId: Int?
            var nth: Int?
        }

        struct MealDay: Decodable, Equatable {
            var date: String
            var meals: [Meal]?
        }
    }

    /// Each tag's and kind's paint, as the Mac's pages decide them (src/friday/core/paints.py).
    struct Paints: Decodable, Equatable {
        var tags: [Named]
        var kinds: [Named]

        struct Named: Decodable, Equatable {
            var name: String
            var paint: Pigment
        }

        /// A pigment's id ("green"), a hue (an older tag's, 0–359), or "n", the neutral gray.
        enum Pigment: Decodable, Equatable {
            case id(String)
            case hue(Int)

            init(from decoder: Decoder) throws {
                let one = try decoder.singleValueContainer()
                if let hue = try? one.decode(Int.self) { self = .hue(hue) } else { self = .id(try one.decode(String.self)) }
            }
        }
    }

    /// How your Mac's To-do page lists things (settings `todo_view`).
    struct TodoView: Decodable, Equatable {
        var group: String
        var sort: String
        var showDone: Bool
    }

    struct Timer: Decodable, Equatable {
        var itemId: Int?
        var title: String?
        var started: String?
        var began: String? = nil  // the same to the second, in UTC, "2026-10-19T13:08:47Z" (24 Dec); none from an older Mac
        var minutes: Int?
        var elapsedS: Int? = nil  // the running sitting so far, when the Mac said
    }

    /// A snapshot record's body: deflated JSON, base64 (LinkZone.packed); nil when it isn't one this phone reads.
    static func read(_ body: String) -> Snapshot? {
        guard let data = LinkZone.unpacked(body) else { return nil }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return (try? decoder.decode(Snapshot.self, from: data))?.takingLater()
    }

    /// The week with what's past it: Friday's blocks and events to the end of its weeks, then your calendars ahead;
    /// each once (a day the week and the rest both reach).
    func takingLater() -> Snapshot {
        var s = self
        if let later {
            let keys = Set(s.plan.blocks.map(\.key)), ids = Set(s.plan.fixed.map(\.id))
            s.plan.blocks += later.blocks.filter { !keys.contains($0.key) }
            s.plan.fixed += later.fixed.filter { !ids.contains($0.id) }
        }
        if let past {  // before the week: the days the Mac sent, each once
            let keys = Set(s.plan.blocks.map(\.key)), ids = Set(s.plan.fixed.map(\.id))
            s.plan.blocks = past.blocks.filter { !keys.contains($0.key) } + s.plan.blocks
            s.plan.fixed = past.fixed.filter { !ids.contains($0.id) } + s.plan.fixed
            let sat = Set((s.plan.sessions ?? []).map(\.key))
            s.plan.sessions = (past.sessions ?? []).filter { !sat.contains($0.key) } + (s.plan.sessions ?? [])
        }
        s.plan.fixed += ahead ?? []
        s.later = nil
        s.past = nil
        s.ahead = nil
        return s
    }

    var words: Words { Words(clock: clock, dayStart: dayStart) }

    /// Open to-dos: what To-do lists, events aside.
    var openTodos: [Todo] { todos.filter(\.isOpen) }

    /// To-do as the Mac's To-do page lists it (web/src/lib/todo.ts), its Short term list: a repeat once, its next time,
    /// in the order work happens, by next block, then due; what you just added here, still on its way to the Mac,
    /// first. Meals and habits are left to Today and the week, where they happen (as the Mac's Due list leaves them).
    var todoList: [Todo] { listing(openTodos) }

    /// The same, of these open to-dos.
    func listing(_ open: [Todo]) -> [Todo] {
        let next = nextStarts  // the Mac's, past the week too
        let key = { (t: Todo) in next[t.id] ?? t.release ?? t.due ?? "" }
        var rows: [Todo] = []
        var bySeries: [Int: Todo] = [:]
        for todo in open where todo.longTerm != true && todo.preset != "Routine" && todo.preset != "Habit" {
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

    /// A day as the calendar draws it, as the Mac's Plan page does (web/src/plan/Grid.tsx), with your switches (its
    /// Show): Friday's plan and its past, each calendar, what the filter hides; and what you did: the sittings you timed,
    /// in place of the planned blocks they covered; the meals you ate (Insights → Meals), in place of the routines they
    /// ticked off; and what you're timing `now`, from when you started. Each is laid out beside the rest of its hours,
    /// never over them (11 Dec, the user: "the current timinig is overshadowwing all of that"). An event on two
    /// calendars is drawn once.
    func day(_ date: String, showing: Showing, now: String? = nil) -> [Block] {
        let pastPlan = showing.pastPlan ?? showPastPlan ?? true
        let meals = eaten(now: now)
        let ate = Set(meals.map(\.itemId).filter { $0 > 0 })  // the routines a meal stands for: they give way
        // the calendar's day, midnight to midnight, as the Mac's Plan page draws it (17 Dec): what runs over midnight
        // shows on both days
        // which are on this day, by their times read in place: an event is two dozen strings, and copying a calendar's
        // year of them to look at two was most of the time a month took (22 Dec)
        let covers = Words.covering(date)
        let (blocks, fixed) = (plan.blocks, plan.fixed)
        let todays = blocks.indices.filter { covers(blocks[$0].start, blocks[$0].end) }.map { blocks[$0] }
        let dated = fixed.indices.filter { covers(fixed[$0].start ?? "", fixed[$0].end ?? "") }.map { fixed[$0] }
        let on = { (b: Block) in covers(b.start, b.end) }
        let away = breakDates, words = words
        let work = showing.plan
            ? todays.filter { (pastPlan || $0.state == nil) && !away.contains(words.planningDay($0.start))
                && $0.state != "timed" && $0.state != "gone" && !ate.contains($0.itemId) } : []
        let sittings = (plan.sessions ?? []).filter { on($0) && !ate.contains($0.itemId) }.map { sitting -> Block in
            var b = sitting
            b.look = "sitting"
            return b
        }
        let did = sittings + meals.filter(on) + timing(now: now).filter(on)
        var seen = Set<String>()
        let events = (dated + repeating(around: date)).compactMap { e -> Block? in
            // on each day it covers (13 Dec, the review: a timed event past midnight, or over days, showed on its first)
            guard let start = e.start, let end = e.end, covers(start, end), !e.isAllDay,
                  showing.shows(e), seen.insert("\(e.title)\u{0}\(start)\u{0}\(end)").inserted else { return nil }
            return Self.block(of: e)
        }
        return (work + did + events).sorted { ($0.start, $0.end, $0.title) < ($1.start, $1.end, $1.title) }
    }

    /// The event a block on the calendar is: in Friday's plan, or a repeat of your calendar's drawn past it (13 Dec,
    /// the review: one of those opened as if it were work, with a Delete the Mac refused).
    func event(of block: Block) -> Event? {
        guard block.isFixed else { return nil }
        return plan.fixed.first { $0.id == block.itemId }
            ?? repeating(around: Words.calendarDay(block.start)).first { $0.id == block.itemId }
    }

    /// An event at a time, as the calendar draws it.
    static func block(of e: Event) -> Block? {
        guard let start = e.start, let end = e.end else { return nil }
        var b = Block(key: "F\(e.id)@\(start)", itemId: e.id, title: e.title, preset: e.preset, start: start, end: end,
                      fixed: true, paint: e.paint)
        b.held = Day.held(e)
        if e.leftOut != nil { b.open = true }  // not from `held`: one you marked free can have a suggestion on it too
        return b
    }

    /// Every meal eaten today and the one being eaten (to `now`), as blocks that look like the routine they ticked off
    /// (web/src/plan/pastMeals.ts): its name, or "Second dinner"; skipped ones draw nothing.
    func eaten(now: String?) -> [Block] {
        guard let meals, meals.on else { return [] }
        let routine = Dictionary((plan.blocks + (plan.sessions ?? [])).map { ($0.itemId, $0) }, uniquingKeysWith: { a, _ in a })
        var seen = Set<Int>()
        var out: [Block] = []
        for m in (meals.days ?? []).flatMap({ $0.meals ?? [] }) + (meals.eating.map { [$0] } ?? []) {
            // one being eaten shows a minute at least, so it's there the moment it starts, as a timer is (17 Dec)
            guard !(m.skipped ?? false), let start = m.start, seen.insert(m.id).inserted,
                  let end = m.end ?? now.map({ max($0, Words.shifted(start, by: 1)) }), end > start else { continue }
            let of = m.itemId.flatMap { routine[$0] }
            let title = (m.nth ?? 1) > 1 ? Snapshot.mealLabel(m.kind, nth: m.nth ?? 1) : of?.title ?? Snapshot.mealLabel(m.kind)
            // a meal of no routine stands for no to-do: its own id, never positive (one started here has the phone's
            // negative id, and -id hid the to-do with that number until the Mac answered: 17 Dec)
            out.append(Block(key: "M\(m.id)", itemId: m.itemId ?? -abs(m.id), title: title, preset: of?.preset ?? "Routine",
                             start: start, end: end, state: m.end == nil ? nil : "done", area: of?.area,
                             look: m.end == nil ? "eating" : "meal"))
        }
        return out
    }

    /// "Dinner", "Second dinner", "Third dinner"; past the fifth, "Dinner 6". A snack is always "Snack"
    /// (web/src/body/mealNames.ts).
    static func mealLabel(_ kind: String, nth: Int = 1) -> String {
        let named = kind.prefix(1).uppercased() + kind.dropFirst()
        let ordinals = ["", "Second", "Third", "Fourth", "Fifth"]
        if nth <= 1 || kind == "snack" { return named }
        return nth <= ordinals.count ? "\(ordinals[nth - 1]) \(kind)" : "\(named) \(nth)"
    }

    /// What you're timing, each from when you started to `now` (a minute at least, so one just started shows): the
    /// main timer, then those alongside it, as the Mac's Plan page draws them.
    func timing(now: String?) -> [Block] {
        guard let now else { return [] }
        return ([timer].compactMap { $0 } + (alongside ?? [])).compactMap { t -> Block? in
            guard let item = t.itemId, let start = t.started ?? t.elapsedS.map({ Words.shifted(now, by: -($0 / 60)) })
            else { return nil }
            let end = max(now, Words.shifted(start, by: 1))
            return Block(key: "R\(item)", itemId: item, title: t.title ?? "", preset: todos.first { $0.id == item }?.preset,
                         start: start, end: end, area: todos.first { $0.id == item }?.area, look: "running")
        }
    }

    /// A day's all-day events, as Calendar's all-day row has them: each day from its first to the one before its end.
    /// The all-day events of days side by side, each once (13 Dec, the review: one over both of 2 days was listed
    /// twice, under one id).
    func allDay(_ dates: [String], showing: Showing = Showing()) -> [Event] {
        var seen = Set<String>()
        return dates.flatMap { allDay($0, showing: showing) }.filter { seen.insert("\($0.id)\u{0}\($0.start ?? "")").inserted }
    }

    func allDay(_ date: String, showing: Showing = Showing()) -> [Event] {
        var seen = Set<String>()
        let fixed = plan.fixed  // read in place, as `day` does
        let dated = fixed.indices.filter { (fixed[$0].start ?? "~").prefix(10) <= date && date < (fixed[$0].end ?? "").prefix(10) }
        return (dated.map { fixed[$0] } + repeating(around: date)).filter { e in
            guard let start = e.start, let end = e.end, e.isAllDay, start.prefix(10) <= date, date < end.prefix(10),
                  showing.shows(e) else { return false }
            return seen.insert("\(e.title)\u{0}\(start)").inserted
        }
    }

    /// An all-day event's name in the all-day row of the days shown: on only one of them, that day first, as its deadlines'
    /// count says it (23 Dec, the audit: tomorrow's holiday read as today's too).
    func allDayTitle(_ block: Block, among days: [String]) -> String {
        let on = days.filter { Words.covers(block.start, block.end, on: $0) }
        guard on.count < days.count, let first = on.first else { return block.title }
        return "\(Words.weekday(first)) · \(block.title)"
    }

    /// A day as a list has it: its all-day events, then what's at a time (23 Dec, the audit: the week's list left them
    /// out, and said "Nothing planned." on a birthday).
    func listed(_ date: String, showing: Showing = Showing(), now: String? = nil) -> [Block] {
        allDay(date, showing: showing).compactMap(Self.block(of:)) + day(date, showing: showing, now: now)
    }

    /// The days on a break: each has a list, not times (17 Dec, as the Mac's Grid.tsx), so its planned blocks aren't drawn,
    /// nor named as next. Which of them are a break's goes by your planning day, as Friday plans: the small hours are the
    /// day before's (24 Dec, the audit: work at 12:15am on the eve of a break was on no day).
    var breakDates: Set<String> { Set((days ?? []).filter { $0.vacation != nil }.map(\.date)) }

    /// The paint a block wears, as the Mac's pages paint it (web/src/theme/LookProvider.tsx `paint`): an event its own;
    /// work its tag's paint first, else its kind's (moved off the paints your events wear), and work with neither in
    /// Friday's ink; a meal or a routine with no paint the neutral gray. The tags' and kinds' paints come decided by the
    /// Mac (src/friday/core/paints.py; 11 Dec, the user: "the oclors are not preserved from the actual friday to the app").
    func shade(of block: Block) -> Shade {
        if block.isFixed { return .pigment(block.paint ?? "graphite") }
        let painted = block.area != nil || block.preset == "Routine" || block.preset.map { kinds[$0] != nil } == true
        return painted ? shade(area: block.area, preset: block.preset) : .ink
    }

    /// A tag's or a kind's paint, as the Mac's `color(area, preset)`: the tag's when it has one, else the kind's, else
    /// the neutral gray. A to-do's dot.
    func shade(area: String?, preset: String?) -> Shade {
        if let area, let tagged = tags[area] { return Shade(tagged) }
        return preset.flatMap { kinds[$0] }.map(Shade.init) ?? .neutral
    }

    var tags: [String: Paints.Pigment] { Dictionary((paints?.tags ?? []).map { ($0.name, $0.paint) }, uniquingKeysWith: { a, _ in a }) }

    /// The kinds' paints, as the Mac sent them; a Mac from before it sent them, their own (KIND_PAINT).
    var kinds: [String: Paints.Pigment] {
        guard let sent = paints?.kinds else { return Snapshot.kindPaints.mapValues { .id($0) } }
        return Dictionary(sent.map { ($0.name, $0.paint) }, uniquingKeysWith: { a, _ in a })
    }

    static let kindPaints: [String: String] = [
        "Assignment": "green", "Reading": "green", "Exam prep": "green", "Project": "green", "Routine": "yellow",
        "Errand": "manganese", "Task": "manganese", "Work task": "blue", "Side project": "violet", "Habit": "purple",
        "Maybe": "graphite",
    ]

    /// The planning days the phone shows: today and the six after it.
    var week: [String] { (0..<7).compactMap { Words.adding($0, to: today) } }
}

extension Telling.Event {
    /// An event's alert, from the event as the phone shows it; none without one.
    init?(_ e: Snapshot.Event, in zone: String) {
        guard let start = e.start, let before = e.alertMin, let at = Telling.at(start, before: before, zone: zone) else { return nil }
        self.init(id: e.id, title: e.title, start: start, at: at, allDay: e.isAllDay, location: e.location)
    }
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

/// What a block or a dot is painted with: a pigment, a hue (an older tag's), the neutral gray, or Friday's ink
/// (Paint.color draws each).
enum Shade: Codable, Hashable {  // Codable: carried to the glances (Glance.swift), which have no snapshot
    case pigment(String)
    case hue(Int)
    case neutral
    case ink

    /// A hue's or the neutral gray's color as the Mac's pages mix it (web/src/theme/look.ts `areaHex`): OKLCH 0.64/0.12
    /// on the light page and 0.76/0.10 on the dark; the gray 0.66/0.68 at 0.015 chroma, hue 150. Nil for a pigment's or
    /// the ink's, which have their own.
    func hex(dark: Bool) -> UInt32? {
        switch self {
        case .hue(let h): return dark ? Shade.oklch(0.76, 0.1, Double(h)) : Shade.oklch(0.64, 0.12, Double(h))
        case .neutral: return Shade.oklch(dark ? 0.68 : 0.66, 0.015, 150)
        default: return nil
        }
    }

    /// A color from OKLCH, each channel clamped to sRGB, as the Mac's pages mix one (web/src/theme/look.ts `oklch`).
    static func oklch(_ lightness: Double, _ chroma: Double, _ hue: Double) -> UInt32 {
        let a = chroma * cos(hue * .pi / 180), b = chroma * sin(hue * .pi / 180)
        let l = pow(lightness + 0.3963377774 * a + 0.2158037573 * b, 3)
        let m = pow(lightness - 0.1055613458 * a - 0.0638541728 * b, 3)
        let s = pow(lightness - 0.0894841775 * a - 1.291485548 * b, 3)
        let rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                   -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                   -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s]
        let channel = { (x: Double) -> UInt32 in
            let c = max(0, min(1, x))
            let g = c <= 0.0031308 ? 12.92 * c : 1.055 * pow(c, 1 / 2.4) - 0.055
            return UInt32((g * 255).rounded(.toNearestOrAwayFromZero))
        }
        return rgb.map(channel).reduce(0) { $0 << 8 | $1 }
    }

    init(_ sent: Snapshot.Paints.Pigment) {
        switch sent {
        case .hue(let h): self = .hue(h)
        case .id("n"): self = .neutral
        case .id(let id): self = .pigment(id)
        }
    }
}

extension Snapshot.LookOut {
    /// From a setting's value, by the names Friday's settings use; none when it isn't a look.
    init?(settings value: [String: Any]) {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        guard let data = try? JSONSerialization.data(withJSONObject: value), let read = try? decoder.decode(Self.self, from: data)
        else { return nil }
        self = read
    }

    /// As Friday's settings keep it, the phone's own two always said: Settings shows one of each picked.
    var asSettings: Any? {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        var whole = self
        (whole.glow, whole.panels) = (glow ?? "Off", panels ?? "Glass")
        return (try? encoder.encode(whole)).flatMap { try? JSONSerialization.jsonObject(with: $0) }
    }

    /// Settings → Appearance → Glow on this phone: a soft light in the dark theme (29 Dec, drawn in UI/iphone-own-look).
    enum Shines { case off, today, more }
    var shines: Shines { glow == "Today" ? .today : glow == "More" ? .more : .off }

    /// What a glow can light: today's date, the red line at now, the timer's ring.
    enum Lit { case today, now, ring }
    func lights(_ what: Lit) -> Bool { shines == .more || (shines == .today && what == .today) }

    /// And Floating panels: how the Now bar and the cards that slide up are painted. Glass is iOS's own.
    enum Panel { case glass, flat, outline }
    var panel: Panel { panels == "Flat" ? .flat : panels == "Outline" ? .outline : .glass }
}
