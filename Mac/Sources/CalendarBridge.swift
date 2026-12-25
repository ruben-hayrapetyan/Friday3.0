import AppKit
import EventKit

/// The Mac's calendars, fed to Friday's server: what EventKit sees from yesterday to a year out (Friday makes its
/// own weeks' events its own and shows the rest), posted to `mac_sync` at launch, whenever a calendar changes and
/// every ten minutes. The server reads each calendar you switch on in Settings → Calendars, as it reads Google's.
/// The other way, every twenty seconds: what you changed
/// in Friday about those calendars' events (`mac_writes`), made here so a Google or iCloud calendar gets it from the
/// Mac's own sync, each answered (`mac_written`).
@MainActor
final class CalendarBridge {
    private let store = EKEventStore()
    private var pending: Task<Void, Never>?
    private var lastSent: (body: Data, at: Date)?
    private var lastPlan: Int?  // the plan the "Friday" calendar holds (C113)
    private var sending = false  // this Mac's calendars go to Friday (read once, as Friday opens)
    private var watching = false
    private lazy var access = StoreAccess(
        status: { EKEventStore.authorizationStatus(for: .event) },
        ask: { [store] in
            await withCheckedContinuation { done in
                store.requestFullAccessToEvents { granted, _ in done.resume(returning: granted) }
            }
        },
        reset: { [store] in store.reset() })
    private let turns = InTurn()  // a reading, a change or the plan, one at a time
    static let weeks = 52  // a year: Friday makes its own weeks' events its own, and shows the rest (commands/ahead.py)
    static let denied = "macOS didn't let Friday use your calendars: System Settings → Privacy & Security → Calendars → Friday"
    static let noAccount = "None of this Mac's calendar accounts let Friday add a calendar: in System Settings, switch "
        + "Calendars on for iCloud. Friday tries again by itself."

    /// The plan's calendar is in an account that's gone from this Mac for now.
    nonisolated static func away(_ account: String?) -> String {
        "Your “Friday” calendar is in \(account.map { "\($0), which" } ?? "an account that") isn't on this Mac for now. "
            + "Friday waits for it. To have a new one elsewhere, switch this off and on."
    }

    /// Whether this Mac's calendars go to Friday: as you set it in Friday's settings, else yes in your Friday and no in
    /// Friday Test (23 Nov: Friday Test is a demo to show people, "i don't like how it automatically connects to my
    /// calendar"; it can still be switched on there).
    nonisolated static func sends(stored: Any?, isTest: Bool = TestUser.isTest) -> Bool {
        stored as? Bool ?? !isTest
    }

