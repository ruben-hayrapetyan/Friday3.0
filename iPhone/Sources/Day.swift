import Foundation

/// The calendar's day and the to-do list, worked out from the snapshot without drawing them (iPhone/test.sh tests
/// these): where each block sits on the day's timeline, what's on now, and To-do's sections and search.
enum Day {
    /// A block placed on its day's timeline: minutes from the day's start (your day start, as the Mac's day runs), and
    /// its column among the blocks it overlaps.
    struct Placed: Identifiable, Equatable {
        let block: Snapshot.Block
        let top: Int
        let length: Int
        let column: Int
        let columns: Int
        var span = 1  // columns it covers: the free ones to its right, for its whole time, as Calendar widens an event
        var id: String { block.key }
    }

    /// The days you can go to on the phone: back to the first day the Mac sent of the past (`earliest`, 17 Dec: "4
    /// weeks back"; none from a Mac that doesn't send it), and the year after today (11 Dec).
    static func reach(today: String, earliest: String?) -> ClosedRange<Int> {
        min(0, earliest.flatMap { Words.days(from: today, to: $0) } ?? 0)...365
    }

    /// The week strip's seven days: the week from today (a week on or back) that holds `chosen`, so a day far ahead or
    /// before today shows in its own week (11 Dec: the strip stayed on this week, a far day chosen in the month marked
    /// nowhere).
    static func weekOf(_ chosen: String, today: String) -> [String] {
        let first = Words.adding(weekStart(of: Words.days(from: today, to: chosen) ?? 0), to: today) ?? today
        return (0..<7).compactMap { Words.adding($0, to: first) }
    }

    /// Days from today to the first of the week holding a day `gap` days away: a week on or back, whole weeks.
    private static func weekStart(of gap: Int) -> Int { Int((Double(gap) / 7).rounded(.down)) * 7 }

    /// The strip's weeks, the first day of each, as it pages: from the week holding the earliest day you can go to,
    /// to the year after today.
    static func weeks(today: String, earliest: String?) -> [String] {
        let range = reach(today: today, earliest: earliest)
        return stride(from: weekStart(of: range.lowerBound), through: range.upperBound, by: 7)
            .compactMap { Words.adding($0, to: today) }
    }

    /// Which of `weeks` holds `chosen`; none for a day past them, chosen in the month (its twenty years).
    static func weekIndex(_ chosen: String, today: String, earliest: String?) -> Int? {
        let first = weekStart(of: reach(today: today, earliest: earliest).lowerBound)
        let at = (weekStart(of: Words.days(from: today, to: chosen) ?? 0) - first) / 7
        return weeks(today: today, earliest: earliest).indices.contains(at) ? at : nil
    }

    /// A day `step` days from `chosen`, if it's one you can go to.
    static func stepped(_ chosen: String, by step: Int, today: String, earliest: String? = nil) -> String? {
        let reach = reach(today: today, earliest: earliest)
        guard let day = Words.adding(step, to: chosen), let gap = Words.days(from: today, to: day),
              let at = Words.days(from: today, to: chosen) else { return nil }
        if reach.contains(gap) { return day }
        // from a day past them, chosen in the month: the one beside it, on the way back (23 Dec, the audit: a swipe from
        // 2028 went to four weeks ago)
        if !reach.contains(at) { return (at > reach.upperBound) == (step < 0) ? day : nil }
        // a week back from a day nearer than that: its first day, once (then no further)
        return step < 0 && at > reach.lowerBound ? Words.adding(reach.lowerBound, to: today) : nil
    }

    /// Which way a swipe turns the day (or week, or month): 1 the next, -1 the one before, nil when it isn't a swipe
    /// across (13 Dec, the user: "the app just sometimes switches the day that i'm looking at", "while touching it": any
    /// drag of 30 points a little more across than up turned the day). A swipe is meant: 60 points across, or a flick
    /// headed that far, and at least twice as far across as up or down.
    /// The same block on the calendar: its key, and the time it had. A new plan can give a key (its item at its start)
    /// to another block of the same item, and a selection or a drag mustn't move with the key (13 Dec: a hold begun
    /// on one went to another, and the phone pinned and locked the wrong one).
    static func same(_ a: Snapshot.Block, _ b: Snapshot.Block) -> Bool {
        a.key == b.key && a.start == b.start && a.end == b.end
    }

    /// A block at a new time, as the phone shows it until the Mac's plan has it: its key names its start.
    static func retimed(_ b: Snapshot.Block, _ start: String, _ end: String) -> Snapshot.Block {
        var moved = b
        moved.key = "\(b.key.split(separator: "@").first ?? "T")@\(start)"
        moved.start = start
        moved.end = end
        return moved
    }

