import Foundation

/// What a glance away from Friday's window shows: the Lock Screen's live timer, the Dynamic Island, and the Home and
/// Lock Screen widgets (20 Dec, approved: UI/goals-4-2/index.html, "one ring, wherever you glance"). Worked out once
/// from the snapshot here, so the app, its widgets and its tests read the same thing.
///
/// What it is, in order: what you're timing (the newest of up to three, "+1" or "+2" for the rest); else what's on now
/// and until when; else on a break day its list ("1 thing to do today", the Now bar's words); else what's next and
/// when; else nothing. With the next three after it, as the medium widget lists them.
///
/// The ring is how far along your estimate you are, the same everywhere: from when it would have been empty (this
/// sitting's start less what was done before it) to when the estimate runs out. Past it, it goes on (above 1), and the
/// glance draws the extra in red.
struct Glance: Codable, Equatable {
    enum Kind: String, Codable, Equatable { case timing, on, next, breakDay, nothing }
    /// One of the next three: when, what, and its paint (its tag and kind; an event's own).
    struct Later: Equatable, Codable, Hashable {
        let at: String
        let title: String
        let area: String?
        let preset: String?
        let isEvent: Bool
        var shade: Shade = .ink
    }

    var kind: Kind = .nothing
    var itemId: Int? = nil
    var title: String = ""
    var area: String? = nil
    var preset: String? = nil
    var isEvent: Bool = false
    /// Its paint: its tag's or kind's, an event's own (Snapshot.shade).
    var shade: Shade = .ink
    /// What's on: when it ends; what's next: when it starts (local, as the snapshot says times).
    var at: String? = nil
    /// That moment, in Friday's timezone (a widget doesn't know it): for "in 1h 21m".
    var atDate: Date? = nil
    /// Timing: when this sitting began (the count runs from it).
    var sittingFrom: Date? = nil
    /// Timing: when the ring was empty, and when it closes (nil: no length to fill, so no ring).
    var ringFrom: Date? = nil
    var ringTo: Date? = nil
    /// Timing: the other timers running.
    var more: Int = 0
    var then: [Later] = []
    /// A break day's: what's left on its list.
    var line: String? = nil
    /// Friday's Clock setting, which its times are said by (nil: one left before 23 Dec).
    var clock: String? = nil
    var words: Words { Words(clock: clock ?? "12h") }
    /// The day it was worked out for, in Friday's timezone (nil: one left before 23 Dec): what's next on another day says
    /// its day (23 Dec, the user: Monday's 9am event said only "9am" on a Friday night), as Linux's menu does.
    var today: String? = nil
    func day(_ local: String) -> String? { Words.otherDay(local, today: today) }
    func when(_ local: String) -> String { words.at(local, today: today) }

    /// How far along the estimate at `moment`: 0 to 1, and past it above 1; nil with no estimate.
    func fraction(at moment: Date) -> Double? { Glance.share(from: ringFrom, to: ringTo, at: moment) }

    /// What a widget says before Friday has left it a plan (23 Dec, the audit: "Your next block", the gallery's made-up
    /// one, as if it were yours).
    static let noPlan = Glance(kind: .nothing, title: "Open Friday to see your day")
    /// Nothing on and nothing next, in words.
    var nothingWords: String { title.isEmpty ? "Nothing planned" : title }

    /// How the ring is drawn at `date`: running by itself toward `to`, or as far round as it is then, past it above 1. By
    /// that date and never the clock's: iOS draws a widget's moments ahead (23 Dec, the audit: those past the estimate,
    /// drawn before it, were full rings with no red).
    enum Ring: Equatable { case running, still(Double?) }
    static func ring(from: Date?, to: Date?, at date: Date, past: Bool = false) -> Ring {
        guard let from, let to, to > from else { return .still(nil) }
        return !past && date < to ? .running : .still(share(from: from, to: to, at: date))
    }

    static func share(from: Date?, to: Date?, at date: Date) -> Double? {
        guard let from, let to, to > from else { return nil }
        return max(0, date.timeIntervalSince(from) / to.timeIntervalSince(from))
    }

    static func of(_ s: Snapshot, at moment: Date) -> Glance {
        var glance = shown(s, at: moment)
        glance.clock = s.clock
        glance.today = Words.calendarDay(Words.localNow(s.timezone, at: moment))
        return glance
    }