    /// macOS is asked for your calendars at once when they go to Friday, and for the plan's calendar once you switch
    /// that on. Refused, what it says now is looked at again every twenty seconds and as you come back to Friday, so
    /// calendars allowed later in System Settings come in then (23 Dec, the audit: only after opening Friday again).
    func start() {
        sending = CalendarBridge.sends(stored: UserDefaults.standard.object(forKey: "macCalendars"))
        NotificationCenter.default.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated { _ = Task { await self.look() } }
        }
        Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { _ in
            _ = Task { @MainActor in await self.look() }
        }
        // the plan's calendar by itself: wanted, and taken away again, whether or not your calendars go to Friday (23
        // Dec, the audit: with them off its switch said On and did nothing, and off left the calendar behind)
        Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in
            _ = Task { @MainActor in await self.plan() }
        }
        Task {
            await look()
            await plan()
        }
    }

    /// Reads and writes your calendars once macOS lets it: from then on, every change of theirs and every ten minutes.
    private func look() async {
        guard sending, !watching, await access.allowed(), !watching else { return }
        watching = true
        NotificationCenter.default.addObserver(forName: .EKEventStoreChanged, object: store, queue: .main) { _ in
            MainActor.assumeIsolated { self.soon() }
        }
        Timer.scheduledTimer(withTimeInterval: 10 * 60, repeats: true) { _ in
            MainActor.assumeIsolated { self.soon() }
        }
        Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { _ in
            _ = Task { @MainActor in await self.write() }
        }
        soon()
    }

    /// Friday's server is there (again): a reading it wasn't there to take is sent now, not in up to ten minutes.
    func again() {
        if watching { soon() }
    }

    /// Friday's waiting changes, one at a time; each answer goes back before the next (and before the change's own
    /// EKEventStoreChanged sends the calendars again), so the server knows the event's new id when it reads them. Each
    /// is asked about once more as it's made: one you've taken back since isn't, and undone from then on the calendar is
    /// told how it is instead (24 Dec, the audit: undone just then, the event stayed gone).
    private func write() async {
        await turns.run {
            guard let jobs = await Server.get("api/q/mac_writes") as? [[String: Any]] else { return }
            let ready = MacWriter.ready(jobs, has: { self.store.calendar(withIdentifier: $0) != nil })
            await Self.make(ready) { TestUser.isTest ? TestCalendars.refuse($0) : MacWriter.apply($0, in: self.store) }
        }
    }

    static func make(_ jobs: [[String: Any]], base: URL = Server.base,
                     with apply: @MainActor ([String: Any]) -> [String: Any]) async {
        for job in jobs {
            guard let id = job["id"] as? Int, await Server.took("mac_write_start", ["id": id], base: base) else { continue }
            if await Server.took("mac_written", apply(job), base: base) { Made.shared.forget(id) }
        }
    }

    /// Your plan as the "Friday" calendar (C113), when you've switched it on: changed only when the plan has. Why it
    /// isn't there is told to Friday, which says it by the switch.
    private func plan() async {
        guard !TestUser.isTest else { return }  // Friday Test makes no calendar of yours
        await turns.run {
            guard let said = await Server.get("api/q/mac_plan") as? [String: Any] else { return }
            let wanted = said["wanted"] as? Bool == true
            guard wanted || PlanCalendar.identifier != nil else { return }
            guard await self.access.allowed() else {
                if wanted, self.access.refused { await self.tell(Self.denied, known: said["problem"]) }
                return
            }
            let name = said["name"] as? String ?? "Friday"
            guard wanted else {
                PlanCalendar.remove(in: self.store, name: name)
                self.lastPlan = nil
                return
            }
            guard let plan = said["plan"] as? Int, plan != self.lastPlan || said["problem"] is String else { return }
            switch PlanCalendar.sync(said["blocks"] as? [[String: Any]] ?? [], name: name, in: self.store) {
            case .held:
                self.lastPlan = plan
                await self.tell(nil, known: said["problem"])
            case .away(let account): await self.tell(Self.away(account), known: said["problem"])
            case .noPlace: await self.tell(Self.noAccount, known: said["problem"])
            case .failed: break  // tried again in a minute
            }
        }
    }

    /// Says why the plan's calendar isn't there, or that it is, when Friday doesn't have that already.
    private func tell(_ problem: String?, known: Any?) async {
        guard problem != known as? String else { return }
        await Server.took("mac_plan_report", ["problem": problem.map { $0 as Any } ?? NSNull()])
    }

    /// A burst of changes (a calendar syncing) sends once, two seconds after the last.
    private func soon() {
        pending?.cancel()
        pending = Task {
            try? await Task.sleep(for: .seconds(2))
            if !Task.isCancelled { await turns.run { await self.send() } }
        }
    }

    private func send() async {
        let now = Date()
        let since = Calendar.current.date(byAdding: .day, value: -1, to: Calendar.current.startOfDay(for: now))!
        let until = Calendar.current.date(byAdding: .day, value: 7 * Self.weeks, to: since)!
        // the "Friday" calendar holds your plan (C113): never read back as busy time
        let calendars = store.calendars(for: .event).filter { $0.calendarIdentifier != PlanCalendar.identifier }
        var found = store.events(matching: store.predicateForEvents(withStart: since, end: until, calendars: calendars))
        // past the year, the one-offs for ten years (Apple's search reaches four at a time); repeats go as their rules,
        // each with its first time, so the phone draws them however far (11 Dec: "do the proper fix")
        var from = until
        let far = Calendar.current.date(byAdding: .year, value: 10, to: since)!
        while from < far {
            let to = min(Calendar.current.date(byAdding: .year, value: 4, to: from)!, far)
            found += store.events(matching: store.predicateForEvents(withStart: from, end: to, calendars: calendars))
                .filter { !$0.hasRecurrenceRules }
            from = to
        }
        var firsts: [String: Date] = [:]
        for e in found where e.hasRecurrenceRules {
            let identifier = e.eventIdentifier ?? e.calendarItemIdentifier
            if firsts[identifier] == nil { firsts[identifier] = store.event(withIdentifier: identifier)?.startDate }
        }
        let body = MacPayload.body(
            calendars: calendars.map(MacPayload.calendar),
            events: found.compactMap { MacPayload.event($0, seriesStart: firsts[$0.eventIdentifier ?? $0.calendarItemIdentifier]) },
            since: since, until: until
        )
        // the same as last time, within the hour: nothing to say
        // The body itself, not its hashValue: Data's hash reads only its length and first 80 bytes, which are the
        // same header here, so an event moved an hour counted as nothing changed (audit, 12 Nov).
        let sent = (try? JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])) ?? Data()
        if let lastSent, MacPayload.unchanged(sent, since: lastSent, now: now) { return }
        if await Server.took("mac_sync", body) { lastSent = (sent, now) }
    }
}

/// What to do about macOS's say over your calendars, asked for once a launch: a no can change in System Settings while
/// Friday is open, so it's looked at again.
enum CalendarAccess {
    enum Step {
        case go
        case ask
        case wait  // its question is up
        case refused
    }

    static func step(_ status: EKAuthorizationStatus, _ asked: Bool) -> Step {
        switch status {
        case .fullAccess: return .go
        case .notDetermined: return asked ? .wait : .ask
        default: return .refused
        }
    }
}