    /// Whether a hold begun at `point` (in the block's own space) is on the block of `size`: a hold counts only on the
    /// block under the finger (13 Dec).
    static func holds(_ size: CGSize, at point: CGPoint) -> Bool {
        point.x >= 0 && point.y >= 0 && point.x <= size.width && point.y <= size.height
    }

    /// Whether a swipe across may turn the day: not while a block or its edge is held, nor just after one is let go
    /// (the two gestures end in either order). 17 Dec: a block moved with the finger drifting sideways turned the day.
    static func turns(held: Bool, heldEnded: Date?, at now: Date) -> Bool {
        !held && (heldEnded.map { now.timeIntervalSince($0) >= 0.5 } ?? true)
    }

    static func swiped(across dx: Double, down dy: Double, heading predicted: Double? = nil) -> Int? {
        let far = abs(dx) >= 60 || (predicted.map { abs($0) >= 140 && $0.sign == dx.sign && abs(dx) >= 24 } ?? false)
        guard far, abs(dx) >= 2 * abs(dy) else { return nil }
        return dx < 0 ? 1 : -1
    }

    /// The minutes a drag of `points` comes to on a timeline of `perHour` points an hour, in quarter hours, as the Mac's
    /// drag snaps.
    static func quarterHours(_ points: Double, perHour: Double) -> Int {
        Int((points / (perHour / 60) / 15).rounded()) * 15
    }

    /// An event's say over its time, as the Mac's Plan page tells them apart (web/src/plan/Pieces.tsx, layers.ts): one
    /// you're not going to (or a break pauses), then one you're giving to work, then Friday's suggestion to, then one whose
    /// time is free for work, then one holding a task's time. What you chose is first: a Mac from before 24 Dec goes on
    /// saying its suggestion after "Skip it".
    static func held(_ e: Snapshot.Event) -> String? {
        if e.leftOut == "skipped" || e.leftOut == "paused" { return "off" }
        if e.leftOut == "through" { return "open" }
        if e.givesWayTo != nil { return "proposed" }
        if e.leftOut != nil { return "open" }
        return e.holds != nil ? "holds" : nil
    }

    /// How a tile is drawn, as the Mac draws its kind (web/src/theme/skin.ts, plan/Pieces.tsx): filled with its paint's
    /// wash or not; its edge; its words gray, struck through; a pin, a lock or "Skip?"; behind the day's work.
    struct TileLook: Equatable {
        enum Edge { case none, solid, dashed, dotted }
        var fill = true
        var edge = Edge.none
        var grayEdge = false
        var stripe = true
        var faded = false
        var struck = false
        var badge: String? = nil  // "pin", "lock", "Skip?"
        var behind = false
        var solid = false  // filled with its paint, words in the page's ink (the Mac's Solid blocks)
    }

    static func tileLook(_ b: Snapshot.Block, solid: Bool = false) -> TileLook {
        var t = TileLook()
        // Solid (the Mac's Appearance): work filled with its paint, as skin.ts fills all but events, meals, maybes and
        // what's done (17 Dec: the phone wears the Mac's look)
        if solid && !b.isFixed && b.preset != "Routine" && b.tentative != true && b.state != "missed" && b.state != "done" {
            t.solid = true
            t.stripe = false
        }
        if b.isFixed {
            switch b.held {
            case "proposed": t.edge = .dotted; t.badge = "Skip?"  // still in its color: yours to decide
            case "off": t = TileLook(fill: false, edge: .dashed, grayEdge: true, stripe: false, faded: true, struck: true, behind: true)
            case "open": t.fill = false; t.edge = .dashed; t.faded = true  // work may go over it
            case "holds": t.edge = .dashed  // a frame round the task it holds
            default: break
            }
            return t
        }
        if b.state == "missed" { return TileLook(fill: false, edge: .dashed, stripe: false, faded: true) }
        if b.pinned == "locked" { t.edge = .solid; t.badge = "lock" }
        if b.pinned == "preferred" { t.badge = "pin" }
        if b.tentative == true && b.pinned == nil { t = TileLook(fill: false, edge: .dashed, stripe: false, faded: true) }
        return t
    }

    /// A tile's words: its title's and its time's size, and the lines its title may take. They grow with the phone's text
    /// size (`grown`: 1 at its usual one) as far as the tile has room: its height is the hours it covers, so its words
    /// can't be as large as you like (23 Dec, the audit: they never grew). Room: the title's line, and the time's under it
    /// from 44 points; across, eight letters.
    struct TileText: Equatable {
        var title: Double
        var time: Double
        var lines: Int
    }

