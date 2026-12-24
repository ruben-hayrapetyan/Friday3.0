import Foundation

/// What you're timing, as the timer sheet and the Now bar show it (16 Dec, the user's choices on the proposal page,
/// UI/iphone-timer-redesign: "the 1,2,3 timers with 32 points looks good"): each timer with how much of its task is
/// done and left, as the Mac's Now bar counts them (whole minutes: Day.taskLine), and when it would be done at this
/// pace; up to three at once (DESIGN §8), oldest first, as equals: none of them "also".
struct Timed: Equatable {
    let itemId: Int
    let title: String
    let started: String  // local, as the Mac said
    let since: Date?  // the same to the second: what its clock counts from
    let ranSeconds: Double  // this sitting so far
    let doneMin: Int  // all of it so far: what was done before, and this sitting's whole minutes
    let lengthMin: Int?  // nil: no length to fill (an ongoing one, or none yet)
    let preset: String?
    let area: String?
    let due: String?
    var said: Double? = nil  // how much of it is done as you said, moved on by this sitting: a length of Friday's only

    /// How much of it is done, 0 to 1, as its ring draws it and the Mac's Now bar says it.
    var part: Double { said ?? lengthMin.map { min(1, Double(doneMin) / Double(max(1, $0))) } ?? 0 }
    /// "50% done", or "54m of 1h 30m done".
    var progressWords: String {
        if let said { return "\(Int((said * 100).rounded(.toNearestOrAwayFromZero)))% done" }
        return lengthMin.map { "\(Words.dur(doneMin)) of \(Words.dur($0)) done" } ?? "\(Words.dur(doneMin)) done"
    }

    var ranMin: Int { Int(ranSeconds / 60) }
    var leftMin: Int? { lengthMin.map { max(0, $0 - doneMin) } }
    var overMin: Int { lengthMin.map { max(0, doneMin - $0) } ?? 0 }
    /// When it would be done if you keep going, `now` being when it's read: now and what's left.
    func ends(now: String) -> String { Words.shifted(now, by: leftMin ?? 0) }
    /// Where its length runs out in this sitting: its start, and what was left of it when it began.
    var lengthAt: String? { lengthMin.map { Words.shifted(started, by: max(0, $0 - (doneMin - ranMin))) } }
}

extension Snapshot.Todo {
    /// Whether how long it takes is Friday's to say, so what's done moves it (web/src/lib/whatsLeft.ts fridays).
    var fridays: Bool {
        lengthBy == "friday" && (amount ?? "fixed") == "fixed" && (status ?? "todo") == "todo" && !(background ?? false)
    }

    static func quarters(_ minutes: Double) -> Int { Int((minutes / 15 + 0.5).rounded(.down)) * 15 }

    /// It with `running` minutes more done, and as much less left as that makes, as the Mac's pages count them
    /// (web/src/lib/whatsLeft.ts underWay): one of yours counts down to nothing, and past a guess of Friday's there's still
    /// some left, as its plan has it (24 Dec, change 7: "4m over" beside a plan with half an hour of it ahead).
    func underWay(_ running: Int) -> Snapshot.Todo {
        guard running > 0 else { return self }
        var now = self
        now.doneMin = (doneMin ?? 0) + running
        guard let remaining = remainingMin else { return now }
        guard fridays else {
            now.remainingMin = max(0, remaining - running)
            return now
        }
        if let share, share >= 1 { return now }  // all of it, you said
        let left: Double
        if let said = leftAfter, !said.isEmpty {
            let at = min(Double(running) / 15, Double(said.count - 1)), from = Int(at)
            left = said[from] + (said[min(from + 1, said.count - 1)] - said[from]) * (at - Double(from))
        } else {
            left = Double(max(15, remaining - running))
        }
        now.remainingMin = Snapshot.Todo.quarters(left)
        now.durationMin = Snapshot.Todo.quarters(Double((now.doneMin ?? 0) + (now.remainingMin ?? 0)))
        let first = leftAfter?.first ?? Double(remaining)
        if let share, first > 0 { now.share = min(1, max(share, 1 - (1 - share) * left / first)) }
        return now
    }
}

/// How the sheet lays out what's timed: the whole sheet for one, two columns for two, three rows for three (three
/// columns are too narrow to read on a phone).
enum TimedLayout: Equatable {
    case one, columns, rows

    init(count: Int) {
        self = count <= 1 ? .one : count == 2 ? .columns : .rows
    }
}

extension Snapshot {
    /// The timers running, oldest first; within one minute what was started alongside comes before the one started
    /// last, as the Mac's Now bar and its Plan page's lanes have them (web/src/now/Dock.tsx timersInOrder).
    func timed(at moment: Date) -> [Timed] {
        let all = (alongside ?? []) + [timer].compactMap { $0 }
        let made = all.enumerated().compactMap { index, t -> (Timed, Int)? in
            guard let id = t.itemId, let started = t.started else { return nil }
            let todo = todos.first { $0.id == id }
            // from its second, as the Mac's: a timer just started read up to 59 seconds (23 Dec, the audit)
            let since = t.began.flatMap(Words.instant) ?? Words.date(started, in: timezone)
            let ran = since.map { max(0, moment.timeIntervalSince($0)) } ?? Double(t.elapsedS ?? 0)
            let total = todo.flatMap { todo -> Int? in
                guard todo.amount != "open" else { return nil }
                let now = todo.fridays ? todo.underWay(Int(ran / 60)) : todo
                let length = (now.doneMin ?? 0) + (now.remainingMin ?? 0)
                return length > 0 ? length : nil
            }
            let timed = Timed(itemId: id, title: t.title ?? todo?.title ?? "", started: started, since: since, ranSeconds: ran,
                              doneMin: (todo?.doneMin ?? 0) + Int(ran / 60), lengthMin: total, preset: todo?.preset,
                              area: todo?.area, due: todo?.due,
                              said: todo.flatMap { $0.fridays && total != nil ? $0.underWay(Int(ran / 60)).share : nil })
            return (timed, index)
        }
        return made.sorted { a, b in a.0.started == b.0.started ? a.1 < b.1 : a.0.started < b.0.started }.map(\.0)
    }

