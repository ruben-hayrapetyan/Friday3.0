import EventKit
import Foundation

/// Your plan as a "Friday" calendar on this Mac, in iCloud when you have it, so your iPhone shows it (C113; the
/// server's side is commands/mac_plan.py). Each of the plan's blocks is an event that knows its block by its URL
/// ("friday-block:<key>"), so a block moved is its event moved, one gone is its event gone, and nothing else in the
/// calendar is touched. Friday made the calendar, so switched off it removes it; and it's left out of what the Mac
/// app sends Friday (`mac_sync`), so the plan never comes back as busy time.
enum PlanCalendar {
    static let defaultsKey = "fridayPlanCalendar"
    static let accountKey = "fridayPlanCalendarAccount"  // the account it was made in
    static let scheme = "friday-block:"

    /// The calendar Friday made, while it's still there.
    static var identifier: String? { UserDefaults.standard.string(forKey: defaultsKey) }

    static func existing(in store: EKEventStore) -> EKCalendar? {
        identifier.flatMap { store.calendar(withIdentifier: $0) }
    }

    /// An account a calendar can be made in.
    struct Place {
        let id: String
        let title: String
        let kind: EKSourceType
        let isDefault: Bool  // where new calendars go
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

    static func calendar(in store: EKEventStore, name: String) throws -> EKCalendar? {
        if let found = existing(in: store) { return found }
        let usual = store.defaultCalendarForNewEvents?.source?.sourceIdentifier
        let places = store.sources.map {
            Place(id: $0.sourceIdentifier, title: $0.title, kind: $0.sourceType, isDefault: $0.sourceIdentifier == usual)
        }
        var made: EKCalendar?
        _ = try first(of: order(places)) { place in
            let calendar = EKCalendar(for: .event, eventStore: store)
            calendar.title = name
            calendar.source = store.source(withIdentifier: place)
            calendar.cgColor = CGColor(red: 0.36, green: 0.55, blue: 0.94, alpha: 1)
            do { try store.saveCalendar(calendar, commit: true) } catch {
                store.reset()  // nothing of the refused one is left for the next save
                throw error
            }
            UserDefaults.standard.set(calendar.calendarIdentifier, forKey: defaultsKey)
            UserDefaults.standard.set(place, forKey: accountKey)
            made = calendar
        }
        return made
    }

    /// Takes the calendar away; one that couldn't be is tried again at the next look, and stays known until it's gone,
    /// so it's never read as yours (23 Dec, the audit).
    static func remove(in store: EKEventStore) {
        let found = existing(in: store), account = UserDefaults.standard.string(forKey: accountKey)
        let removed = found.map { (try? store.removeCalendar($0, commit: true)) != nil } ?? false
        let there = account.map { store.source(withIdentifier: $0) != nil } ?? !store.sources.isEmpty
        guard forgets(found: found != nil, removed: removed, accountThere: there) else { return }
        UserDefaults.standard.removeObject(forKey: defaultsKey)
        UserDefaults.standard.removeObject(forKey: accountKey)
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
    }

    /// What to make, change and remove so the calendar holds exactly the wanted blocks.
    static func changes(have: [Have], wanted: [Wanted]) -> (make: [Wanted], change: [(Have, Wanted)], remove: [Have]) {
        let byKey = Dictionary(have.map { ($0.key, $0) }, uniquingKeysWith: { first, _ in first })
        let wantedKeys = Set(wanted.map(\.key))
        var make: [Wanted] = []
        var change: [(Have, Wanted)] = []
        for w in wanted {
            guard let h = byKey[w.key] else { make.append(w); continue }
            if h.title != w.title || h.allDay != w.allDay || abs(h.start.timeIntervalSince(w.start)) >= 60 || abs(h.end.timeIntervalSince(w.end)) >= 60 {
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
        case noPlace  // no account takes the calendar
        case failed
    }

    /// Makes the calendar hold the plan.
    static func sync(_ blocks: [[String: Any]], name: String, in store: EKEventStore) -> Kept {
        guard let calendar = try? calendar(in: store, name: name) else { return .noPlace }
        do {
            let from = Date().addingTimeInterval(-86400), to = Date().addingTimeInterval(120 * 86400)
            let events = store.events(matching: store.predicateForEvents(withStart: from, end: to, calendars: [calendar]))
            let have = events.compactMap { e -> Have? in
                guard let url = e.url?.absoluteString, url.hasPrefix(scheme), let id = e.eventIdentifier else { return nil }
                // an all-day event ends at its last day's last second here: the midnight after, as wanted says it
                let end: Date = e.isAllDay ? e.endDate.addingTimeInterval(1) : e.endDate
                return Have(key: String(url.dropFirst(scheme.count)), title: e.title ?? "", start: e.startDate, end: end, id: id, allDay: e.isAllDay)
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
                try store.save(e, span: .thisEvent, commit: false)
            }
            for w in make {
                let e = EKEvent(eventStore: store)
                e.calendar = calendar
                e.title = w.title
                e.isAllDay = w.allDay
                e.startDate = w.start
                e.endDate = w.allDay ? w.end.addingTimeInterval(-1) : w.end
                e.url = URL(string: scheme + w.key)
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