    static func tileText(height: Double, width: Double, grown: Double) -> TileText {
        let title = height < 30 || width < 84 ? 11.5 : 13.0, time = 11.0, line = 1.2  // a line's height, of its size
        let room = max(height - 2, 18) - (height < 30 ? 2 : 8)
        let by = min(grown, room / ((height < 44 ? title : title + time) * line), (width - 16) / (8 * 0.55 * title), 1.8)
        guard by > 1 else { return TileText(title: title, time: time, lines: height < 44 ? 1 : max(2, Int((height - 26) / 16))) }
        let lines = height < 44 ? 1 : max(1, Int((room - time * by * line) / (title * by * line)))
        return TileText(title: title * by, time: time * by, lines: lines)
    }

    /// The hours a day shows, minutes after its midnight, whole hours.
    struct Axis: Equatable {
        var start: Int
        var end: Int
    }

    /// The hours shown, as the Mac's grid has them (Grid.tsx, fitAxis; 17 Dec, the user: the phone follows its Hours
    /// shown): all day, midnight to midnight; waking, from the morning's wake to the start of the night's core sleep,
    /// out to the hour of anything shown beyond them, and from midnight for anything in the small hours before the day
    /// starts (`dayStart`, minutes). A day the Mac sent no sleep for: all of it.
    static func axis(waking: Bool, on dates: [String], days: [Snapshot.CalendarDay], things: [(String, String)],
                     dayStart: Int) -> Axis {
        guard waking else { return Axis(start: 0, end: 1440) }
        var start = Int.max, end = 0
        for date in dates {
            guard let before = Words.adding(-1, to: date), let morning = days.first(where: { $0.date == before }),
                  let night = days.first(where: { $0.date == date }),
                  let wake = minutes(morning.wake, on: date), let core = minutes(night.core, on: date)
            else { return Axis(start: 0, end: 1440) }
            start = min(start, wake / 60 * 60)
            end = max(end, min(core, 1440))
        }
        for (from, to) in things {
            for date in dates {
                guard let a = minutes(from, on: date), let z = minutes(to, on: date), z > 0, a < 1440, z > a else { continue }
                let lo = max(a, 0), hi = min(z, 1440)
                start = min(start, lo < dayStart ? 0 : lo / 60 * 60)
                end = max(end, (hi + 59) / 60 * 60)
            }
        }
        return Axis(start: max(0, start), end: min(1440, (end + 59) / 60 * 60))
    }

    /// A block's edge, dragged.
    enum Edge { case top, bottom }

    /// A move of `by` minutes kept within the day's hours, as the Mac's column keeps a drag (18 Dec: the paper at
    /// 11–11:30pm dragged an hour later went past midnight, off the day, pinned in the night). The hours only stop a move,
    /// never make one: one already past them (over midnight) stays where it is (23 Dec, the audit: held on its second day
    /// and let go, 10pm–1am went to 12–3am).
    static func clamped(_ by: Int, start: Int, end: Int, axis: Axis) -> Int {
        min(max(by, min(0, axis.start - start)), max(0, axis.end - end))
    }

    /// An edge dragged `by` minutes, kept within the day's hours and a quarter hour from the other edge; touched and not
    /// dragged, where it is (23 Dec, the audit: a touch cut an event at midnight).
    static func clamped(_ by: Int, edge: Edge, start: Int, end: Int, axis: Axis) -> Int {
        switch edge {
        case .top: return min(max(by, min(0, axis.start - start)), max(0, end - 15 - start))
        case .bottom: return max(min(by, max(0, axis.end - end)), min(0, start + 15 - end))
        }
    }

    /// Whether a new time given by hand is one to save, its start and end moved by so many minutes: a length changed is a
    /// quarter hour at least; one moved keeps its own (23 Dec, the audit: a 10-minute event snapped back).
    static func saves(start: Int, end: Int, length: Int) -> Bool { start == end || length >= 15 }

    /// Whether a block's edge falls on this day, to be dragged there: over midnight, its start is on the first day and its
    /// end on the last (23 Dec, the audit).
    static func has(_ edge: Edge, start: Int, end: Int) -> Bool { edge == .top ? start >= 0 : end <= 1440 }

    /// The day chosen, as Place keeps it: today as none, so it follows the clock past midnight (13 Dec, the review: open
    /// overnight, the day shown stayed yesterday; 23 Dec, the audit: chosen in Month or by a glance it still did).
    static func keeping(_ day: String, today: String) -> String? { day == today ? nil : day }

    /// The day chosen, once the clock has gone on: none when it's today by now, or was ahead as it was chosen and has gone by
    /// (24 Dec, the audit: left on tomorrow, two days later the calendar opened on yesterday).
    static func still(_ day: String?, chosenOn: String, today: String) -> String? {
        guard let day, day != today else { return nil }
        return day > chosenOn && day < today ? nil : day
    }