    private static func shown(_ s: Snapshot, at moment: Date) -> Glance {
        let now = Words.localNow(s.timezone, at: moment)
        let timed = s.timed(at: moment)
        if let t = timed.last, let sitting = t.since {
            let before = TimeInterval(max(0, t.doneMin - t.ranMin) * 60)  // done before this sitting
            let empty = sitting.addingTimeInterval(-before)
            return Glance(kind: .timing, itemId: t.itemId, title: t.title, area: t.area, preset: t.preset,
                          shade: s.shade(area: t.area, preset: t.preset), sittingFrom: sitting, ringFrom: empty,
                          ringTo: t.lengthMin.map { empty.addingTimeInterval(TimeInterval($0 * 60)) },
                          more: timed.count - 1, then: upcoming(s, after: now, besides: Set(timed.map(\.itemId))))
        }
        if case .on(let block) = Day.now(s, at: now) {
            return Glance(kind: .on, itemId: block.isFixed ? nil : block.itemId, title: block.title, area: block.area,
                          preset: block.preset, isEvent: block.isFixed, shade: s.shade(of: block), at: block.end,
                          atDate: Words.date(block.end, in: s.timezone),
                          then: upcoming(s, after: now, besides: []))  // the same task's next too, as the Mac's (24 Dec, the audit)
        }
        if let day = s.breakDays?.first(where: { $0.date == s.words.planningDay(now) }), let v = day.vacation {
            return Glance(kind: .breakDay, title: v.name, then: upcoming(s, after: now, besides: []), line: Lists.breakToday(day))
        }
        let ahead = upcoming(s, after: now, besides: [], count: 4)
        if let busy = s.busyUnnamed(after: now, before: ahead.first?.at) {
            return Glance(kind: .next, title: busy.title, isEvent: true, shade: s.shade(of: busy), at: busy.start,
                          atDate: Words.date(busy.start, in: s.timezone), then: Array(ahead.prefix(3)))
        }
        guard let next = ahead.first else { return Glance() }
        let block = s.nextAfter(now, besides: [])
        return Glance(kind: .next, itemId: block.flatMap { $0.isFixed ? nil : $0.itemId }, title: next.title,
                      area: next.area, preset: next.preset, isEvent: next.isEvent, shade: next.shade, at: next.at,
                      atDate: Words.date(next.at, in: s.timezone),
                      then: Array(ahead.dropFirst()))
    }

    /// The plan's next after `now` (its blocks and timed events, as `nextAfter` reads them), soonest first, without
    /// what's being timed.
    static func upcoming(_ s: Snapshot, after now: String, besides: Set<Int>, count: Int = 3) -> [Later] {
        s.ahead(of: now, besides: besides).prefix(count).map { block in
            Later(at: block.start, title: block.title, area: block.area, preset: block.preset, isEvent: block.isFixed,
                  shade: s.shade(of: block))
        }
    }

    /// Friday's theme, as Settings → Appearance says it: dark, light, or the phone's own (nil). Every glance wears it,
    /// as the app does (20 Dec, the user: "correspond with the color settings chosen in friday").
    static func dark(_ s: Snapshot) -> Bool? { s.look.flatMap { Ink.dark($0.theme) } }
}

/// Where a glance's tap goes in the app (20 Dec): friday://now, the Now sheet; friday://day/<date>, that day's calendar;
/// friday://today, or a day that isn't one, today's.
enum GlanceLink: Equatable {
    case now, today, day(String)

    init?(_ url: URL) {
        guard url.scheme == "friday" else { return nil }
        switch url.host() {
        case "now": self = .now
        case "day" where Words.adding(0, to: url.lastPathComponent) == url.lastPathComponent: self = .day(url.lastPathComponent)
        default: self = .today
        }
    }
}

/// What the Lock Screen's live timer carries (20 Dec): what's timed and its paint, the count's and the ring's moments,
/// how many more, what's next, and Friday's Appearance to wear. Plain values: the live timer's view has no snapshot.
struct TimerState: Codable, Hashable {
    var itemId: Int = 0
    var title: String = ""
    var shade: Shade = .ink
    var sittingFrom: Date = .distantPast
    var ringFrom: Date? = nil
    var ringTo: Date? = nil
    var more: Int = 0
    var nextTitle: String? = nil
    var nextAt: String? = nil
    /// Friday's Appearance, worn as the app wears it: theme, accent, heading face (20 Dec, the user).
    var look: Snapshot.LookOut = .standard
    var clock: String? = nil  // and its Clock setting
    var words: Words { Words(clock: clock ?? "12h") }
    var today: String? = nil  // its day, as Glance's
    /// What's after it: "Call the bank at 11am", or "Talk, Thu 10am" on another day.
    var next: String? {
        guard let nextTitle, let nextAt else { return nil }
        return "\(nextTitle)\(Words.otherDay(nextAt, today: today) == nil ? " at" : ",") \(words.at(nextAt, today: today))"
    }

