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
struct Glance: Equatable {
    enum Kind: Equatable { case timing, on, next, breakDay, nothing }
    /// One of the next three: when, what, and its paint (its tag and kind; an event's own).
    struct Later: Equatable, Codable, Hashable {
        let at: String
        let title: String
        let area: String?
        let preset: String?
        let isEvent: Bool
    }

    var kind: Kind = .nothing
    var itemId: Int? = nil
    var title: String = ""
    var area: String? = nil
    var preset: String? = nil
    var isEvent: Bool = false
    /// What's on: when it ends; what's next: when it starts (local, as the snapshot says times).
    var at: String? = nil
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

    /// How far along the estimate at `moment`: 0 to 1, and past it above 1; nil with no estimate.
    func fraction(at moment: Date) -> Double? {
        guard let from = ringFrom, let to = ringTo, to > from else { return nil }
        return max(0, moment.timeIntervalSince(from) / to.timeIntervalSince(from))
    }

    static func of(_ s: Snapshot, at moment: Date) -> Glance {
        let now = Words.localNow(s.timezone, at: moment)
        let timed = s.timed(at: moment)
        if let t = timed.last, let sitting = Words.date(t.started, in: s.timezone) {
            let before = TimeInterval(max(0, t.doneMin - t.ranMin) * 60)  // done before this sitting
            let empty = sitting.addingTimeInterval(-before)
            return Glance(kind: .timing, itemId: t.itemId, title: t.title, area: t.area, preset: t.preset,
                          sittingFrom: sitting, ringFrom: empty,
                          ringTo: t.lengthMin.map { empty.addingTimeInterval(TimeInterval($0 * 60)) },
                          more: timed.count - 1, then: upcoming(s, after: now, besides: Set(timed.map(\.itemId))))
        }
        if case .on(let block) = Day.now(s, at: now) {
            return Glance(kind: .on, itemId: block.isFixed ? nil : block.itemId, title: block.title, area: block.area,
                          preset: block.preset, isEvent: block.isFixed, at: block.end,
                          then: upcoming(s, after: now, besides: [block.itemId]))
        }
        if let day = s.breakDays?.first(where: { $0.date == Words.calendarDay(now) }), let v = day.vacation {
            return Glance(kind: .breakDay, title: v.name, then: upcoming(s, after: now, besides: []), line: Lists.breakToday(day))
        }
        let ahead = upcoming(s, after: now, besides: [], count: 4)
        guard let next = ahead.first else { return Glance() }
        let block = s.nextAfter(now, besides: [])
        return Glance(kind: .next, itemId: block.flatMap { $0.isFixed ? nil : $0.itemId }, title: next.title,
                      area: next.area, preset: next.preset, isEvent: next.isEvent, at: next.at, then: Array(ahead.dropFirst()))
    }

    /// The plan's next after `now` (its blocks and timed events, as `nextAfter` reads them), soonest first, without
    /// what's being timed.
    static func upcoming(_ s: Snapshot, after now: String, besides: Set<Int>, count: Int = 3) -> [Later] {
        let events: [Snapshot.Block] = s.plan.fixed.filter { !$0.isAllDay }.compactMap(Snapshot.block(of:))
        let ahead: [Snapshot.Block] = (s.plan.blocks + events).filter { block in
            block.start > now && !besides.contains(block.itemId) && block.look != "running"
        }
        let soonest = ahead.sorted { $0.start < $1.start }.prefix(count)
        return soonest.map { Later(at: $0.start, title: $0.title, area: $0.area, preset: $0.preset, isEvent: $0.isFixed) }
    }

    /// Friday's theme, as Settings → Appearance says it: dark, light, or the phone's own (nil). Every glance wears it,
    /// as the app does (20 Dec, the user: "correspond with the color settings chosen in friday").
    static func dark(_ s: Snapshot) -> Bool? { s.look.flatMap { Ink.dark($0.theme) } }
}