/// macOS's say over your calendars, or your reminders. A store opened while it refused them knows of none, so it reads
/// them afresh once they're allowed (24 Dec, the audit: Reminders allowed later could come in empty until Friday was
/// opened again, as the calendars had).
@MainActor
final class StoreAccess {
    private let status: () -> EKAuthorizationStatus
    private let ask: () async -> Bool
    private let reset: () -> Void
    private var asked = false  // macOS asked this launch: it answers once, from System Settings after that
    private(set) var refused = false

    init(status: @escaping () -> EKAuthorizationStatus, ask: @escaping () async -> Bool, reset: @escaping () -> Void) {
        (self.status, self.ask, self.reset) = (status, ask, reset)
    }

    /// Whether macOS lets Friday use them now; asks, the first time.
    func allowed() async -> Bool {
        switch CalendarAccess.step(status(), asked) {
        case .go:
            if refused { reset() }
            refused = false
            return true
        case .wait:
            return false
        case .refused:
            refused = true
            return false
        case .ask:
            asked = true
            refused = !(await ask())
            return !refused
        }
    }
}

/// Work done in turn, each once the one before has ended (23 Dec, the audit: a reading taken before Friday's new event
/// was made could reach the server after it, which then took the event for deleted).
@MainActor
final class InTurn {
    private var last: Task<Void, Never>?

    func run(_ work: @escaping @MainActor () async -> Void) async {
        let before = last
        let mine = Task {
            await before?.value
            await work()
        }
        last = mine
        await mine.value
    }
}

extension Calendar {
    /// The calendar Friday's days are written in, in this Mac's time zone: `current` follows Language & Region, and
    /// says 2569 for 2026 on a Buddhist one (23 Dec, the audit).
    static var gregorian: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .current
        return calendar
    }
}

/// A change Friday asks of one of the Mac's events (api/views.py MacWriteOut), made through EventKit: its times and, when
/// you renamed it or moved it somewhere else in Friday, its title and place; or a delete. Only that occurrence of a
/// repeating event changes. Or a new event Friday made, for one of the Mac's calendars (27 Oct: your Gmail calendar,
/// which Friday reads through the Mac, so the event reaches Google through the Mac's own sync). Or a one-off event made
/// to repeat (30 Oct: "the friday night salsa that's on this week should be a weekly event").
enum MacWriter {
    /// The changes that can be made now. One to a calendar that isn't on this Mac for now (its account signed out, or
    /// macOS keeping the calendars back) waits, unanswered, until it's there: its event can't be seen, which isn't the
    /// same as gone (24 Dec, the audit: a delete was answered "gone already", and the event stayed there for good).
    static func ready(_ jobs: [[String: Any]], has: (String) -> Bool) -> [[String: Any]] {
        jobs.filter { ($0["calendar"] as? String).map(has) ?? true }
    }

    /// Makes one change; the answer for `mac_written`, with the event as it now is.
    static func apply(_ job: [String: Any], in store: EKEventStore, made: Made = .shared) -> [String: Any] {
        guard let id = job["id"] as? Int else { return [:] }
        if job["op"] as? String == "create", let calendar = job["calendar"] as? String {
            return again(id, made: made) { find($0, calendar: $1, in: store) }
                ?? create(job, id: id, calendar: calendar, in: store, made: made)
        }
        guard let op = job["op"] as? String, let calendar = job["calendar"] as? String,
              let occurrence = job["event"] as? String else {
            return ["id": id, "ok": false, "error": "Friday's change didn't say which event"]
        }
        // a move already made, its answer lost: gone from where it was, it isn't to be made a second time
        if op == "move", let answer = again(id, made: made, find: { find($0, calendar: $1, in: store) }) { return answer }
        guard let event = find(occurrence, calendar: calendar, in: store) else {
            if op == "delete" || op == "delete_from" { return made.left(id).merging(["id": id, "ok": true]) { $1 } }  // gone already
            if op == "move" { return ["id": id, "ok": true] }  // nothing to move: Friday makes it where it's going
            // Friday makes it again, for a change (31 Oct: one Saturday's Salsa had gone from Google)
            return ["id": id, "ok": false, "gone": true, "error": "The event isn't on that calendar any more"]
        }
        do {
            if op == "delete" || op == "delete_from" {
                // delete_from: a repeat deleted in Friday goes from this time on, every later one too
                let along = leaving(event, job: job, made: made)
                try store.remove(event, span: op == "delete_from" ? .futureEvents : .thisEvent, commit: true)
                return along.merging(["id": id, "ok": true]) { $1 }
            }
            if op == "end_repeat" {
                // a repeating event's stop date set in Friday (4 Dec): only its end changes, on the whole repeat (from
                // its first time, which EventKit's identifier finds), so its days and interval stay the calendar's own
                guard let first = store.event(withIdentifier: event.eventIdentifier ?? ""),
                      let current = first.recurrenceRules?.first else {
                    return ["id": id, "ok": false, "error": "It doesn't repeat on that calendar any more"]
                }
                first.recurrenceRules = [ended(current, at: job["rule"] as? String ?? "")]
                try store.save(first, span: .futureEvents, commit: true)
                return ["id": id, "ok": true]
            }
            if op == "move" {
                // to another of the Mac's calendars (11 Dec, the user: "there is no way to easily change the clanedar
                // of an event"), as Calendar's Calendar row moves it: the same event, its alarms and notes kept
                guard let to = job["to"] as? String, let calendar = store.calendar(withIdentifier: to),
                      calendar.allowsContentModifications else {
                    return ["id": id, "ok": false, "error": "That calendar isn't on this Mac, or doesn't take changes"]
                }
                event.calendar = calendar
                try store.save(event, span: .thisEvent, commit: true)
                var answer: [String: Any] = ["id": id, "ok": true]
                if let now = MacPayload.event(event) {
                    answer["event"] = now
                    made.keep(id, occurrence: now["id"] as? String ?? "", calendar: to)
                }
                return answer
            }
            if op == "repeat" {
                guard let text = job["rule"] as? String, let rule = recurrence(text) else {
                    return ["id": id, "ok": false, "error": "Friday's repeat couldn't be read"]
                }
                event.recurrenceRules = [rule]
                try store.save(event, span: .futureEvents, commit: true)
                var answer: [String: Any] = ["id": id, "ok": true]
                if let now = MacPayload.event(event) { answer["event"] = now }
                return answer
            }
            if change(event, to: job) { try store.save(event, span: .thisEvent, commit: true) }
            var answer: [String: Any] = ["id": id, "ok": true]
            if let now = MacPayload.event(event) { answer["event"] = now }
            return answer
        } catch {
            store.reset()  // the half-made change isn't left on the store's copy
            return ["id": id, "ok": false, "error": error.localizedDescription]
        }
    }

