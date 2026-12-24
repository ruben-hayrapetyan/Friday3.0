import AppKit
import EventKit

/// Apple Reminders, both ways (C100; the server's side is integrations/reminders.py). Every twenty seconds the Mac app
/// asks Friday whether Reminders is connected (`reminder_writes`). Only once it is does it ask macOS for your reminders,
/// so no one who never connects it is asked. Then it sends your open reminders (`reminders_sync`) when you connect it,
/// whenever Reminders changes and every ten minutes; and makes what you marked done or opened again in Friday, each
/// answered (`reminder_written`). macOS saying no is sent too, so the box in Settings says where to allow it.
@MainActor
final class RemindersBridge {
    private let store = EKEventStore()
    private var poll: Timer?
    private var busy = false
    private var watching = false
    /// macOS asks only once; after a no (or a switch turned off) only System Settings can allow it, which the box in
    /// Settings links to.
    private lazy var access = StoreAccess(
        status: { EKEventStore.authorizationStatus(for: .reminder) },
        ask: { [store] in
            NSApp.activate()  // its question comes up in front, not behind another app's window
            return await withCheckedContinuation { done in
                store.requestFullAccessToReminders { granted, _ in done.resume(returning: granted) }
            }
        },
        reset: { [store] in store.reset() })
    private var pending: Task<Void, Never>?
    private var lastSent: (body: Data, at: Date)?

    func start() {
        poll = Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { _ in
            _ = Task { @MainActor in await self.tick() }
        }
        Task { await tick() }
    }

    private func tick() async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        guard let said = await Server.get("api/q/reminder_writes") as? [String: Any] else { return }
        guard said["wanted"] as? Bool == true else {
            lastSent = nil  // connected again later: sent afresh at once
            return
        }
        let may = await access.allowed()
        lastSent = RemindersPayload.still(lastSent, allowed: may, unread: said["unread"] as? Bool == true)
        guard may else {
            if access.refused, MacAppBox.lacks("denied", said) { await Server.took("reminders_sync", ["denied": true]) }
            return
        }
        if !watching { watch() }
        if lastSent == nil { await send() }
        for job in said["jobs"] as? [[String: Any]] ?? [] {
            let answer = TestUser.isTest ? ReminderWriter.refuse(job) : ReminderWriter.apply(job, in: store)
            if answer["id"] != nil { await Server.post("reminder_written", answer) }
        }
    }

    private func watch() {
        watching = true
        NotificationCenter.default.addObserver(forName: .EKEventStoreChanged, object: store, queue: .main) { _ in
            MainActor.assumeIsolated { self.soon() }
        }
        Timer.scheduledTimer(withTimeInterval: 10 * 60, repeats: true) { _ in
            MainActor.assumeIsolated { self.soon() }
        }
    }

    /// A burst of changes (iCloud syncing your lists) sends once, two seconds after the last.
    private func soon() {
        pending?.cancel()
        pending = Task {
            try? await Task.sleep(for: .seconds(2))
            if !Task.isCancelled { await send() }
        }
    }

    private func send() async {
        let lists = store.calendars(for: .reminder)
        let predicate = store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: lists)
        let read: [String: Any]? = await withCheckedContinuation { done in
            store.fetchReminders(matching: predicate) { done.resume(returning: RemindersPayload.body(found: $0, lists: lists)) }
        }
        guard let body = read else { return }  // it couldn't be read now: at the next change, or in ten minutes
        let now = Date()
        // the same as last time, within the hour: nothing to say
        // The body itself, not its hashValue: Data's hash reads only its length and first 80 bytes, which are the
        // same header here, so an event moved an hour counted as nothing changed (audit, 12 Nov).
        let sent = (try? JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])) ?? Data()
        if let lastSent, MacPayload.unchanged(sent, since: lastSent, now: now) { return }
        if await Server.took("reminders_sync", body) { lastSent = (sent, now) }
    }
}

/// The box of an app on this Mac (Reminders, Things) in Settings, as `reminder_writes` says it.
enum MacAppBox {
    /// Whether it doesn't say now what keeps the app from being read ("denied", "missing", "failed"), so that's said:
    /// connecting again clears the box (24 Dec, the audit: said again only every ten minutes, a refusal left it at
    /// "Reading for the first time…" till then).
    static func lacks(_ trouble: String, _ said: [String: Any]) -> Bool { said["problem"] as? String != trouble }
}