    /// How many of a day's all-day events its row shows, and how many more: three, as the Mac's (WholeDays.tsx), till you
    /// open the rest (24 Dec, the audit: a dozen left the day's hours no room).
    static func allDayRow(_ count: Int, open: Bool) -> (shown: Int, more: Int) { open || count <= 3 ? (count, 0) : (3, count - 3) }

    /// Whether an event's card asks what you'll do in its time: not of one you hid, filtered, or that holds a to-do's time
    /// alone; nor of an all-day one, unless it keeps its day from work (24 Dec, the audit: a birthday's said "Work keeps off
    /// its time", and skipped then gone to, it did, all day), or did till you skipped it (the user's answer that day).
    static func choosable(_ e: Snapshot.Event) -> Bool {
        if e.isAllDay && e.blocksTime != true && e.leftOut != "skipped" { return false }
        return e.leftOut == nil || ["skipped", "through", "free"].contains(e.leftOut ?? "")
    }

    /// Whether its card says only that you're going, or skipping it, with the other: a whole day kept from work isn't one
    /// to work through (as the Mac's card, web/src/plan/BlockPopover.tsx WholeDayChoice).
    static func asksOnlyGoing(_ e: Snapshot.Event) -> Bool { e.isAllDay && e.optional != true && e.holds == nil }

    /// A night's band on a day: the wind-down (from bedtime, "only if due") or the core night, minutes after midnight.
    struct Night: Equatable {
        var start: Int
        var end: Int
        var core: Bool
    }

    /// The nights over `date`, as the Mac draws them (Nights): the night before's and this one's, the wind-down then
    /// the core night, within the hours shown; none on a break that drops your sleep schedule.
    static func nights(on date: String, days: [Snapshot.CalendarDay], axis: Axis) -> [Night] {
        if let today = days.first(where: { $0.date == date }), let away = today.vacation, away.keepSleep != true { return [] }
        let before = Words.adding(-1, to: date)
        let around = days.filter { $0.date == before || $0.date == date }
        func band(_ from: String, _ to: String, core: Bool) -> Night? {
            guard let a = minutes(from, on: date), let z = minutes(to, on: date) else { return nil }
            let lo = max(a, axis.start), hi = min(z, axis.end)
            return hi > lo ? Night(start: lo, end: hi, core: core) : nil
        }
        return (around.compactMap { band($0.bedtime, $0.core, core: false) }
                + around.compactMap { band($0.core, $0.wake, core: true) }).sorted { $0.start < $1.start }
    }

    /// A day's deadlines as the Mac's due row lists them (DueRow.tsx dayDues): late first (due before `now`), then by
    /// when they're due, then by name; the first three shown, and how many more (17 Dec: its deadlines on the phone).
    static func dayDues(_ dues: [Snapshot.Due], on date: String, now: String) -> (shown: [Snapshot.Due], all: [Snapshot.Due], more: Int) {
        let all = dues.filter { $0.due.hasPrefix(date) }.sorted { a, b in
            let (lateA, lateB) = (a.due < now, b.due < now)
            if lateA != lateB { return lateA }
            return a.due != b.due ? a.due < b.due : a.title < b.title
        }
        let shown = Array(all.prefix(3))
        return (shown, all, all.count - shown.count)
    }

    /// When a deadline falls, as the Mac says it: "5pm", or "end of day" for its last minute.
    static func dueAt(_ due: Snapshot.Due, _ words: Words) -> String {
        due.due.hasSuffix("T23:59") ? "end of day" : words.clockTime(due.due)
    }

    /// Minutes from `date`'s midnight to `local`: the calendar's day, as the Mac draws it (17 Dec).
    static func minutes(_ local: String, on date: String) -> Int? {
        Words.minutes(from: "\(date)T00:00", to: local)
    }