    /// What an event deleted here to be made elsewhere takes with it: its description, which Friday doesn't read from
    /// the Mac (24 Dec: a meeting's link went with it). Written down first, for when the answer is lost and the event
    /// gone (24 Dec, the audit). One you deleted says nothing of it.
    static func leaving(_ event: EKEvent, job: [String: Any], made: Made = .shared) -> [String: Any] {
        guard job["moving"] as? Bool == true, let notes = event.notes, !notes.isEmpty else { return [:] }
        if let id = job["id"] as? Int { made.leave(id, notes: notes) }
        return ["notes": notes]
    }

    /// A job made once, asked for again (its answer lost on its way): answered with the event it made or moved, while
    /// that's still where it was put.
    static func again(_ id: Int, made: Made, find: (String, String) -> EKEvent?) -> [String: Any]? {
        guard let before = made.event(for: id), let found = find(before.occurrence, before.calendar),
              let now = MacPayload.event(found) else { return nil }
        return ["id": id, "ok": true, "event": now]
    }

    /// A new event on the calendar, as Friday has it, kept (`Made`) until Friday has the answer.
    static func create(_ job: [String: Any], id: Int, calendar: String, in store: EKEventStore, made: Made) -> [String: Any] {
        guard let place = store.calendar(withIdentifier: calendar) else {
            return ["id": id, "ok": false, "error": "That calendar isn't on this Mac any more"]
        }
        guard place.allowsContentModifications else {
            return ["id": id, "ok": false, "error": "\(place.title) can't be changed from this Mac"]
        }
        let event = EKEvent(eventStore: store)
        event.calendar = place
        event.title = job["title"] as? String ?? ""
        if let notes = job["notes"] as? String, !notes.isEmpty { event.notes = notes }
        _ = change(event, to: job)
        guard event.startDate != nil, event.endDate != nil else {
            return ["id": id, "ok": false, "error": "Friday's new event didn't say when"]
        }
        do {
            try store.save(event, span: .thisEvent, commit: true)
        } catch {
            store.reset()
            return ["id": id, "ok": false, "error": error.localizedDescription]
        }
        guard let now = MacPayload.event(event), let occurrence = now["id"] as? String else {
            return ["id": id, "ok": true]
        }
        made.keep(id, occurrence: occurrence, calendar: calendar)
        return ["id": id, "ok": true, "event": now]
    }

    /// The occurrence an id names (MacPayload.occurrenceID): its event, at its occurrence, on its calendar.
    static func find(_ occurrence: String, calendar: String, in store: EKEventStore) -> EKEvent? {
        guard let (identifier, at) = parts(occurrence), let place = store.calendar(withIdentifier: calendar) else { return nil }
        let fortnight: TimeInterval = 14 * 86400  // a repeat's occurrence moved away from its day is still found
        let near = store.predicateForEvents(withStart: at - fortnight, end: at + fortnight, calendars: [place])
        if let found = store.events(matching: near).first(where: { names($0, identifier, at: at) }) { return found }
        // a one-off moved in Calendar since Friday read it is the same event at its new time, not gone (which Friday
        // would make again)
        guard let one = store.event(withIdentifier: identifier), !one.hasRecurrenceRules,
              one.calendar?.calendarIdentifier == calendar else { return nil }
        return one
    }