    static func of(_ s: Snapshot, at moment: Date) -> TimerState? {
        let g = Glance.of(s, at: moment)
        guard g.kind == .timing, let id = g.itemId, let sitting = g.sittingFrom else { return nil }
        return TimerState(itemId: id, title: g.title, shade: g.shade, sittingFrom: sitting, ringFrom: g.ringFrom,
                          ringTo: g.ringTo, more: g.more, nextTitle: g.then.first?.title, nextAt: g.then.first?.at,
                          look: s.look ?? .standard, clock: s.clock, today: g.today)
    }
}

/// The widgets' timeline (20 Dec): what they show now and at each moment it changes, worked out by the app from what
/// it shows, so a widget is right without waking it.
struct GlanceFeed: Codable, Equatable {
    struct Entry: Codable, Equatable {
        var date: Date
        var glance: Glance
    }

    var look: Snapshot.LookOut = .standard
    var entries: [Entry] = []

    /// What a widget draws from `now`: what's showing now (the last moment before it), then a day of what's after, and
    /// when to ask for more: at the last of those, an hour away at least. 23 Dec, the last audit: with nothing ahead it
    /// asked again at once, over and over, and iOS stops answering a widget that asks too often.
    func timeline(from now: Date) -> (entries: [Entry], again: Date) {
        let day = now.addingTimeInterval(24 * 3600)
        let before = entries.last { $0.date <= now }
        let shown = (before.map { [Entry(date: now, glance: $0.glance)] } ?? [])
            + entries.filter { $0.date > now && $0.date < day }
        let more = entries.contains { $0.date >= day } ? day.addingTimeInterval(-3600) : shown.last?.date ?? now
        return (shown, max(more, now.addingTimeInterval(3600)))
    }

    /// Whether a widget draws anything else from this than from the one it was left `last`, from now on: only then is iOS
    /// asked to draw it again, which it allows a few dozen times a day (24 Dec, the audit: the Mac's plan, unchanged, comes
    /// every ten minutes, and each time spent one; the Mac's widgets had this since 23 Dec, GlanceWriter).
    func redraws(_ last: GlanceFeed?, at now: Date) -> Bool {
        guard let last else { return true }
        return look != last.look || timeline(from: now).entries != last.timeline(from: now).entries
    }

    /// Now, each start and end of what's planned within `hours` (the snapshot's whole week, so a widget is right with the
    /// Mac out of reach: 23 Dec, the last audit, it kept showing what was on 12 hours in), and when a timer's estimate
    /// runs out, then every 15 minutes past it for two hours, as its ring goes on into red; and each midnight before the
    /// last of those, when "Thu 10am" becomes "10am".
    static func make(_ s: Snapshot, from moment: Date, hours: Double = 7 * 24) -> GlanceFeed {
        let until = moment.addingTimeInterval(hours * 3600)
        var moments: Set<Date> = [moment]
        for block in s.plan.blocks + s.eventsOn + s.hiddenBusy {
            for local in [block.start, block.end] {
                if let date = Words.date(local, in: s.timezone), date > moment, date <= until { moments.insert(date) }
            }
        }
        if let runsOut = Glance.of(s, at: moment).ringTo {
            for step in 0...8 {
                let date = runsOut.addingTimeInterval(TimeInterval(step * 15 * 60))
                if date > moment, date <= until { moments.insert(date) }
            }
        }
        let last = moments.max() ?? moment, today = Words.calendarDay(Words.localNow(s.timezone, at: moment))
        for ahead in 1...max(1, Int(hours / 24) + 1) {
            if let day = Words.adding(ahead, to: today), let midnight = Words.date("\(day)T00:00", in: s.timezone), midnight < last {
                moments.insert(midnight)
            }
        }
        return GlanceFeed(look: s.look ?? .standard, entries: moments.sorted().map { Entry(date: $0, glance: Glance.of(s, at: $0)) })
    }
}

/// What to do with the live timer, given the one running and the one wanted (20 Dec): iOS lets an app start one only
/// while it's open, so a timer started on the Mac shows when you next open Friday on the phone; one running is kept
/// as what's timed changes, and ended when nothing is.
enum LiveTimerStep: Equatable {
    case none, start(TimerState), update(TimerState), end

    static func of(running: TimerState?, wanted: TimerState?, open: Bool) -> LiveTimerStep {
        switch (running, wanted) {
        case (nil, nil): return .none
        case (.some, nil): return .end
        case (nil, .some(let want)): return open ? .start(want) : .none
        case (.some(let have), .some(let want)): return have == want ? .none : .update(want)
        }
    }
}