    /// The day's blocks laid out as a calendar lays out events: side by side where they overlap, each cluster of
    /// overlapping blocks sharing the width, each block in the first column free and widened over the columns to its
    /// right that are free for its whole time (11 Dec: "some things are squished"); clipped to the day.
    static func layout(_ blocks: [Snapshot.Block], on date: String) -> [Placed] {
        let spans = blocks.compactMap { b -> (block: Snapshot.Block, top: Int, end: Int)? in
            guard let a = minutes(b.start, on: date),
                  let z = minutes(b.end, on: date), z > 0, a < 1440 else { return nil }
            return (b, max(0, a), min(1440, max(z, a + 1)))
        }.sorted { ($0.top, $0.end, $0.block.key) < ($1.top, $1.end, $1.block.key) }
        var out: [Placed] = []
        var cluster: [(block: Snapshot.Block, top: Int, end: Int, column: Int)] = []
        var clusterEnd = Int.min
        func flush() {
            let columns = (cluster.map(\.column).max() ?? -1) + 1
            out += cluster.map { one in
                var span = 1
                while one.column + span < columns, !cluster.contains(where: {
                    $0.column == one.column + span && $0.top < one.end && one.top < $0.end
                }) { span += 1 }
                return Placed(block: one.block, top: one.top, length: one.end - one.top, column: one.column,
                              columns: columns, span: span)
            }
            cluster = []
        }
        for span in spans {
            if span.top >= clusterEnd {
                flush()
                clusterEnd = span.end
            } else {
                clusterEnd = max(clusterEnd, span.end)
            }
            var column = 0
            while cluster.contains(where: { $0.column == column && $0.end > span.top }) { column += 1 }
            cluster.append((span.block, span.top, span.end, column))
        }
        flush()
        return out
    }

    /// What's on now, as the Mac's Now bar says it (web/src/now/Dock.tsx): the timer, else the block at this time
    /// (work before an event it's over), else free time until the next block today.
    enum Now: Equatable {
        case timing(itemId: Int, title: String, since: String?, block: Snapshot.Block?)
        case on(Snapshot.Block)
        case free(next: Snapshot.Block?)
    }

    /// Whether the Now bar says the break instead (the Mac's Dock nowRow, 17 Dec): a break day has no planned times,
    /// so only what you're timing or an event you're in has a row of its own.
    static func breakRow(_ s: Snapshot, _ state: Now, today: String) -> Bool {
        guard s.breakOn(today) != nil else { return false }
        switch state {
        case .timing: return false
        case .on(let block): return !block.isFixed
        case .free: return true
        }
    }

    /// The shown days whose break band is drawn under the date (Calendar.swift BreakBand): each break day, but today
    /// only while the Now bar isn't showing its list (20 Dec, the user: "two places to click todays list. that's pretty
    /// clutterful. just keep the bottom one"). Timing something or in an event, the bar has its own row, so the band is
    /// today's way in; another day's list is only ever its band.
    static func bandDays(_ s: Snapshot, _ days: [String], _ state: Now, today: String) -> [String] {
        days.filter { s.breakOn($0) != nil && !($0 == today && breakRow(s, state, today: today)) }
    }

    static func now(_ s: Snapshot, at local: String) -> Now {
        let today = s.day(Words.calendarDay(local)).filter { $0.held != "off" }  // on your calendar, crossed out: not on
        let at = today.filter { $0.start <= local && local < $0.end }
        if let timer = s.timer, let item = timer.itemId {
            return .timing(itemId: item, title: timer.title ?? "", since: timer.started,
                           block: at.first { $0.itemId == item })
        }
        // then an event that takes your time, though it began later, before one that doesn't; which is never what's next
        // (24 Dec, the user's answer: as the Mac's Now bar has it, commands/queries.py now)
        if let block = at.first(where: { !$0.isFixed }) ?? at.first(where: { $0.open != true }) ?? at.first {
            return .on(block.isFixed ? block : whole(block, in: s))
        }
        let next = today.first { $0.start > local && $0.open != true }
        return .free(next: s.busyUnnamed(after: local, before: next?.start) ?? next)
    }

    /// Work under way, from when it began: the Mac's plan cuts it at the last quarter hour, for its calendar to say what
    /// became of the part gone by (24 Dec, the audit: planned 9 to 11, at 9:50 the Now sheet said "9:45–11am, 5m gone").
    private static func whole(_ block: Snapshot.Block, in s: Snapshot) -> Snapshot.Block {
        var whole = block
        while let before = s.plan.blocks.first(where: { $0.itemId == whole.itemId && $0.end == whole.start && $0.start < whole.start }) {
            whole.start = before.start
        }
        return whole
    }

    /// The line along the Mac's Now bar (web/src/now/lineShare.ts; 11 Dec, the user: "the red dot that fill on the
    /// app should match the bar in the mac app. idk what it means now"): for work, how much of it is done, with what
    /// the timer has run; in an event, how much of it has gone. `share` 0–1, as the Mac rounds it; its words; `muted`:
    /// an event's, drawn gray.
    struct Line: Equatable {
        var share: Double
        var words: String
        var muted = false
    }