/// What `reminders_sync` takes for one reminder (api/commands.py MacReminder) and for your lists (MacList). A list is
/// known by its calendarIdentifier, which stays when you rename it, so the switch you set for it in Settings stays too.
enum RemindersPayload {
    /// What EventKit found, to send; nil when it found nothing out (23 Dec, the audit: sent as no reminders at all, it
    /// marked every one of them done in Friday).
    static func body(found: [EKReminder]?, lists: [EKCalendar]) -> [String: Any]? {
        found.map { body(reminders: $0.map(reminder), lists: lists) }
    }

    /// What was last sent, while it still stands: not once macOS says no (allowed again, it's sent afresh), nor when
    /// Friday has no reading of them (`unread`: disconnected and connected again between two looks here), or it waited up
    /// to an hour for something in Reminders to change (24 Dec, the audit).
    static func still<T>(_ sent: T?, allowed: Bool, unread: Bool) -> T? {
        allowed && !unread ? sent : nil
    }

    static func body(reminders: [[String: Any]], lists: [EKCalendar]) -> [String: Any] {
        ["reminders": reminders, "lists": lists.map(list)]
    }

    static func list(_ c: EKCalendar) -> [String: Any] {
        ["id": c.calendarIdentifier, "title": c.title]
    }

    static func reminder(_ r: EKReminder) -> [String: Any] {
        var out: [String: Any] = [
            "id": r.calendarItemIdentifier,
            "title": r.title ?? "",
            "notes": r.notes ?? "",
            "list": r.calendar?.title ?? "",
            "list_id": r.calendar?.calendarIdentifier ?? "",
            "completed": r.isCompleted,
        ]
        if let due = r.dueDateComponents.flatMap(due) { out["due"] = due }
        if let url = r.url?.absoluteString { out["url"] = url }
        return out
    }

    /// A reminder's due as Friday reads it: "2026-11-20" for a whole day; at a time, "2026-11-20T17:00:00-05:00", with
    /// whose 5pm it is (24 Dec, the audit: New York's was read as Vienna's there, six hours early), or, for one that's
    /// 5pm wherever you are, "2026-11-20T17:00".
    static func due(_ parts: DateComponents) -> String? {
        guard let year = parts.year, let month = parts.month, let day = parts.day else { return nil }
        let date = String(format: "%04d-%02d-%02d", year, month, day)
        guard let hour = parts.hour else { return date }
        if let zone = parts.timeZone {
            var there = Calendar(identifier: .gregorian)
            there.timeZone = zone
            let at = DateComponents(year: year, month: month, day: day, hour: hour, minute: parts.minute ?? 0)
            if let moment = there.date(from: at) { return MacPayload.timestamp(moment, zone: zone) }
        }
        return date + String(format: "T%02d:%02d", hour, parts.minute ?? 0)
    }
}

/// A change Friday asks of one reminder (api/commands.py ReminderJob): ticked off, or opened again.
enum ReminderWriter {
    static let refusal = "Friday Test never changes this Mac's reminders"

    static func refuse(_ job: [String: Any]) -> [String: Any] {
        guard let id = job["id"] as? Int else { return [:] }
        return ["id": id, "ok": false, "error": refusal]
    }

    static func apply(_ job: [String: Any], in store: EKEventStore) -> [String: Any] {
        guard let id = job["id"] as? Int else { return [:] }
        guard let which = job["external_id"] as? String, let op = job["op"] as? String else {
            return ["id": id, "ok": false, "error": "Friday's change didn't say which reminder"]
        }
        guard let reminder = store.calendarItem(withIdentifier: which) as? EKReminder else {
            return ["id": id, "ok": true]  // deleted in Reminders since: nothing left to change
        }
        return apply(op, to: reminder, id: id) { try store.save($0, commit: true) }
    }

    /// The change itself, saved by `save`; the answer for `reminder_written`.
    static func apply(_ op: String, to reminder: EKReminder, id: Int, save: (EKReminder) throws -> Void) -> [String: Any] {
        let done = op == "done"
        guard done || op == "reopen" else { return ["id": id, "ok": false, "error": "Friday asked for \(op)"] }
        if reminder.isCompleted == done { return ["id": id, "ok": true] }  // already so
        reminder.isCompleted = done
        do {
            try save(reminder)
            return ["id": id, "ok": true]
        } catch {
            reminder.isCompleted = !done
            return ["id": id, "ok": false, "error": error.localizedDescription]
        }
    }
}