    /// Whether an id's parts name this occurrence: as `MacPayload.occurrence` writes it, or, for a whole day, by the
    /// Mac's own midnight, as it did until 23 Dec (a change asked for before Friday has read the new ids).
    static func names(_ e: EKEvent, _ identifier: String, at: Date) -> Bool {
        guard (e.eventIdentifier ?? e.calendarItemIdentifier) == identifier else { return false }
        return MacPayload.occurrence(e) == MacPayload.occurrenceID(identifier, at: at)
            || Int((e.occurrenceDate ?? e.startDate).timeIntervalSince1970) == Int(at.timeIntervalSince1970)
    }

    /// An RRULE as Friday writes them ("FREQ=WEEKLY;BYDAY=FR", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TH",
    /// "FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261211T235959" in this Mac's time, or with a Z in UTC, or a COUNT) as EventKit's.
    static func recurrence(_ rule: String, zone: TimeZone = .current) -> EKRecurrenceRule? {
        var parts: [String: String] = [:]
        for part in rule.split(separator: ";") {
            let pair = part.split(separator: "=", maxSplits: 1).map(String.init)
            if pair.count == 2 { parts[pair[0]] = pair[1] }
        }
        let frequencies: [String: EKRecurrenceFrequency] = ["DAILY": .daily, "WEEKLY": .weekly, "MONTHLY": .monthly, "YEARLY": .yearly]
        guard let frequency = parts["FREQ"].flatMap({ frequencies[$0] }) else { return nil }
        let weekdays: [String: EKWeekday] = ["SU": .sunday, "MO": .monday, "TU": .tuesday, "WE": .wednesday, "TH": .thursday, "FR": .friday, "SA": .saturday]
        // "MO", or numbered in its month: "2TU" the second, "-1FR" the last (23 Dec, the audit: the number was lost, and
        // so were the month's days, its months and BYSETPOS, so Calendar had other days than Friday)
        let days = (parts["BYDAY"] ?? "").split(separator: ",").compactMap { day in
            weekdays[String(day.suffix(2))].map { EKRecurrenceDayOfWeek($0, weekNumber: Int(day.dropLast(2)) ?? 0) }
        }
        let numbers = { (name: String) -> [NSNumber]? in
            let found = (parts[name] ?? "").split(separator: ",").compactMap { Int($0).map(NSNumber.init(value:)) }
            return found.isEmpty ? nil : found
        }
        var end: EKRecurrenceEnd?
        if let count = parts["COUNT"].flatMap(Int.init) {
            end = EKRecurrenceEnd(occurrenceCount: count)
        } else if let until = parts["UNTIL"] {
            let format = DateFormatter()
            format.locale = Locale(identifier: "en_US_POSIX")
            format.timeZone = until.hasSuffix("Z") ? TimeZone(identifier: "UTC") : zone
            format.dateFormat = until.count <= 8 ? "yyyyMMdd" : (until.hasSuffix("Z") ? "yyyyMMdd'T'HHmmss'Z'" : "yyyyMMdd'T'HHmmss")
            if let date = format.date(from: until) { end = EKRecurrenceEnd(end: date) }
        }
        return EKRecurrenceRule(
            recurrenceWith: frequency, interval: max(1, Int(parts["INTERVAL"] ?? "1") ?? 1),
            daysOfTheWeek: days.isEmpty ? nil : days, daysOfTheMonth: numbers("BYMONTHDAY"),
            monthsOfTheYear: numbers("BYMONTH"), weeksOfTheYear: nil, daysOfTheYear: nil, setPositions: numbers("BYSETPOS"), end: end
        )
    }

    /// A repeat's rule with another end: "UNTIL=YYYYMMDD" ends it after that day's times (the day's last second, this
    /// Mac's time), "" never; its frequency, interval and days stay as they were.
    static func ended(_ rule: EKRecurrenceRule, at end: String, zone: TimeZone = .current) -> EKRecurrenceRule {
        var stop: EKRecurrenceEnd?
        let day = end.replacingOccurrences(of: "UNTIL=", with: "").prefix(8)
        if day.count == 8 {
            let format = DateFormatter()
            format.locale = Locale(identifier: "en_US_POSIX")
            format.timeZone = zone
            format.dateFormat = "yyyyMMdd"
            if let start = format.date(from: String(day)) { stop = EKRecurrenceEnd(end: start.addingTimeInterval(86399)) }
        }
        return EKRecurrenceRule(
            recurrenceWith: rule.frequency, interval: rule.interval, daysOfTheWeek: rule.daysOfTheWeek,
            daysOfTheMonth: rule.daysOfTheMonth, monthsOfTheYear: rule.monthsOfTheYear, weeksOfTheYear: rule.weeksOfTheYear,
            daysOfTheYear: rule.daysOfTheYear, setPositions: rule.setPositions, end: stop
        )
    }