    /// What the ring fills with, as the Mac's Now bar's line: for work, how much of it is done, with what the timer has
    /// run; in an event, how much of it has gone; free time, nothing (the Now bar and its sheet both draw it). `ran`: the
    /// timer's whole minutes, counted from its second (Timed.ranMin; 24 Dec, the audit: a minute ahead of the sheet's).
    static func line(_ s: Snapshot, _ state: Now, at now: String, ran: Int? = nil) -> Line {
        switch state {
        case .timing(let itemId, _, let since, _):
            return taskLine(s.todos.first { $0.id == itemId }, runningMin: ran ?? since.flatMap { Words.minutes(from: $0, to: now) } ?? 0)
        case .on(let block):
            return block.isFixed ? eventLine(block, at: now) : taskLine(s.todos.first { $0.id == block.itemId })
        case .free:
            return Line(share: 0, words: "")
        }
    }

    static func taskLine(_ todo: Snapshot.Todo?, runningMin: Int = 0) -> Line {
        guard let todo else { return Line(share: 0, words: "") }
        if todo.amount == "open" { return Line(share: 0, words: "Fills free time: no length to fill") }
        let total = (todo.doneMin ?? 0) + (todo.remainingMin ?? 0)
        guard total > 0 else { return Line(share: 0, words: "No length yet") }
        if todo.fridays {  // its length grows with the work; what you said is done is how full it is (24 Dec, change 7)
            let now = todo.underWay(max(0, runningMin)), left = now.remainingMin ?? 0, done = now.doneMin ?? 0
            if done > 0 {
                let part = (now.share ?? Double(done) / Double(max(1, done + left)))
                let pct = min(100, (part * 100).rounded(.toNearestOrAwayFromZero))
                return Line(share: pct / 100, words: now.share == nil ? "\(Words.dur(done)) of \(Words.dur(done + left)) done"
                                : "\(Int(pct))% done, about \(Words.dur(left)) left")
            }
        }
        let done = (todo.doneMin ?? 0) + max(0, runningMin)
        let pct = min(100, (Double(done) / Double(total) * 100).rounded(.toNearestOrAwayFromZero))
        return Line(share: pct / 100, words: "\(Words.dur(done)) of \(Words.dur(total)) done")
    }

    static func eventLine(_ block: Snapshot.Block, at local: String) -> Line {
        let length = max(1, Words.minutes(from: block.start, to: block.end) ?? 1)
        let gone = max(0, min(length, Words.minutes(from: block.start, to: local) ?? 0))
        return Line(share: (Double(gone) / Double(length) * 100).rounded(.toNearestOrAwayFromZero) / 100,
                    words: "\(Words.dur(gone)) of \(Words.dur(length)) gone", muted: true)
    }

    /// How much of a block's time has gone by at `local`: 0 before it starts, 1 once it's over.
    static func progress(_ block: Snapshot.Block, at local: String) -> Double {
        guard let length = Words.minutes(from: block.start, to: block.end), length > 0,
              let gone = Words.minutes(from: block.start, to: local) else { return 0 }
        return min(1, max(0, Double(gone) / Double(length)))
    }

    /// What the card says it is, in the Mac's words (web/src/plan/BlockPopover.tsx KIND).
    static let cardKinds = ["planned": "Planned · Friday decides", "preferred": "Pinned here · resists moving",
                        "locked": "Locked · won’t move", "tentative": "Tentative · could fit here", "fixed": "Fixed time",
                        "timed": "Timed · when you worked on it", "missed": "Missed · Friday planned it again",
                        "counted": "Past · counted as done", "meal": "Eaten", "running": "Timing now"]
    static let firm = ["hard": "Hard deadline", "soft": "Soft deadline", "none": "No deadline"]

    /// As the Mac's card sorts a block: an event, a sitting you timed, one missed or counted done, what you're timing
    /// or eating, else how it's pinned (locked, pinned here, tentative, or Friday's to decide).
    static func cardKind(of b: Snapshot.Block) -> String {
        if b.isFixed { return "fixed" }
        if b.look == "sitting" { return "timed" }
        if b.look == "meal" || b.look == "eating" { return "meal" }
        if b.look == "running" { return "running" }
        if b.state == "missed" { return "missed" }
        if b.state == "done" { return "counted" }
        if b.pinned == "locked" { return "locked" }
        if b.pinned == "preferred" { return "preferred" }
        return b.tentative == true ? "tentative" : "planned"
    }

    /// What an open card is of: what you were timing, once it's `timed` no more, is paused (24 Dec, the audit: its card,
    /// open since, went on saying "Timing now" over Resume, and hid Delete).
    static func cardKind(of b: Snapshot.Block, timed: Bool) -> String {
        let kind = cardKind(of: b)
        return kind == "running" && !timed ? "paused" : kind
    }

    /// The card's line for its kind; how it was planned, or that it's paused, no more once its to-do is done (24 Dec, the
    /// audit: "Planned · Friday decides" beside "Done").
    static func cardWords(_ kind: String, done: Bool) -> String? {
        if done && (pinnable(kind) || kind == "paused") { return nil }
        return kind == "paused" ? "Paused" : cardKinds[kind]
    }

