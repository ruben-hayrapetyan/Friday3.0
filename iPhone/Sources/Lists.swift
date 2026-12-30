import Foundation

/// To-do as the Mac lists it, with the phone's own view settings (11 Dec, the user: "what if you don't want to see it in
/// sorted order but rather the order that you see it on the mac. what if you don'twant to see overdue assgnments"):
/// grouped as the Mac's To-do page groups (by kind, when or tag; web/src/todo/groups.ts) or as its drawer's Due view
/// (web/src/lib/dueSoon.ts), sorted as it sorts, overdue work hidden or not, today's done work shown or not. Same as
/// your Mac by default: its To-do page's choice (settings `todo_view`). tests/phone/todo_views.json holds what the
/// web's own functions say for one case; this is held to it (iPhone/Tests/main.swift).
struct ListView: Codable, Equatable {
    static let groups = ["Due", "When", "Tag", "Kind"]
    static let sorts = ["Next up", "Due date", "Length", "Title"]

    var sameAsMac = true  // the Mac's To-do page's grouping, sort and Show done
    var group = "When"
    var sort = "Next up"
    var showDone = false
    var hideOverdue = false  // the phone's own: the Mac lists overdue work

    /// What's in effect: the Mac's choice when following it (and it said), else the phone's own.
    func effective(_ mac: Snapshot.TodoView?) -> ListView {
        guard sameAsMac, let mac else { return self }
        var out = self
        out.group = mac.group
        out.sort = mac.sort
        out.showDone = mac.showDone
        return out
    }
}

enum Lists {
    static let kindsFirst = ["Reading", "Assignment", "Exam prep", "Errand"]
    static let other = "Other"
    static let noTag = "No tag"

    /// A kind as a section's name, as the Mac's To-do page says it: "Readings", "Assignments", "Exam prep", "Other".
    static func plural(_ kind: String) -> String {
        kind == other || kind.range(of: "(prep|s|work)$", options: [.regularExpression, .caseInsensitive]) != nil ? kind : kind + "s"
    }

    /// "Today", "Tomorrow", else the weekday and date: "Thu 6" (web/src/lib/dueSoon.ts dayLabel).
    static func dueDay(_ day: String, today: String) -> String {
        if day == today { return "Today" }
        if day == Words.adding(1, to: today) { return "Tomorrow" }
        return "\(Words.weekday(day)) \(Int(day.suffix(2)) ?? 0)"
    }

    /// Why a day has nothing listed: before the days the Mac sent (today, from a Mac that sends no past; 17 Dec, the
    /// four weeks before it); past the year your calendars are read; nothing on your calendar (past the week, where
    /// Friday's own work thins out); or nothing planned.
    static func empty(_ day: String, today: String, pastFrom: String? = nil) -> String {
        guard let gap = Words.days(from: today, to: day) else { return "Nothing planned." }
        if gap < 0 {
            guard let pastFrom else { return "Before today: Friday on your Mac has the past." }
            if day < pastFrom { return "Before \(Words.dayLabel(pastFrom)): Friday on your Mac has the past." }
            return "Nothing planned."
        }
        if gap > 365 { return "Friday reads your calendars a year ahead." }
        return gap >= 7 ? "Nothing on your calendar." : "Nothing planned."
    }

    /// How far a to-do has come, in the Mac's words (todo/groups.ts progress): the share done and "45m of 2h", for the
    /// two-line rows (17 Dec: the Mac's Rows, Two lines).
    static func progress(_ t: Snapshot.Todo) -> (Double, String) {
        if t.amount == "open" { return (0, "Fills free time") }
        let done = t.doneMin ?? 0, total = done + (t.remainingMin ?? 0)
        if total == 0 { return (0, "No length yet") }
        if done == 0 { return (0, "\(Words.dur(total)) to do") }
        if t.fridays, let share = t.share {  // as much as you said (24 Dec, change 7: half done, drawn 56%)
            return (share, "\(Int((share * 100).rounded(.toNearestOrAwayFromZero)))% done")
        }
        return (Double(done) / Double(total), "\(Words.dur(done)) of \(Words.dur(total))")
    }

    /// "1 thing", "2 things" (breaks/words.ts things).
    static func things(_ n: Int) -> String { "\(n) thing\(n == 1 ? "" : "s")" }

    /// A break's note on its band (BreakRow.tsx): "Off", or "Light · about 2h a day".
    static func breakNote(_ v: Snapshot.Break) -> String {
        v.mode == "off" ? "Off" : "Light · about \(Words.dur(v.workMin)) a day"
    }

