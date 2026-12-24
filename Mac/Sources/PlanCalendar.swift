import EventKit
import Foundation

/// Your plan as a "Friday" calendar on this Mac, in iCloud when you have it, so your iPhone shows it (C113; the
/// server's side is commands/mac_plan.py). Each of the plan's blocks is an event that knows its block by its URL
/// ("friday-block:<key>/<mac>"), so a block moved is its event moved, one gone is its event gone, and nothing else in
/// the calendar is touched. Friday made the calendar, so switched off it removes it; and it's left out of what the Mac
/// app sends Friday (`mac_sync`), so the plan never comes back as busy time.
///
/// There's one such calendar, wherever its account goes (24 Dec, the audit: with iCloud signed out for a while a
/// second was made in the next account, and the one in iCloud, your iPhone's, kept the old plan for good). While its
/// account isn't on this Mac, the plan waits for it. Back, iCloud may give the calendar another id: it's known by the
/// blocks in it then, which say whose they are, so another Mac's "Friday" calendar in the same iCloud is never taken,
/// nor one of your own.
enum PlanCalendar {
    static let defaultsKey = "fridayPlanCalendar"
    static let accountKey = "fridayPlanCalendarAccount"  // the account it was made in
    static let accountNameKey = "fridayPlanCalendarAccountName"  // and its name: signed in again, it has another id
    static let elsewhereKey = "fridayPlanCalendarElsewhere"  // you switched it off with that account away: wait no more
    static let scheme = "friday-block:"

    /// The calendar Friday made, while it's still there.
    static var identifier: String? { UserDefaults.standard.string(forKey: defaultsKey) }

    static func existing(in store: EKEventStore) -> EKCalendar? {
        identifier.flatMap { store.calendar(withIdentifier: $0) }
    }

    /// A block's URL on its event: which block it is, and which Mac's plan it's of.
    static func link(_ key: String, mac: String) -> String { "\(scheme)\(key)/\(mac)" }