    /// Whether a block of this kind can be pinned, locked or planned loosely: work still ahead, never what's happened or
    /// is being timed now (23 Dec, the audit: a running timer's card offered all three, and they did nothing).
    static func pinnable(_ kind: String) -> Bool { ["planned", "preferred", "locked", "tentative"].contains(kind) }

    // MARK: - To-do

    /// To-do's sections, as the Mac's To-do page names them grouped by when (web/src/lib/todo.ts SECTIONS).
    static let sections = ["Today", "This week", "Later", "Someday", "Ongoing", "Waiting on"]

    /// A to-do's section (web/src/lib/todo.ts sectionOf): waiting on something, ongoing, else by its next block or
    /// the day it's due (`words`' own): today, within the week, later, or someday without either.
    static func section(of todo: Snapshot.Todo, next: String?, today: String, words: Words = Words()) -> String {
        if !(todo.waitingOn ?? []).isEmpty { return "Waiting on" }
        if todo.amount == "open" { return "Ongoing" }
        guard let day = next.map({ String($0.prefix(10)) }) ?? todo.due.map(words.dueDay) else { return "Someday" }
        if day <= today { return "Today" }
        return day < (Words.adding(7, to: today) ?? today) ? "This week" : "Later"
    }

    /// Whether a to-do is one a search finds: every word typed in its title or its kind, case and accents aside.
    static func matches(_ todo: Snapshot.Todo, _ query: String) -> Bool {
        let words = query.split(whereSeparator: \.isWhitespace)
        let haystack = "\(todo.title) \(todo.preset ?? "")"
        return words.allSatisfy { haystack.range(of: $0, options: [.caseInsensitive, .diacriticInsensitive]) != nil }
    }
}

extension Snapshot {
    /// Each item's next block's start.
    var nextBlocks: [Int: String] {
        var next: [Int: String] = [:]
        for block in plan.blocks where next[block.itemId].map({ block.start < $0 }) ?? true {
            next[block.itemId] = block.start
        }
        return next
    }
}

/// A new event, as the Mac's new-event pane has it (web/src/shell/EventPane.tsx): its title, where, all day or its
/// times, how it repeats, notes. Times are local to the Mac's zone.
struct EventDraft: Equatable {
    var title = ""
    var location = ""
    var notes = ""
    var allDay = false
    var start: String
    var end: String
    var every = ""  // a repeat's rule, as the Mac's choices give it ("rrule:FREQ=DAILY"); "" doesn't repeat
    var calendar: String? = nil  // its calendar's id, "" only Friday; none: where new events go (Settings on the Mac)
    var alert: Int? = 10  // minutes before it starts, none for no alert; a new one's 10 (21 Dec, as the Mac's)

    /// A new event's alert: 10 minutes before; an all-day one, the day before at 9am (web/src/shell/alerts.ts).
    static func firstAlert(allDay: Bool) -> Int { allDay ? 15 * 60 : 10 }

    /// The Alert row's choices, as Calendar's: none, at its start, minutes to a week before (an all-day one's at 9am
    /// some days before); and the one it has, if its calendar gave it another.
    static func alertChoices(_ current: Int?, allDay: Bool) -> [Int?] {
        let usual: [Int?] = allDay ? [nil, 900, 2340, 3780, 9540] : [nil, 0, 5, 10, 15, 30, 60, 120, 1440, 2880, 10080]
        guard let current, !usual.contains(current) else { return usual }
        return [nil] + (usual.compactMap { $0 } + [current]).sorted().map { Optional($0) }
    }

    /// An event as it is, to change: its title, place, notes, times, calendar.
    static func of(_ e: Snapshot.Event, in s: Snapshot) -> EventDraft {
        var d = EventDraft(title: e.title, location: e.location ?? "", notes: e.notes ?? "", allDay: e.isAllDay,
                           start: e.start ?? "", end: e.end ?? "")
        d.calendar = s.calendarTargets?.first { $0.name == e.calendar }?.id ?? ""
        d.alert = e.alertMin
        return d
    }

    /// A new event at a time held on the calendar: an hour from there.
    static func at(_ start: String) -> EventDraft {
        EventDraft(start: start, end: Repeat.later(start, by: 60))
    }

    /// A new event on `day`: at the next hour when that's today (after 11pm, midnight: 24 Dec, the audit, it began at 11),
    /// else 9am; an hour long.
    static func on(_ day: String, now: String) -> EventDraft {
        let start = day == Words.calendarDay(now) ? Words.shifted("\(now.prefix(13)):00", by: 60) : "\(day)T09:00"
        return EventDraft(start: start, end: Words.shifted(start, by: 60))
    }