    /// A break day's line (BreakRow.tsx lineWords): "Off", "Nothing to do", "2 things to do" or "All done".
    static func breakLine(_ v: Snapshot.Break) -> String {
        if v.mode == "off" { return "Off" }
        let all = v.things ?? 0
        if all == 0 { return "Nothing to do" }
        let left = all - (v.ticked ?? 0)
        return left > 0 ? "\(things(left)) to do" : "All done"
    }

    /// Today's list in the Now bar's words (Dock.tsx BreakTap): "2 things to do today", "today's list is done", or
    /// "nothing to do today".
    static func breakToday(_ day: Snapshot.BreakDay) -> String {
        if day.vacation?.mode == "off" || day.items.isEmpty { return "nothing to do today" }
        let left = day.items.filter { !$0.ticked }.count
        return left > 0 ? "\(things(left)) to do today" : "today's list is done"
    }

    /// An empty list's words: what it says, more under it, and whether what's hidden can be shown from there.
    struct Empty: Equatable {
        let title: String
        var words: String? = nil
        var showsOverdue = false
    }

    /// A break day's list with nothing on it, as the Mac's (BreakDay.tsx): any day's, not only today's (23 Dec, the audit).
    static func breakEmpty(_ v: Snapshot.Break) -> String { v.mode == "off" ? "Off: nothing to do." : "Nothing to do." }

    /// Add a to-do's text as it changes from `was` to `now`: what the field says then, and whether it's added. Return is a
    /// new line in what you'd typed, or at its very end: the last letters can come with it (30 Dec: typed fast, "Call the
    /// dentist" and Return stayed in the box, taken for pasted). Lines pasted become one, and wait to be looked at (23 Dec,
    /// the audit: "Buy milk" and "Call mom" were added as "Buy milkCall mom").
    static func typed(_ was: String, _ now: String) -> (text: String, adds: Bool) {
        guard now.contains(where: \.isNewline) else { return (now, false) }
        let line = now.split(whereSeparator: \.isNewline).joined(separator: " ")
        if now.filter(\.isNewline).count == 1, now.filter({ !$0.isNewline }) == was { return (was, true) }
        let end = String(now.reversed().drop(while: \.isNewline).reversed())
        let typedOn = !was.isEmpty && end.hasPrefix(was) && !end.contains(where: \.isNewline)
        return (line, typedOn)
    }

    /// Whether a to-do's row says it's overdue, in red, and how much is left: neither once it's done, as the Mac's (24 Dec,
    /// the audit: a ticked one read "due 2pm" in red, with "2h" left).
    static func row(_ t: Snapshot.Todo, done: Bool, now: String) -> (overdue: Bool, left: Int?) {
        done ? (false, nil) : (t.due.map { $0 < now } ?? false, t.remainingMin)
    }

    /// Whether a due is a deadline: a soft repeat's window (lunch by 2:30, laundry's week) isn't one.
    static func isDeadline(_ t: Snapshot.Todo) -> Bool { t.seriesId == nil || t.firmness == "hard" }

    /// One project's steps next to each other, where its first one falls, so they read under its heading.
    static func stepsTogether(_ todos: [Snapshot.Todo]) -> [Snapshot.Todo] {
        var out: [Snapshot.Todo] = []
        var placed = Set<Int>()
        for todo in todos where !placed.contains(todo.id) {
            let mates = todo.parentId.map { p in todos.filter { $0.parentId == p } } ?? [todo]
            for mate in mates { out.append(mate); placed.insert(mate.id) }
        }
        return out
    }

    /// Within a group: by title A to Z, the most left first, the soonest due first, or when it happens (next block,
    /// else due), each then by id (web/src/todo/groups.ts sorter).
    static func sorted(_ todos: [Snapshot.Todo], by sort: String, next: [Int: String]) -> [Snapshot.Todo] {
        let never = Int.max
        let at = { (t: Snapshot.Todo) in (next[t.id] ?? t.due).flatMap(Words.utcMinutes) ?? never }
        let due = { (t: Snapshot.Todo) in t.due.flatMap(Words.utcMinutes) ?? never }
        let left = { (t: Snapshot.Todo) in t.remainingMin ?? t.durationMin ?? 0 }
        return todos.sorted { a, b in
            switch sort {
            case "Title": return a.title.localizedCompare(b.title) == .orderedAscending
            case "Length": return (left(b), a.id) < (left(a), b.id)
            case "Due date": return (due(a), a.id) < (due(b), b.id)
            default: return (at(a), a.id) < (at(b), b.id)
            }
        }
    }
}

