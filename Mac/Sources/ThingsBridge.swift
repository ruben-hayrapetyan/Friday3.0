import AppKit
import OSAKit

/// Things 3, both ways (C108; the server's side is integrations/reminders.py Things), through Things' own AppleScript,
/// as Reminders goes through EventKit. Every twenty seconds the Mac app asks Friday whether Things is connected
/// (`reminder_writes` for kind things). Only then does it talk to Things, so macOS asks about Automation only after you
/// connect. It reads the open to-dos in Inbox, Today, Upcoming and Anytime (not Someday) while Things is open, at
/// most every ten minutes, and once at connect even if Things is closed; it ticks or unticks what you marked in Friday
/// while Things is open (until then they wait). Things missing from the Mac, macOS saying no, or Things not answering,
/// is sent, so the box says what to do.
@MainActor
final class ThingsBridge {
    nonisolated static let bundle = "com.culturedcode.ThingsMac"
    private static let openedKey = "thingsOpenedOnce"  // Friday has opened Things for this connection
    private var poll: Timer?
    private var busy = false
    private var lastRead: Date?  // or last tried, when it didn't answer
    private var lastSaid: Date?
    private var delivered = false  // Friday was sent a reading, for this connection

    func start() {
        poll = Timer.scheduledTimer(withTimeInterval: 20, repeats: true) { _ in
            _ = Task { @MainActor in await self.tick() }
        }
        Task { await tick() }
    }

    private var running: Bool {
        !NSRunningApplication.runningApplications(withBundleIdentifier: Self.bundle).isEmpty
    }

    private func tick() async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        guard let said = await Server.get("api/q/reminder_writes?kind=things") as? [String: Any] else { return }
        let wanted = said["wanted"] as? Bool == true
        // not connected, or connected again since: read afresh at once
        if !wanted || ThingsScript.afresh(unread: said["unread"] as? Bool == true, delivered: delivered) {
            lastRead = nil
            delivered = false
            UserDefaults.standard.removeObject(forKey: Self.openedKey)
        }
        guard wanted else { return }
        guard NSWorkspace.shared.urlForApplication(withBundleIdentifier: Self.bundle) != nil else {
            await tell(["missing": true])
            return
        }
        if ThingsScript.due(running: running, opened: UserDefaults.standard.bool(forKey: Self.openedKey), last: lastRead, now: Date()) {
            UserDefaults.standard.set(true, forKey: Self.openedKey)
            switch await ThingsScript.read() {
            case .read(let todos):
                if await Server.took("reminders_sync", ["kind": "things", "reminders": todos, "lists": ThingsScript.lists]) {
                    lastRead = Date()
                    lastSaid = nil
                    delivered = true
                }
            case .refused:
                await tell(["denied": true])
                return
            case .failed:  // said, and what you ticked still goes there
                lastRead = Date()
                await tell(["failed": true])
            }
        }
        guard running else { return }  // what waits for Things waits until it's open
        for job in said["jobs"] as? [[String: Any]] ?? [] {
            let answer = TestUser.isTest ? ThingsScript.refuse(job) : await ThingsScript.apply(job)
            if answer["id"] != nil { await Server.post("reminder_written", answer) }
        }
    }

    /// Said on the box, again every ten minutes in case it was cleared.
    private func tell(_ body: [String: Any]) async {
        guard lastSaid.map({ Date().timeIntervalSince($0) > 600 }) ?? true else { return }
        if await Server.took("reminders_sync", body.merging(["kind": "things"]) { a, _ in a }) { lastSaid = Date() }
    }
}

/// Things' AppleScript: the to-dos of its lists in one go each, and a to-do ticked by its id.
enum ThingsScript {
    static let lists = ["Inbox", "Today", "Upcoming", "Anytime"]
    static let refusal = "Friday Test never changes your Things"

    enum Reading {
        case read([[String: Any]])
        case refused  // macOS said no to Automation (-1743)
        case failed
    }

    /// Things' own ids for its lists, for a Things in another language, whose lists have other names.
    static let ids = ["Inbox": "TMInboxListSource", "Today": "TMTodayListSource", "Upcoming": "TMCalendarListSource",
                      "Anytime": "TMNextListSource"]

    /// Whether to read it now: while it's open, ten minutes after the last; closed, only the once, for a new connection
    /// (23 Dec, the audit: it was opened every time Friday was, and again each time you quit it).
    static func due(running: Bool, opened: Bool, last: Date?, now: Date) -> Bool {
        guard running || !opened else { return false }
        return last.map { now.timeIntervalSince($0) > 600 } ?? true
    }

    /// Whether to begin again as for a new connection: a reading was sent, and Friday has none (`unread`: disconnected
    /// and connected again between two looks here; 24 Dec, the audit). One Things hasn't given yet isn't that, or it
    /// would be opened every twenty seconds.
    static func afresh(unread: Bool, delivered: Bool) -> Bool {
        unread && delivered
    }