    /// "<identifier>@<Unix seconds>" apart; the identifier may hold an @ of its own.
    static func parts(_ occurrence: String) -> (String, Date)? {
        guard let at = occurrence.lastIndex(of: "@"), let seconds = Int(occurrence[occurrence.index(after: at)...]) else {
            return nil
        }
        return (String(occurrence[..<at]), Date(timeIntervalSince1970: TimeInterval(seconds)))
    }

    /// Puts the job's times, and its title, place and alert if it sends them, on the event; whether that changed
    /// anything.
    static func change(_ e: EKEvent, to job: [String: Any], calendar: Calendar = .gregorian) -> Bool {
        var changed = false
        if let title = job["title"] as? String, e.title != title {
            e.title = title
            changed = true
        }
        if let location = job["location"] as? String, (e.location ?? "") != location {
            e.location = location.isEmpty ? nil : location  // "" takes the place off
            changed = true
        }
        // its alert, sent when you changed it in Friday (21 Dec): its nearest alarm; ones farther out kept, so it stays
        // the nearest; [] none at all
        if let alerts = job["alerts"] as? [Int], MacPayload.alertMinutes(e) != alerts.first {
            e.alarms = alerts.first.map { alert in
                let minutes = { (a: EKAlarm) in MacPayload.minutes(a, before: e.startDate, allDay: e.isAllDay) }
                let farther = (e.alarms ?? []).filter { (minutes($0) ?? 0) > alert }
                let nearest = (e.alarms ?? []).filter { minutes($0) == MacPayload.alertMinutes(e) }
                return [EKAlarm(relativeOffset: TimeInterval(-alert * 60))] + farther.filter { !nearest.contains($0) }
            }
            changed = true
        }
        let allDay = job["all_day"] as? Bool ?? false
        guard let start = moment(job["start"], allDay: allDay, calendar: calendar),
              let after = moment(job["end"], allDay: allDay, calendar: calendar) else { return changed }
        let end = allDay ? after.addingTimeInterval(-1) : after  // Friday ends whole days at the next one's start
        if e.isAllDay != allDay {
            e.isAllDay = allDay
            changed = true
        }
        if e.startDate == nil || abs(e.startDate.timeIntervalSince(start)) >= 60 {
            e.startDate = start
            changed = true
        }
        if e.endDate == nil || abs(e.endDate.timeIntervalSince(end)) >= 60 {
            e.endDate = end
            changed = true
        }
        return changed
    }

    /// "2026-10-25T19:30:00Z", or a whole day's "2026-10-25" (its start, on this Mac's calendar).
    static func moment(_ value: Any?, allDay: Bool, calendar: Calendar = .gregorian) -> Date? {
        guard let text = value as? String else { return nil }
        if allDay {
            let parts = text.split(separator: "-").compactMap { Int($0) }
            guard parts.count == 3 else { return nil }
            return calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2]))
        }
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime]
        return format.date(from: text)
    }
}

/// The events made or moved for Friday, and the descriptions of those taken off a calendar to live elsewhere, by the job
/// that asked for each, until Friday has the answer: the Mac app asks for waiting changes every twenty seconds, and one
/// asked for again mustn't make its event twice, or lose what the event said. Forgotten then: a new Friday counts its
/// jobs from 1 again, and its first new event was taken for one made long ago (23 Dec, the audit).
final class Made: @unchecked Sendable {
    static let shared = Made(defaults: .standard)
    private let defaults: UserDefaults
    private let key = "fridayMadeUnanswered", leftKey = "fridayLeftUnanswered"

    init(defaults: UserDefaults) {
        self.defaults = defaults
        defaults.removeObject(forKey: "fridayMadeEvents")  // where they were kept for good
    }

    func keep(_ job: Int, occurrence: String, calendar: String) {
        defaults.set(kept.merging([String(job): [occurrence, calendar]]) { $1 }, forKey: key)
    }

    func leave(_ job: Int, notes: String) {
        defaults.set(descriptions.merging([String(job): notes]) { $1 }, forKey: leftKey)
    }

    func left(_ job: Int) -> [String: Any] {
        descriptions[String(job)].map { ["notes": $0] } ?? [:]
    }

    func forget(_ job: Int) {
        if descriptions[String(job)] != nil { defaults.set(descriptions.filter { $0.key != String(job) }, forKey: leftKey) }
        guard kept[String(job)] != nil else { return }
        defaults.set(kept.filter { $0.key != String(job) }, forKey: key)
    }

    func event(for job: Int) -> (occurrence: String, calendar: String)? {
        guard let pair = kept[String(job)], pair.count == 2 else { return nil }
        return (pair[0], pair[1])
    }

    private var kept: [String: [String]] { defaults.dictionary(forKey: key) as? [String: [String]] ?? [:] }
    private var descriptions: [String: String] { defaults.dictionary(forKey: leftKey) as? [String: String] ?? [:] }
}