extension Snapshot {
    /// Why the days shown have nothing on them, by the phone's own day (the Mac may not have been heard for days); nil when
    /// they have something, an all-day event too (23 Dec, the audit), or are on a break, whose band says what there is
    /// (24 Dec, the audit: "Nothing planned." under "2 things to do").
    func nothingOn(_ days: [String], showing: Showing, now: String) -> String? {
        guard days.allSatisfy({ listed($0, showing: showing, now: now).isEmpty && breakOn($0) == nil }) else { return nil }
        let today = Words.calendarDay(now)
        return Lists.empty(days.last ?? today, today: today, pastFrom: pastFrom)
    }

    /// The Meals & sleep tab's name: what you track of the two; none, no tab.
    var mealsSleepTab: String? {
        switch (meals?.on == true, sleep?.on == true) {
        case (true, true): return "Meals & sleep"
        case (true, false): return "Meals"
        case (false, true): return "Sleep"
        default: return nil
        }
    }

    /// What's eaten or skipped so far today: the day you're living, as the Mac files a meal (23 Dec, the audit: at
    /// midnight dinner left the list, and a snack after it went as the Mac answered).
    func mealsToday(at now: String) -> [Meals.Meal] {
        meals?.days?.first { $0.date == words.planningDay(now) }?.meals ?? []
    }

    /// Whether the plan is from a while ago: the Mac sends one every ten minutes while it's awake.
    func isOld(at now: String) -> Bool { Words.minutes(from: made, to: now).map { $0 >= 15 } ?? false }

    /// The sleep tap that fits `now`: the Mac's own while its plan is new. Once that's old (the Mac sleeps soon after you
    /// do) it's worked out here, by the Mac's rules (src/friday/commands/sleeping.py offer), from the last nights it sent
    /// and the taps since (23 Dec, the audit: closed at 4pm, the phone offered nothing that evening nor the next morning).
    func sleepTap(at now: String) -> String? {
        guard let sleep, sleep.on else { return nil }
        guard isOld(at: now) else { return sleep.next }
        let today = String(now.prefix(10)), evening = words.planningDay(now)
        if breakOn(evening)?.keepSleep == false { return nil }  // a break that doesn't keep your sleep
        let nights = sleep.nights ?? []
        let beds = nights.compactMap(\.bed).filter { $0 <= now }
        let ups = nights.compactMap(\.up) + [sleep.up].compactMap { $0 }
        let since = { (time: String) in Words.minutes(from: time, to: now) ?? 0 }
        let bedtime = { (date: String?) in days?.first { $0.date == date }?.bedtime }
        // in bed, and not up since: asked from an hour after, for 20 hours (a tap forgotten isn't asked for ever)
        let inBed = beds.max().flatMap { bed in ups.contains { $0 > bed } ? nil : bed }
        if let inBed, since(inBed) < 60 { return nil }
        if let inBed, since(inBed) < 20 * 60 { return "up" }
        // done with work: to bed next, till you're up, or it's time to be and four hours since (24 Dec, the audit: "Heading
        // to sleep?" all morning, to someone who had fallen asleep, or had said "I'm up")
        if let done = sleep.done, since(done) < 8 * 60, !beds.contains(where: { $0 >= done }), !ups.contains(where: { $0 > done }) {
            let night = done < "\(done.prefix(10))T12:00" ? Words.adding(-1, to: String(done.prefix(10))) : String(done.prefix(10))
            let wake = days?.first { $0.date == night }?.wake
            if since(done) < 4 * 60 || wake.map({ now < $0 }) ?? true { return "bed" }
        }
        let up = ups.filter { $0.hasPrefix(today) }.max()
        if up == nil, inBed == nil, now < "\(today)T15:00" {  // no bed tapped: an hour past your bedtime, or as the day starts
            let late = bedtime(Words.adding(-1, to: today)).map { Words.shifted($0, by: 60) } ?? ""
            if now >= max("\(today)T\(dayStart)", late) { return "up" }
        }
        if let up, sleep.ready?.hasPrefix(today) != true, since(up) < 4 * 60 { return "ready" }
        if inBedTonight(evening) || timer != nil { return nil }  // timing something: not done with work yet
        // done with work: from four hours before your bedtime, or 6pm if that's first
        let from = min("\(evening)T18:00", bedtime(evening).map { Words.shifted($0, by: -4 * 60) } ?? "~")
        return now >= from ? "done" : nil
    }