    /// The block a URL is of; its Mac nil from before they said. nil: any other URL.
    static func block(_ link: String?) -> (key: String, mac: String?)? {
        guard let link, link.hasPrefix(scheme) else { return nil }
        let parts = link.dropFirst(scheme.count).split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false)
        return (String(parts[0]), parts.count > 1 ? String(parts[1]) : nil)
    }

    /// Where the plan goes at a round.
    enum Home: Equatable { case keep(String), wait, make }

    /// The calendar known by its id; else one of this Mac's under another (`mine`); else, while its account is away,
    /// none yet; else a new one.
    static func home(known: String?, mine: [String], away: Bool) -> Home {
        if let found = known ?? mine.first { return .keep(found) }
        return away ? .wait : .make
    }

    /// Whether the account the calendar was made in isn't on this Mac for now: none here by its id or its name, with
    /// its calendars, which come a moment after iCloud itself does.
    static func away(id: String?, name: String?, places: [Place]) -> Bool {
        guard id != nil || name != nil else { return false }
        return !places.contains { ($0.id == id || $0.title == name) && ($0.holds || $0.kind == .local) }
    }

    /// An account a calendar can be made in.
    struct Place {
        let id: String
        let title: String
        let kind: EKSourceType
        let isDefault: Bool  // where new calendars go
        var holds = true  // there are calendars in it
    }

    static func places(in store: EKEventStore) -> [Place] {
        let usual = store.defaultCalendarForNewEvents?.source?.sourceIdentifier
        return store.sources.map {
            Place(id: $0.sourceIdentifier, title: $0.title, kind: $0.sourceType, isDefault: $0.sourceIdentifier == usual,
                  holds: !$0.calendars(for: .event).isEmpty)
        }
    }

    /// Whether a calendar called "Friday" is one this Mac made, by its events' URLs: its blocks, and nothing else. One of
    /// your own a block was dragged to is yours.
    static func ours(_ links: [String?], mac: String) -> Bool {
        let blocks = links.map(block)
        return blocks.contains { $0?.mac == mac } && blocks.allSatisfy { $0 != nil }
    }

    /// This Mac's calendars of the plan besides the one it knows by its id, read as far as a calendar can be at once.
    private static func mine(in store: EKEventStore, name: String, mac: String) -> [EKCalendar] {
        let named = store.calendars(for: .event).filter { $0.title == name && $0.calendarIdentifier != identifier }
        guard !named.isEmpty else { return [] }
        let from = Date().addingTimeInterval(-3 * 365 * 86400), to = Date().addingTimeInterval(365 * 86400)  // four years
        return named.filter { calendar in
            let events = store.events(matching: store.predicateForEvents(withStart: from, end: to, calendars: [calendar]))
            return ours(events.map { $0.url?.absoluteString }, mac: mac)
        }
    }

    private static func isAway(in store: EKEventStore) -> Bool {
        let kept = UserDefaults.standard
        return away(id: kept.string(forKey: accountKey), name: kept.string(forKey: accountNameKey), places: places(in: store))
    }

    /// The accounts to make it in, in turn: iCloud's when this Mac has one (so the iPhone sees it), else where new
    /// calendars go, else this Mac itself; never another account of yours, which may be shared.
    static func order(_ places: [Place]) -> [String] {
        let found = [
            places.first { $0.kind == .calDAV && $0.title.lowercased().contains("icloud") },
            places.first(where: \.isDefault),
            places.first { $0.kind == .local },
        ]
        var out: [String] = []
        for place in found.compactMap({ $0?.id }) where !out.contains(place) { out.append(place) }
        return out
    }

    /// The first of them that takes it; nil for none to try, the last one's refusal when none does (23 Dec, the audit:
    /// some accounts, Google's or a university's, take no new calendar from an app, and the next was never tried).
    static func first<T>(of places: [T], _ save: (T) throws -> Void) throws -> T? {
        var refusal: Error?
        for place in places {
            do {
                try save(place)
                return place
            } catch {
                refusal = error
            }
        }
        if let refusal { throw refusal }
        return nil
    }

    private static func make(in store: EKEventStore, name: String) throws -> EKCalendar? {
        var made: EKCalendar?
        _ = try first(of: order(places(in: store))) { place in
            let calendar = EKCalendar(for: .event, eventStore: store)
            calendar.title = name
            calendar.source = store.source(withIdentifier: place)
            calendar.cgColor = CGColor(red: 0.36, green: 0.55, blue: 0.94, alpha: 1)
            do { try store.saveCalendar(calendar, commit: true) } catch {
                store.reset()  // nothing of the refused one is left for the next save
                throw error
            }
            made = calendar
        }
        return made
    }

    private static func remember(_ calendar: EKCalendar) {
        let kept = UserDefaults.standard
        kept.set(calendar.calendarIdentifier, forKey: defaultsKey)
        kept.set(calendar.source?.sourceIdentifier, forKey: accountKey)
        kept.set(calendar.source?.title, forKey: accountNameKey)
        kept.removeObject(forKey: elsewhereKey)
    }

    /// Takes the calendar away; one that couldn't be is tried again at the next look, and stays known until it's gone,
    /// so it's never read as yours (23 Dec, the audit).
    static func remove(in store: EKEventStore, name: String, mac: String = PhoneLinkService.macID()) {
        let found = [existing(in: store)].compactMap { $0 } + mine(in: store, name: name, mac: mac)
        let left = found.filter { (try? store.removeCalendar($0, commit: true)) == nil }
        let there = !store.sources.isEmpty && !isAway(in: store)
        guard forgets(found: !found.isEmpty, removed: left.isEmpty, accountThere: there) else {
            if found.isEmpty { UserDefaults.standard.set(true, forKey: elsewhereKey) }
            return
        }
        for key in [defaultsKey, accountKey, accountNameKey, elsewhereKey] { UserDefaults.standard.removeObject(forKey: key) }
    }

    /// Whether it's gone for good: removed, or not on the Mac though its account is (you deleted it yourself).
    static func forgets(found: Bool, removed: Bool, accountThere: Bool) -> Bool {
        found ? removed : accountThere
    }

    /// A block of the plan; a break is one all-day event over its days (19 Nov), its end the midnight after.
    struct Wanted: Equatable {
        let key: String
        let title: String
        let start: Date
        let end: Date
        var allDay = false
    }

    struct Have: Equatable {
        let key: String
        let title: String
        let start: Date
        let end: Date
        let id: String
        var allDay = false
        var mine = true  // its URL says it's this Mac's
    }

    /// What to make, change and remove so the calendar holds exactly the wanted blocks.
    static func changes(have: [Have], wanted: [Wanted]) -> (make: [Wanted], change: [(Have, Wanted)], remove: [Have]) {
        let byKey = Dictionary(have.map { ($0.key, $0) }, uniquingKeysWith: { first, _ in first })
        let wantedKeys = Set(wanted.map(\.key))
        var make: [Wanted] = []
        var change: [(Have, Wanted)] = []
        for w in wanted {
            guard let h = byKey[w.key] else { make.append(w); continue }
            if !h.mine || h.title != w.title || h.allDay != w.allDay || abs(h.start.timeIntervalSince(w.start)) >= 60 || abs(h.end.timeIntervalSince(w.end)) >= 60 {
                change.append((h, w))
            }
        }
        let keep = Set(byKey.values.map(\.id))
        let remove = have.filter { !wantedKeys.contains($0.key) || !keep.contains($0.id) }  // a duplicate goes too
        return (make, change, remove)
    }

    /// The server's blocks ({key, title, start, end} in RFC 3339) as wanted events.
    static func wanted(_ blocks: [[String: Any]]) -> [Wanted] {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime]
        return blocks.compactMap { b in
            guard let key = b["key"] as? String, let title = b["title"] as? String,
                  let start = (b["start"] as? String).flatMap(format.date), let end = (b["end"] as? String).flatMap(format.date),
                  end > start else { return nil }
            return Wanted(key: key, title: title, start: start, end: end, allDay: b["all_day"] as? Bool ?? false)
        }
    }

    /// What came of a round.
    enum Kept {
        case held  // the calendar holds the plan
        case away(String?)  // the account it's in, by name, isn't on this Mac for now
        case noPlace  // no account takes the calendar
        case failed
    }

    /// Makes the calendar hold the plan, and any other of this Mac's go.
    static func sync(_ blocks: [[String: Any]], name: String, in store: EKEventStore,
                     mac: String = PhoneLinkService.macID()) -> Kept {
        let kept = UserDefaults.standard, known = existing(in: store), others = mine(in: store, name: name, mac: mac)
        let calendar: EKCalendar
        switch home(known: known?.calendarIdentifier, mine: others.map(\.calendarIdentifier),
                    away: !kept.bool(forKey: elsewhereKey) && isAway(in: store)) {
        case .wait: return .away(kept.string(forKey: accountNameKey))
        case .keep: calendar = known ?? others[0]
        case .make:
            guard let made = try? make(in: store, name: name) else { return .noPlace }
            calendar = made
        }
        remember(calendar)
        for other in others where other != calendar { try? store.removeCalendar(other, commit: true) }
        do {
            let from = Date().addingTimeInterval(-86400), to = Date().addingTimeInterval(120 * 86400)
            let events = store.events(matching: store.predicateForEvents(withStart: from, end: to, calendars: [calendar]))
            let have = events.compactMap { e -> Have? in
                guard let block = block(e.url?.absoluteString), let id = e.eventIdentifier else { return nil }
                // an all-day event ends at its last day's last second here: the midnight after, as wanted says it
                let end: Date = e.isAllDay ? e.endDate.addingTimeInterval(1) : e.endDate
                return Have(key: block.key, title: e.title ?? "", start: e.startDate, end: end, id: id, allDay: e.isAllDay, mine: block.mac == mac)
            }
            let (make, change, remove) = changes(have: have, wanted: wanted(blocks))
            for h in remove {
                if let e = store.event(withIdentifier: h.id) { try store.remove(e, span: .thisEvent, commit: false) }
            }
            for (h, w) in change {
                guard let e = store.event(withIdentifier: h.id) else { continue }
                e.title = w.title
                e.isAllDay = w.allDay
                e.startDate = w.start
                e.endDate = w.allDay ? w.end.addingTimeInterval(-1) : w.end
                e.url = URL(string: link(w.key, mac: mac))
                try store.save(e, span: .thisEvent, commit: false)
            }
            for w in make {
                let e = EKEvent(eventStore: store)
                e.calendar = calendar
                e.title = w.title
                e.isAllDay = w.allDay
                e.startDate = w.start
                e.endDate = w.allDay ? w.end.addingTimeInterval(-1) : w.end
                e.url = URL(string: link(w.key, mac: mac))
                e.availability = .free  // your plan isn't someone else's meeting
                try store.save(e, span: .thisEvent, commit: false)
            }
            try store.commit()
            return .held
        } catch {
            store.reset()
            return .failed
        }
    }
}