    static func read() async -> Reading {
        var seen = Set<String>()
        var out: [[String: Any]] = []
        for list in lists {
            let (answer, error) = await run(source(list))
            guard case .read(let found) = reading(answer, error: error, list: list) else {
                return reading(answer, error: error, list: list)
            }
            for todo in found where seen.insert(todo["id"] as? String ?? "").inserted { out.append(todo) }
        }
        return .read(out)
    }

    /// The script for one list: every to-do's facts asked of Things itself. Kept in a variable first they're a plain
    /// list, which has no names or dates to give, so not one to-do ever came (23 Dec, the audit: error -1728).
    static func source(_ list: String) -> String {
        let facts = "{id, name, notes, due date, activation date, status}"
        return """
        tell application id "\(ThingsBridge.bundle)"
            try
                return \(facts) of to dos of list "\(list)"
            on error number -1728
                return \(facts) of to dos of list id "\(ids[list] ?? list)"
            end try
        end tell
        """
    }

    /// What Things answered for a list: its to-dos; macOS's no to Automation (-1743; -1744, it would have to ask and
    /// can't now); anything else, an answer of another shape too, a failure, never no to-dos.
    static func reading(_ answer: NSAppleEventDescriptor?, error: [String: Any]?, list: String) -> Reading {
        guard let answer else { return [-1743, -1744].contains(number(error)) ? .refused : .failed }
        return answer.numberOfItems == 6 ? .read(todos(answer, list: list)) : .failed
    }

    static func number(_ error: [String: Any]?) -> Int? {
        (error?[OSAScriptErrorNumberKey] as? NSNumber)?.intValue
    }

    private static let line = DispatchQueue(label: "friday.things")

    /// Runs a script beside the window, one at a time, each with an AppleScript of its own, which is what lets it run
    /// off the main thread (23 Dec, the audit: the window stood still while macOS asked, or Things opened).
    static func run(_ source: String) async -> (NSAppleEventDescriptor?, [String: Any]?) {
        await withCheckedContinuation { done in
            line.async {
                let language = OSALanguageInstance(language: OSALanguage(forName: "AppleScript")!)  // macOS always has it
                let script = OSAScript(source: source, from: nil, languageInstance: language, using: [])
                var error: NSDictionary?
                let answer = script.executeAndReturnError(&error)
                done.resume(returning: (answer, answer == nil ? error as? [String: Any] ?? [:] : nil))
            }
        }
    }

    /// {ids, names, notes, deadlines, when dates, statuses} as Friday's to-dos: the open ones, Today's before Anytime's.
    static func todos(_ answer: NSAppleEventDescriptor, list: String) -> [[String: Any]] {
        guard answer.numberOfItems == 6, let ids = answer.atIndex(1), ids.numberOfItems > 0 else { return [] }
        var out: [[String: Any]] = []
        for i in 1 ... ids.numberOfItems {
            let field = { (n: Int) in answer.atIndex(n)?.atIndex(i) }
            guard let id = field(1)?.stringValue, field(6).map(open) ?? true else { continue }
            var todo: [String: Any] = ["id": id, "title": field(2)?.stringValue ?? "", "notes": field(3)?.stringValue ?? "",
                                       "list": list, "completed": false]
            if let due = field(4).flatMap(day) { todo["due"] = due }
            if let when = field(5).flatMap(day) { todo["when"] = when }
            out.append(todo)
        }
        return out
    }

    /// Things' statuses come back as its enumeration's codes: open is 'tdio' (completed 'tdcm', canceled 'tdcl').
    static func open(_ status: NSAppleEventDescriptor) -> Bool {
        if status.descriptorType == typeEnumerated { return status.enumCodeValue == code("tdio") }
        return (status.stringValue ?? "open") == "open"
    }

    static func code(_ four: String) -> FourCharCode {
        four.utf8.reduce(0) { $0 << 8 | FourCharCode($1) }
    }

    /// A date as Friday reads a day ("2026-11-20"), on this Mac's calendar; missing value is none.
    static func day(_ d: NSAppleEventDescriptor) -> String? {
        guard d.descriptorType == typeLongDateTime, let date = d.dateValue else { return nil }
        return RemindersPayload.due(Calendar.gregorian.dateComponents([.year, .month, .day], from: date))
    }

    static func refuse(_ job: [String: Any]) -> [String: Any] {
        guard let id = job["id"] as? Int else { return [:] }
        return ["id": id, "ok": false, "error": refusal]
    }

    static func apply(_ job: [String: Any]) async -> [String: Any] {
        guard let id = job["id"] as? Int else { return [:] }
        guard let which = job["external_id"] as? String, let op = job["op"] as? String,
              op == "done" || op == "reopen", which.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "-" }) else {
            return ["id": id, "ok": false, "error": "Friday's change didn't say which to-do"]
        }
        let source = """
        tell application id "\(ThingsBridge.bundle)"
            set status of to do id "\(which)" to \(op == "done" ? "completed" : "open")
        end tell
        """
        let (answer, error) = await run(source)
        guard answer != nil else {
            if number(error) == -1728 { return ["id": id, "ok": true] }  // deleted since
            return ["id": id, "ok": false, "error": error?[OSAScriptErrorMessageKey] as? String ?? "Things said no"]
        }
        return ["id": id, "ok": true]
    }
}