    private func inBedTonight(_ evening: String) -> Bool {
        sleep?.nights?.contains { $0.date == evening && $0.bed != nil } ?? false
    }

    /// The meal it's time for: the Mac's own while its plan is new. Once that's old it's worked out here, by the Mac's rules
    /// (src/friday/commands/eating.py offer): the meal whose time it is, unless you've had or skipped it, are eating, or are
    /// on a break that doesn't plan meals (24 Dec, the audit: the last one it offered, dinner at 7pm, was still asked at 8am,
    /// and Skip then skipped that evening's).
    func mealTap(at now: String) -> String? {
        guard let meals, meals.on, meals.eating == nil else { return nil }
        guard isOld(at: now) else { return meals.next }
        let day = words.planningDay(now)
        if let away = breakOn(day), away.planMeals != true { return nil }
        let had = Set(mealsToday(at: now).map(\.kind))
        return ["breakfast", "lunch", "dinner"].first { !had.contains($0) && isMealtime($0, on: day, at: now) }
    }

    /// Whether it's a meal's time: its routine's that day, while that's still to do; with none, the usual hours (eating.py
    /// in_window, WINDOWS).
    private func isMealtime(_ kind: String, on day: String, at now: String) -> Bool {
        let all = todos + (doneToday ?? []), id = meals?.routines?[kind]
        let series = all.first { $0.id == id }?.seriesId
        let todays = all.first { t in  // that day's own, of a routine that repeats
            (t.id == id || (series != nil && t.seriesId == series)) && t.release.map(words.planningDay) == day
        }
        if let todays {
            guard todays.isOpen, let from = todays.release, let to = todays.due else { return false }
            return from <= now && now <= to
        }
        let hours = ["breakfast": ("06:00", "10:30"), "lunch": ("11:00", "14:30"), "dinner": ("17:00", "21:00")]
        guard let (from, to) = hours[kind] else { return false }
        return from <= now.suffix(5) && now.suffix(5) < to
    }

    /// When planned work is, on a break day: on that day's list, no time, as the Mac says it (web/src/breaks/words.ts
    /// plannedWords): "today's list", "Thu's list", "Fri, Nov 6's list"; none on any other day.
    func listWords(on start: String, today: String) -> String? {
        let day = Words.calendarDay(start)
        guard breakOn(day) != nil else { return nil }
        return day == today ? "today's list" : "\(words.startWhen(day, today: today))'s list"
    }

    /// What the card says with no tap to offer: when Friday asks next.
    func sleepQuiet(at now: String) -> String {
        if breakOn(words.planningDay(now))?.keepSleep == false { return "Sleep isn't tracked on this break." }
        return "Nothing to mark now. Friday asks \(inBedTonight(words.planningDay(now)) ? "in the morning" : "again this evening")."
    }

    /// What the Inbox says under your questions: the suggestions waiting on the Mac, where they're answered (23 Dec, the
    /// audit: the phone told you of a new one, then said "Nothing waiting."). With none, only that nothing's asked here:
    /// the Mac's Inbox holds more the phone doesn't hear of, a day's gap or two copies of a to-do (24 Dec, the audit).
    var inboxWords: String? {
        switch suggestions ?? 0 {
        case 0: return decisions.isEmpty ? "No questions for you here. Anything else is in Friday's Inbox on your Mac." : nil
        case 1: return "1 suggestion waits in Friday's Inbox on your Mac."
        case let n: return "\(n) suggestions wait in Friday's Inbox on your Mac."
        }
    }

    /// What To-do says with nothing in it: what the view leaves out, when that's why (23 Dec, the audit: "Nothing to do"
    /// over a list of undated or hidden overdue work). Due's words are the Mac's (Drawer.tsx).
    func todoEmpty(_ view: ListView, today: String, now: String) -> Lists.Empty {
        var all = view
        all.hideOverdue = false
        if view.hideOverdue, !todoGroups(all, today: today, now: now).isEmpty {
            let others = !todoGroups(ListView(hideOverdue: true), today: today, now: now).isEmpty  // Due's: due later, or never
            return Lists.Empty(title: others ? "Nothing due in the next week, and what's overdue is hidden"
                                             : "Only overdue to-dos, and they're hidden", showsOverdue: true)
        }
        if view.group == "Due", openTodos.contains(where: { $0.preset != "Routine" && $0.preset != "Habit" }) {
            return Lists.Empty(title: "Nothing due in the next week, and nothing overdue that still matters.")
        }
        return Lists.Empty(title: "Nothing to do", words: "Add a to-do with +, as you would on your Mac.")
    }