/// What `mac_sync` takes (api/commands.py MacSyncInput), from EventKit's objects.
enum MacPayload {
    /// The same body sent within the hour: nothing to say again.
    static func unchanged(_ body: Data, since last: (body: Data, at: Date), now: Date) -> Bool {
        last.body == body && now.timeIntervalSince(last.at) < 3600
    }

    static func body(calendars: [[String: Any]], events: [[String: Any]], since: Date, until: Date) -> [String: Any] {
        ["calendars": calendars, "events": events, "since": timestamp(since), "until": timestamp(until)]
    }

    static func calendar(_ c: EKCalendar) -> [String: Any] {
        var out: [String: Any] = [
            "id": c.calendarIdentifier,
            "name": c.title,
            "account": c.source?.title ?? "",
            "type": typeName(c.type),
            "writable": c.allowsContentModifications,
        ]
        if let color = c.color?.usingColorSpace(.sRGB) {
            out["color"] = hex(red: color.redComponent, green: color.greenComponent, blue: color.blueComponent)
        }
        return out
    }

    /// Its alert (21 Dec): its alarm nearest it, minutes before it starts (EventKit keeps no order of them); nil for
    /// none.
    static func alertMinutes(_ e: EKEvent) -> Int? {
        (e.alarms ?? []).compactMap { minutes($0, before: e.startDate, allDay: e.isAllDay) }.min()
    }

    /// An alarm's minutes before the start: one at a moment counts from it; an all-day event's from its midnight, as
    /// Calendar sets them, below 0 on the day itself (-540: 9am; 23 Dec, the audit: it read "On the day at 12am").
    static func minutes(_ alarm: EKAlarm, before start: Date?, allDay: Bool) -> Int? {
        var before = -alarm.relativeOffset
        if let at = alarm.absoluteDate {
            guard let start else { return nil }
            before = start.timeIntervalSince(at)
        }
        let minutes = Int((before / 60).rounded())
        return allDay ? max(1 - 24 * 60, minutes) : max(0, minutes)
    }

    /// An event as Friday takes it; nil for one called off, which takes no time of yours, as Google's are left out, and
    /// for one of the plan's own on whatever calendar (23 Dec, the audit).
    static func event(_ e: EKEvent, seriesStart: Date? = nil) -> [String: Any]? {
        guard let calendar = e.calendar, let start = e.startDate, let end = e.endDate, e.status != .canceled,
              e.url?.absoluteString.hasPrefix(PlanCalendar.scheme) != true else { return nil }
        let identifier = e.eventIdentifier ?? e.calendarItemIdentifier
        var out: [String: Any] = [
            "id": occurrence(e),
            "calendar": calendar.calendarIdentifier,
            "title": e.title ?? "",
            "all_day": e.isAllDay,
            "free": e.availability == .free,
            "declined": e.attendees?.first(where: \.isCurrentUser)?.participantStatus == .declined,
        ]
        if let location = e.location?.trimmingCharacters(in: .whitespacesAndNewlines), !location.isEmpty {
            out["location"] = location
        }
        // what stays in its account when it's moved to another's, which the Calendar menu says (24 Dec, the user's
        // answer); its attachments EventKit doesn't give
        let asked = guests((e.attendees ?? []).map { ($0.isCurrentUser, $0.participantType) })
        if asked > 0 { out["guests"] = asked }
        if isCall(e.url) { out["call"] = true }
        out["alert_min"] = alertMinutes(e).map { $0 as Any } ?? NSNull()  // none said: Friday gives it no alert
        if e.isAllDay {
            out["start"] = day(start)
            out["end"] = day(allDayEnd(start: start, end: end))
        } else {
            out["start"] = timestamp(start)
            out["end"] = timestamp(end)
        }
        if e.hasRecurrenceRules {
            out["series"] = identifier
            if let first = seriesStart { out["series_start"] = e.isAllDay ? day(first) : timestamp(first) }
            // whose clock it keeps: Tokyo's "Mondays 9am" are Sundays in New York, however far ahead (24 Dec)
            if !e.isAllDay, let zone = e.timeZone { out["zone"] = zone.identifier }
            // its repeat, as Google gives one with its events (27 Nov, a user's notes: every birthday read "Repeats
            // every Tuesday": without it, Friday took a yearly event seen once for a weekly one)
            if let rule = e.recurrenceRules?.first { out["rule"] = Self.rrule(rule) }
        }
        return out
    }

    /// How many people an event asks: not you, nor a room.
    static func guests(_ invited: [(you: Bool, type: EKParticipantType)]) -> Int {
        invited.filter { !$0.you && $0.type != .room && $0.type != .resource }.count
    }

    /// Whether an event's link is a video call's, by whose it is.
    static func isCall(_ url: URL?) -> Bool {
        guard let host = url?.host?.lowercased() else { return false }
        return ["zoom.us", "meet.google.com", "teams.microsoft.com", "teams.live.com", "webex.com", "facetime.apple.com"]
            .contains { host == $0 || host.hasSuffix(".\($0)") }
    }