    /// What's next on the plan after `now`, other than what's being timed: "then Advising appointment 4:40pm", as the
    /// Mac's Now bar says it.
    func nextAfter(_ now: String, besides timing: Set<Int>) -> Block? { ahead(of: now, besides: timing).first }

    /// The plan's blocks and events that start after `now`, soonest first, without what's being timed, an event whose time
    /// stays yours (Block.open), nor a break day's work: it's a list, no times (23 Dec, the audit: the widget said "then
    /// Reading 2pm" on a day off).
    func ahead(of now: String, besides timing: Set<Int>) -> [Block] {
        let away = breakDates, words = words
        return (plan.blocks.filter { !away.contains(words.planningDay($0.start)) } + eventsOn)
            .filter { $0.start > now && !timing.contains($0.itemId) && $0.look != "running" && $0.open != true }
            .sorted { $0.start < $1.start }
    }

    /// Busy time on a calendar you hid that begins after `now` and before `end` (none: today), the soonest of it, unnamed: it
    /// ends your free time, as the Mac's Now bar has it ("Free until 2pm, then busy": web/src/now/Dock.tsx freeLine; 24 Dec,
    /// the audit: the phone said free straight through it).
    func busyUnnamed(after now: String, before end: String?) -> Block? {
        let end = end ?? "\(Words.adding(1, to: Words.calendarDay(now)) ?? "~")T00:00"
        return hiddenBusy.filter { $0.start > now && $0.start < end }.min { $0.start < $1.start }
    }

    /// The events of calendars you hid that still count as busy, by their times alone: never named.
    var hiddenBusy: [Block] {
        plan.fixed.compactMap { e in
            guard e.hiddenCalendar != nil, e.leftOut == nil, !e.isAllDay, let start = e.start, let end = e.end else { return nil }
            return Block(key: "B@\(start)", itemId: 0, title: "Busy", start: start, end: end, fixed: true, paint: "graphite")
        }
    }

    /// The plan's timed events that are on: those the calendar draws (none your filter or a hidden calendar hides, one
    /// on two calendars once) but not one you're not going to or a break pauses. What the Now bar, the widgets and the
    /// live timer go by (23 Dec, the last audit: they said all of those as on now or next).
    var eventsOn: [Block] {
        let showing = Showing()
        var seen = Set<String>()
        return plan.fixed.compactMap { e in
            guard !e.isAllDay, showing.shows(e), Day.held(e) != "off", let start = e.start, let end = e.end,
                  seen.insert("\(e.title)\u{0}\(start)\u{0}\(end)").inserted else { return nil }
            return Snapshot.block(of: e)
        }
    }
}

/// The stretch of the day the sheet draws, as the Calendar tab draws it: from the earliest start to when the last
/// one would be done (or now), with a little room either side; the hours and half hours in it.
struct DaySlice: Equatable {
    let from: String
    let to: String

    init(from: String, to: String) {
        self.from = from
        self.to = to
    }

    /// What's left drawn past now, at most: a long task's rest runs off the slice's foot (its words say how long), so the
    /// sitting stays large enough to read (a 60-hour report made the slice two days long, the sitting a sliver).
    static let ahead = 120

    /// For what's being timed at `now`: the earliest start to when the last would be done, two hours past now at most.
    /// Either side of now keeps room for its words, a quarter of the other side and 15 minutes at least: the time timed
    /// stands above the now line and what's left hangs under it (a sitting just begun put the time above the slice).
    init(timed: [Timed], now: String) {
        let start = min(timed.map(\.started).min() ?? now, now)
        let end = min(([now] + timed.map { $0.ends(now: now) }).max() ?? now, Words.shifted(now, by: DaySlice.ahead))
        var from = Words.shifted(start, by: -2), to = Words.shifted(end, by: 3)
        let before = Words.minutes(from: from, to: now) ?? 0, after = Words.minutes(from: now, to: to) ?? 0
        if after < max(15, before / 4) { to = Words.shifted(now, by: max(15, before / 4)) }
        if before < max(15, after / 4) { from = Words.shifted(now, by: -max(15, after / 4)) }
        self.init(from: from, to: to)
    }

    var minutes: Int { max(1, Words.minutes(from: from, to: to) ?? 1) }

    /// Where `local` falls, from 0 (the slice's top) to 1 (its foot).
    func share(_ local: String) -> Double {
        min(1, max(0, Double(Words.minutes(from: from, to: local) ?? 0) / Double(minutes)))
    }

    /// The half hours inside it, to rule and label; in a longer one the hours, or every two, three, six or twelve: never
    /// more than seven labels, so a timer left running all day still reads.
    var marks: [String] {
        let step = [30, 60, 120, 180, 360, 720].first { minutes / $0 < 7 } ?? 1440
        var at = Words.shifted(String(from.prefix(14)) + "00", by: 0)
        var out: [String] = []
        while at <= to {
            if at >= from { out.append(at) }
            at = Words.shifted(at, by: step)
        }
        return out
    }

    /// The marks labeled with their time: the hours (a half hour's "12:30pm" ran into the first lane); the half hours
    /// stay faint lines.
    var hours: [String] { marks.filter { $0.hasSuffix(":00") } }
}