    var mealsSleepIcon: String { sleep?.on == true ? (meals?.on == true ? "sun.horizon" : "bed.double") : "fork.knife" }

    /// Each to-do's next planned start: the Mac's, past the week too (a project's from its steps'); else the week's.
    var nextStarts: [Int: String] {
        guard let sent = next else { return nextBlocks }
        return Dictionary(sent.compactMap { key, start in Int(key).map { ($0, start) } }, uniquingKeysWith: { a, _ in a })
    }

    /// To-do in its groups, as `view` says (ListView.effective), what a search finds: what you just added, still on its
    /// way to the Mac, first; a group with nothing in it isn't shown. `red`: Overdue, as the Mac's Due view draws it.
    func todoGroups(_ view: ListView, today: String, now: String, query: String = "")
        -> [(name: String, todos: [Todo], red: Bool)] {
        let next = nextStarts
        let parents = Set(openTodos.compactMap(\.parentId))
        let nowAt = Words.utcMinutes(now) ?? 0
        let overdue = { (t: Todo) in t.due.flatMap(Words.utcMinutes).map { $0 < nowAt } ?? false }
        // what To-do lists (todoList: Short term, meals and habits left to the calendar); a project made of steps is
        // its steps, never a to-do itself (web/src/lib/todo.ts withoutStepProjects)
        let keep = { (t: Todo) in !parents.contains(t.id) && Day.matches(t, query) && !(view.hideOverdue && overdue(t)) }
        // what's hidden is left out first: a repeat is then listed at its next time that shows (24 Dec, the audit: last
        // week's problem set, overdue and hidden, hid this week's)
        let found = listing(openTodos.filter(keep))
        let sending = found.filter { $0.id < 0 }
        let listed = found.filter { $0.id >= 0 }  // a repeat once, at its next time (web/src/lib/todo.ts nextOccurrences)
        var out: [(name: String, todos: [Todo], red: Bool)] = sending.isEmpty ? [] : [("", sending, false)]
        if view.group == "Due" {
            // the drawer's Due view: every deadline of the week, a repeat's each time (web/src/lib/dueSoon.ts), a long-term
            // one's too (24 Dec, the audit: one due tomorrow was nowhere on the phone)
            let every = openTodos.filter { $0.id >= 0 && $0.preset != "Routine" && $0.preset != "Habit" && keep($0) }
            let open = every.filter { $0.due != nil && Lists.isDeadline($0) }
                .sorted { ($0.due!, $0.id) < ($1.due!, $1.id) }
            let late = open.filter { overdue($0) && $0.stillMatters }
            if !late.isEmpty { out.append(("Overdue", late, true)) }
            let end = Words.adding(7, to: today) ?? today, words = self.words
            // under the day its row says it's due; past midnight, one still due at the end of the night is today's
            let days = Dictionary(grouping: open.filter { !overdue($0) }) { max(words.dueDay($0.due!), today) }
            for (day, due) in days.sorted(by: { $0.key < $1.key }) where day < end { out.append((Lists.dueDay(day, today: today), due, false)) }
        } else {
            let key = { (t: Todo) -> String in
                switch view.group {
                case "Tag": return t.area ?? Lists.noTag
                case "Kind": return t.preset ?? Lists.other
                default: return Day.section(of: t, next: next[t.id], today: today, words: self.words)
                }
            }
            let rank = { (name: String) -> Int in
                name == Lists.other || name == Lists.noTag ? 2 : view.group == "Kind" && Lists.kindsFirst.contains(name) ? 0 : 1
            }
            let names = view.group == "When" ? Day.sections : Array(Set(listed.map(key))).sorted { a, b in
                let first = Lists.kindsFirst.firstIndex(of: a) ?? -1, second = Lists.kindsFirst.firstIndex(of: b) ?? -1
                if rank(a) != rank(b) { return rank(a) < rank(b) }
                if view.group == "Kind" && first != second { return first < second }
                return a.localizedCompare(b) == .orderedAscending
            }
            for name in names {
                let rows = Lists.stepsTogether(Lists.sorted(listed.filter { key($0) == name }, by: view.sort, next: next))
                if !rows.isEmpty { out.append((view.group == "Kind" ? Lists.plural(name) : name, rows, false)) }
            }
        }
        if view.showDone, let done = doneToday?.filter({ Day.matches($0, query) }), !done.isEmpty {
            out.append(("Done", Lists.sorted(done, by: view.group == "Due" ? "Due date" : view.sort, next: next), false))
        }
        return out
    }
}