    /// A repeat as an RRULE, all of it as Calendar keeps it: how often, every how many, which weekdays (numbered in a
    /// month: "2TU", "-1FR"), days of the month, months, which of them (BYSETPOS), its end or count, the week's first
    /// day ("FREQ=WEEKLY;BYDAY=MO,WE"); the phone draws a repeat from it years ahead (commands/ahead.py).
    static func rrule(_ rule: EKRecurrenceRule) -> String {
        let frequency: String
        switch rule.frequency {
        case .daily: frequency = "DAILY"
        case .weekly: frequency = "WEEKLY"
        case .monthly: frequency = "MONTHLY"
        case .yearly: frequency = "YEARLY"
        @unknown default: frequency = "WEEKLY"
        }
        var out = "FREQ=\(frequency)"
        if rule.interval > 1 { out += ";INTERVAL=\(rule.interval)" }
        let names = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"]  // EKWeekday: Sunday is 1
        let days = (rule.daysOfTheWeek ?? []).map { d -> String in
            let name = names[(d.dayOfTheWeek.rawValue - 1) % 7]
            return d.weekNumber == 0 ? name : "\(d.weekNumber)\(name)"
        }
        if !days.isEmpty { out += ";BYDAY=" + days.joined(separator: ",") }
        let listed = { (name: String, values: [NSNumber]?) in
            if let values, !values.isEmpty { out += ";\(name)=" + values.map { "\($0.intValue)" }.joined(separator: ",") }
        }
        listed("BYMONTHDAY", rule.daysOfTheMonth)
        listed("BYMONTH", rule.monthsOfTheYear)
        listed("BYSETPOS", rule.setPositions)
        if let end = rule.recurrenceEnd {
            if let date = end.endDate {
                let format = DateFormatter()
                format.locale = Locale(identifier: "en_US_POSIX")
                format.timeZone = TimeZone(identifier: "UTC")
                format.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
                out += ";UNTIL=" + format.string(from: date)
            } else if end.occurrenceCount > 0 {
                out += ";COUNT=\(end.occurrenceCount)"
            }
        }
        // the week's first day: what an every-other-week counts its weeks by, and only there
        if rule.frequency == .weekly, rule.interval > 1, (1...7).contains(rule.firstDayOfTheWeek) {
            out += ";WKST=" + names[rule.firstDayOfTheWeek - 1]
        }
        return out
    }

    /// Every occurrence of a repeating event shares EventKit's identifier; Friday needs one per occurrence: its start,
    /// or a whole day's date (its midnight in UTC), the same wherever the Mac goes. Its own midnight, which EventKit
    /// gives, changes with the time zone, and every birthday was lost on a trip (23 Dec, the audit).
    static func occurrence(_ e: EKEvent) -> String {
        occurrenceID(e.eventIdentifier ?? e.calendarItemIdentifier, at: e.occurrenceDate ?? e.startDate, allDay: e.isAllDay)
    }

    static func occurrenceID(_ identifier: String, at start: Date, allDay: Bool = false, calendar: Calendar = .gregorian) -> String {
        var at = start
        if allDay {
            var utc = Calendar(identifier: .gregorian)
            utc.timeZone = TimeZone(identifier: "UTC")!
            at = utc.date(from: calendar.dateComponents([.year, .month, .day], from: start)) ?? start
        }
        return "\(identifier)@\(Int(at.timeIntervalSince1970))"
    }

    /// EventKit ends an all-day event at the end of its last day; Google (and Friday) at the start of the next.
    static func allDayEnd(start: Date, end: Date, calendar: Calendar = .gregorian) -> Date {
        let last = calendar.startOfDay(for: end == start ? end : end.addingTimeInterval(-1))
        return calendar.date(byAdding: .day, value: 1, to: last)!
    }

    static func day(_ date: Date, calendar: Calendar = .gregorian) -> String {
        let parts = calendar.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
    }

    /// "2026-10-20T10:00:00-04:00": the Mac's own offset, so the server needn't know its zone.
    static func timestamp(_ date: Date, zone: TimeZone = .current) -> String {
        let format = ISO8601DateFormatter()
        format.timeZone = zone
        format.formatOptions = [.withInternetDateTime]
        let text = format.string(from: date)
        return text.hasSuffix("Z") ? String(text.dropLast()) + "+00:00" : text
    }

    static func typeName(_ type: EKCalendarType) -> String {
        switch type {
        case .local: return "local"
        case .calDAV: return "caldav"
        case .exchange: return "exchange"
        case .subscription: return "subscription"
        case .birthday: return "birthday"
        @unknown default: return "other"
        }
    }

    static func hex(red: CGFloat, green: CGFloat, blue: CGFloat) -> String {
        let byte = { (v: CGFloat) in Int((min(max(v, 0), 1) * 255).rounded()) }
        return String(format: "#%02x%02x%02x", byte(red), byte(green), byte(blue))
    }
}