    var day: String { String(start.prefix(10)) }

    /// All day switched on, or off again, as the Mac's pane (web/src/shell/eventDraft.ts withAllDay): on, its day, or for one
    /// of a day or more, to the last it's on; off, back to the time it had, on the day it's on now; one that never had a
    /// time, 9am on its first day to 10am on its last (24 Dec, the audit: a look at it made a 2pm event one at nine, and a weekend away its Friday).
    mutating func setAllDay(_ on: Bool) {
        // as the Mac's pane: the other kind's first one, or one on the day itself, which would come hours after a timed
        // event's start (24 Dec, the audit)
        if alert == EventDraft.firstAlert(allDay: !on) || (!on && (alert ?? 0) < 0) { alert = EventDraft.firstAlert(allDay: on) }
        allDay = on
        // one that ends at midnight ends the day before
        let long = Words.minutes(from: start, to: end) ?? 0 >= 1440
        let last = long ? String(Words.shifted(end, by: -1).prefix(10)) : day
        if on {
            timed = Times(start: start, end: end)
            (start, end) = ("\(day)T00:00", "\(Words.adding(1, to: last) ?? last)T00:00")
        } else if let timed {
            start = "\(day)T\(timed.start.suffix(5))"
            end = Words.shifted(start, by: Words.minutes(from: timed.start, to: timed.end) ?? 60)
        } else {
            (start, end) = ("\(day)T09:00", "\(last)T10:00")
        }
    }

    struct Times: Equatable { let start, end: String }
    private(set) var timed: Times? = nil  // its times before All-day went on

    /// Starts moved: ends with it, keeping the length (as Calendar does); a repeat goes to the new day, as the Mac's pane
    /// moves it (23 Dec, the audit: "Every week on Wednesday" moved to a Thursday still repeated on Wednesdays).
    mutating func move(to newStart: String) {
        let length = Words.minutes(from: start, to: end) ?? 60
        let row = repeatChoices.firstIndex { $0.value == every }
        start = newStart
        end = Words.shifted(newStart, by: max(length, allDay ? 1440 : 15))
        if let row { every = repeatChoices[row].value }
    }

    /// Why its times can't be saved, said under them (24 Dec, the audit: Add only went gray); all day, the day in Ends is the
    /// one before its midnight.
    var wrongTimes: String? {
        if end > start { return nil }
        return end == start && !allDay ? "It ends as it starts." : "It ends before it starts."
    }

    var valid: Bool { !title.trimmingCharacters(in: .whitespaces).isEmpty && end > start }

    /// What `add` is sent: an event at its time; all day, one that keeps no time from work (as the pane sends it).
    var input: [String: Any]? {
        guard valid else { return nil }
        var out: [String: Any] = ["title": title.trimmingCharacters(in: .whitespaces), "when": "fixed", "start": start,
                                  "end": end, "blocks_time": !allDay]
        let place = location.trimmingCharacters(in: .whitespaces)
        if !place.isEmpty { out["location"] = place }
        if !notes.isEmpty { out["notes"] = notes }
        if !every.isEmpty { out["every"] = every }
        if let calendar { out["calendar"] = calendar }
        return out
    }

    /// The Mac's repeat choices for an event on this day (web/src/shell/repeats.ts repeatChoices), in its words.
    var repeatChoices: [(value: String, label: String)] {
        let names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        let rrule = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
        let weekday = ["Sun": 6, "Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5][Words.weekday(day)] ?? 0
        let date = Words.ymd(day)?.day ?? 1
        let tail = (11...13).contains(date % 100) ? "th" : ["th", "st", "nd", "rd"].indices.contains(date % 10)
            ? ["th", "st", "nd", "rd"][date % 10] : "th"
        return [
            ("", "Doesn't repeat"),
            ("rrule:FREQ=DAILY", "Every day"),
            ("rrule:FREQ=WEEKLY;BYDAY=\(rrule[weekday])", "Every week on \(names[weekday])"),
            ("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=\(rrule[weekday])", "Every other \(names[weekday])"),
            ("rrule:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "Every weekday (Mon–Fri)"),
            ("rrule:FREQ=MONTHLY;BYMONTHDAY=\(date)", "Every month on the \(date)\(tail)"),
        ]
    }
}

extension FridayCountdown {
    /// How much of Friday's ring is drawn: never quite nothing (Saturday still shows where it starts), never quite
    /// closed until Friday, as the Mac's icon draws it.
    var ringLevel: Double { isFriday ? 1 : min(max(progress, 0.02), 0.995) }
}