/// What the month's grid says of each day: how many things are on it, and up to three of their shades, one each. Kept
/// while the snapshot and your switches stay as they are, so a page sliding by isn't worked out again (22 Dec).
final class MonthMarks {
    struct Mark: Equatable {
        var things: Int
        var shades: [Shade]
    }

    private var from: (s: Snapshot, showing: Showing)?
    private var kept: [String: Mark] = [:]
    private(set) var drawing = 0  // one more with each change of what's marked

    /// The marks of this snapshot, shown with these switches: asked for once a drawing.
    func of(_ s: Snapshot, _ showing: Showing) -> MonthMarks {
        if from?.s != s || from?.showing != showing { (kept, drawing) = ([:], drawing + 1) }
        from = (s, showing)
        return self
    }

    func day(_ day: String) -> Mark {
        if let mark = kept[day] { return mark }
        guard let (s, showing) = from else { return Mark(things: 0, shades: []) }
        // all of a day, but what you're not going to: no dot, and not counted (23 Dec, the audit: a birthday's day had a
        // dot and said "0 things")
        let things = s.listed(day, showing: showing).filter { $0.held != "off" }
        var seen = Set<Shade>()
        let mark = Mark(things: things.count, shades: Array(things.map(s.shade(of:)).filter { seen.insert($0).inserted }.prefix(3)))
        kept[day] = mark
        return mark
    }
}

/// A month's days in weeks from Sunday, as Calendar lays them out; and the first day of the months before and after.
struct MonthGrid: Equatable {
    var weeks: [[String?]] = []
    var before: String?
    var after: String?

    /// The most weeks a month needs: every page of the month is this tall, so the day's list under it keeps its place.
    static let rows = 6

    /// The months the phone pages through, one a page: today's, and twenty years of them either way.
    static let pages = 481

    /// The 1st of the month on page `index`; none past either end.
    static func month(at index: Int, around today: String) -> String? {
        guard (0..<pages).contains(index), let parts = Words.ymd(today) else { return nil }
        let months = parts.year * 12 + parts.month - 1 + index - pages / 2
        return String(format: "%04d-%02d-01", months / 12, months % 12 + 1)
    }

    /// The page `day`'s month is on.
    static func index(of day: String, around today: String) -> Int? {
        guard let there = Words.ymd(day), let here = Words.ymd(today) else { return nil }
        let index = (there.year - here.year) * 12 + there.month - here.month + pages / 2
        return (0..<pages).contains(index) ? index : nil
    }

    /// The week's days as the Mac names them (settings `time.week_start`), Sunday first.
    static let days = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]

    /// The letters over the grid, from `weekStart`.
    static func letters(_ weekStart: String) -> [String] {
        let all = ["S", "M", "T", "W", "T", "F", "S"], from = days.firstIndex(of: weekStart) ?? 1
        return (0..<7).map { all[(from + $0) % 7] }
    }

    /// `day`'s month in weeks from `weekStart` (17 Dec: the Mac's, as its month draws them; Monday unless it says).
    init(of day: String, weekStart: String = "mon") {
        guard let parts = Words.ymd(day), let first = Words.utcDate((parts.year, parts.month, 1)) else { return }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let length = calendar.range(of: .day, in: .month, for: first)?.count ?? 30
        let from = Self.days.firstIndex(of: weekStart) ?? 1
        let lead = (calendar.component(.weekday, from: first) - 1 - from + 7) % 7
        let days: [String?] = Array(repeating: nil, count: lead)
            + (1...length).map { String(format: "%04d-%02d-%02d", parts.year, parts.month, $0) }
        weeks = stride(from: 0, to: days.count, by: 7).map { i in
            let week = Array(days[i..<min(i + 7, days.count)])
            return week + Array(repeating: nil, count: 7 - week.count)
        }
        let monthStart = String(format: "%04d-%02d-01", parts.year, parts.month)
        before = Words.adding(-1, to: monthStart).map { String($0.prefix(8)) + "01" }
        after = Words.adding(length, to: monthStart)
    }
}
