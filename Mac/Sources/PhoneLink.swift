import Foundation

/// Friday on your iPhone, the Mac's side (C94, C143–C145, 9 Dec: "making an app to go with this and then somehow
/// linking it via icloud to the persons friday on their mac"): saves what the phone shows, and runs the changes made
/// there, through the zone of records the two share (LinkZone.swift).
///
/// Planning, rules and settings stay on the Mac: the server runs only what the phone may send (actor `phone`,
/// registry.PHONE_COMMANDS) and says why it won't the rest, which goes back as the Result's message.

/// Friday's server on this Mac, as the link asks it.
protocol FridayAPI: AnyObject {
    func query(_ name: String) async -> Any?
    /// A question the phone asks (PhoneLink.questions), with its input: the server's status and answer, or nil when
    /// nothing answered.
    func ask(_ name: String, _ input: [String: Any]) async -> (status: Int, answer: Any?)?
    /// A change made on the phone, sent as the phone's (X-Friday-Client: phone) with its id: the server's status
    /// and answer, or nil when nothing answered.
    func send(_ command: String, _ input: [String: Any], once: String) async -> (status: Int, answer: Any?)?
    /// Something the Mac app says itself (X-Friday-Client: mac), as its other reports (mac_sync): whether it was taken.
    func tell(_ command: String, _ input: [String: Any]) async -> Bool
}

/// How the link is going, as the Mac app says it for Settings → Phone (phone_link_report).
enum LinkReport: Equatable {
    case linked
    case unlinked(String)  // it can't link: why
    case failed(String)  // a round didn't go through: why

    var input: [String: Any] {
        switch self {
        case .linked: return ["state": "linked"]
        case .unlinked(let why): return ["state": "unlinked", "said": why]
        case .failed(let why): return ["state": "failed", "said": why]
        }
    }
}

/// Says how the link is going to Friday's server: when that changes, and every minute while it stays the same, so the
/// page knows the link still goes (the server calls three quiet minutes stopped). One not taken is said next round.
final class LinkReporter {
    static let every: TimeInterval = 60
    private let api: FridayAPI
    private(set) var last: (report: LinkReport, at: Date)?

    init(api: FridayAPI) {
        self.api = api
    }

    static func due(_ report: LinkReport, after last: (report: LinkReport, at: Date)?, now: Date) -> Bool {
        guard let last else { return true }
        return last.report != report || now.timeIntervalSince(last.at) >= every
    }

    @discardableResult
    func say(_ report: LinkReport, now: Date = Date()) async -> Bool {
        guard LinkReporter.due(report, after: last, now: now), await api.tell("phone_link_report", report.input)
        else { return false }
        last = (report, now)
        return true
    }
}

final class PhoneLink {
    static let snapshotVersionKey = "version"
    private let store: RecordStore
    private let api: FridayAPI
    let mac: String
    private(set) var token: String?
    private var published: Data?  // the last snapshot saved, without its time: saved again only when this changes
    private var publishedAt: Date?  // when it was: saved again, unchanged, after `heartbeat`
    var clock: () -> Date = Date.init
    var made: (([String: Any]) -> Void)?  // each snapshot it asked for, for the Mac's widgets too (GlanceWriter)
    /// Saved again this often though nothing changed, so the phone knows this Mac is there (13 Dec, the review: a
    /// quiet hour's unchanged plan read "As your Mac planned it at 2pm" with the Mac on); the phone says so after 15.
    static let heartbeat: TimeInterval = 10 * 60
    private(set) var failure: String?  // what kept the last round from going through, in the zone's words
    private(set) var phoneHere = false  // a phone has shown up: the zone it makes when it first opens is there

    /// How the last round went, as Settings → Phone says it; nothing while no phone has shown up (14 Dec: everyone's
    /// Friday would have said "Not linked", sending people to an app not yet in the App Store).
    var report: LinkReport? {
        guard phoneHere else { return nil }
        return failure.map(LinkReport.failed) ?? .linked
    }

    init(store: RecordStore, api: FridayAPI, mac: String) {
        self.store = store
        self.api = api
        self.mac = mac
    }

    /// One round, once a phone has shown up: the phone's changes made, each answered, then what the phone shows saved
    /// if it changed. Until one has, nothing is read or saved: a Mac without the iPhone app keeps nothing in iCloud.
    func round() async {
        guard await phoneShowedUp() else { return }
        await apply()
        await publish()
    }

    /// Whether a phone has shown up (14 Dec, the user: "When a phone shows up"): the zone, which the iPhone app makes
    /// when it first opens; asked each round until it's there, never made here.
    func phoneShowedUp() async -> Bool {
        if phoneHere { return true }
        failure = nil
        guard let there = await attempt({ try await self.store.hasZone() }) else { return false }
        phoneHere = there
        return there
    }

    /// The phone's changes since the last round, run in the order they were made, each answered. One the server
    /// didn't answer (it was starting, or busy) stays, with every later one, for the next round: the token only moves
    /// past what's been answered. Returns how many were answered.
    @discardableResult
    func apply() async -> Int {
        failure = nil  // each round says afresh how it went (it starts here)
        // a token refused (the zone made again by a phone): read from the start, every command still there (15 Dec)
        guard let found = await attempt({ try await self.store.changes(after: self.token) }) else { return 0 }
        if published == nil, let mine = found.records.first(where: { $0.name == "snapshot/\(mac)" }),
           let body = mine.fields["body"].flatMap(LinkZone.unpacked),
           let saved = try? JSONSerialization.jsonObject(with: body) as? [String: Any] {
            published = PhoneLink.steady(saved)  // what this Mac saved before it was restarted: not saved again as new
            publishedAt = clock()  // its heartbeat from here
        }
        var answered = 0
        for record in found.records where record.type == "Command" {
            guard let result = await run(record), await attempt({ try await self.store.save(result) }) != nil
            else { return answered }
            _ = await attempt { try await self.store.delete(record.name) }
            answered += 1
        }
        token = found.token
        return answered
    }

    /// The questions the phone may ask, each the server's query of that name (17 Dec, the user chose the Mac's Try
    /// elsewhere and Other ways for the phone): its answer goes back in the Result, packed; nothing is changed.
    static let questions: Set<String> = ["why_not", "other_way"]

    /// What came of one change, as its Result record; nil when the server didn't answer.
    func run(_ command: LinkRecord) async -> LinkRecord? {
        let id = LinkZone.id(of: command.name)
        let name = command.fields["name"] ?? ""
        let input = command.fields["input"].flatMap { try? JSONSerialization.jsonObject(with: Data($0.utf8)) }
        if PhoneLink.questions.contains(name) { return await answer(name, input as? [String: Any] ?? [:], id: id) }
        guard let reply = await api.send(name, input as? [String: Any] ?? [:], once: id) else { return nil }
        let ok = reply.status == 200
        var fields = ["ok": ok ? "true" : "false", "message": PhoneLink.words(of: reply.answer, ok: ok, command: name),
                      "command": name]
        if let answer = reply.answer as? [String: Any], let commandID = answer["command_id"] as? Int {
            fields["command_id"] = String(commandID)
        }
        // the change's place among the plan's changes: the phone shows it until a snapshot's plan has seen it (12 Dec)
        if let answer = reply.answer as? [String: Any], let generation = answer["generation"] as? Int {
            fields["generation"] = String(generation)
        }
        return LinkRecord(type: "Result", name: "result/\(id)", fields: fields)
    }

    /// A question's answer, as its Result: the server's answer packed in its message, or why it couldn't, in words. In
    /// the message, a field iCloud's Production schema has: a new field it refuses until the schema is deployed again.
    private func answer(_ name: String, _ input: [String: Any], id: String) async -> LinkRecord? {
        guard let reply = await api.ask(name, input) else { return nil }
        let packed = reply.status == 200 ? reply.answer.flatMap { try? JSONSerialization.data(withJSONObject: $0) }
            .flatMap(LinkZone.packed) : nil
        let message = packed ?? PhoneLink.words(of: reply.answer, ok: false, command: name)
        return LinkRecord(type: "Result", name: "result/\(id)",
                          fields: ["ok": packed != nil ? "true" : "false", "command": name, "message": message])
    }

    /// What the phone shows, saved when it changed since the last one saved (its time aside: made every round).
    @discardableResult
    func publish() async -> Bool {
        guard let snapshot = await api.query("phone_snapshot") as? [String: Any],
              let whole = try? JSONSerialization.data(withJSONObject: snapshot, options: [.sortedKeys]) else { return false }
        made?(snapshot)
        let key = PhoneLink.steady(snapshot)
        let due = publishedAt.map { clock().timeIntervalSince($0) >= PhoneLink.heartbeat } ?? true
        guard key != published || due, let body = LinkZone.packed(whole) else { return false }
        let fields = [
            "version": "\(snapshot["version"] ?? "")", "generation": "\(snapshot["generation"] ?? "")",
            "made": snapshot["made"] as? String ?? "", "mac": mac, "body": body,
        ]
        let saving = LinkRecord(type: "Snapshot", name: "snapshot/\(mac)", fields: fields)
        guard await attempt({ try await self.store.save(saving) }) != nil else { return false }
        published = key
        publishedAt = clock()
        return true
    }

    /// The zone's work; when it fails, what went wrong is kept in words for the report (the first, if more do).
    private func attempt<T>(_ work: () async throws -> T) async -> T? {
        do {
            return try await work()
        } catch {
            if failure == nil { failure = store.words(for: error) }
            return nil
        }
    }

    /// A snapshot without its time, the same bytes for the same snapshot: what says whether it changed.
    static func steady(_ snapshot: [String: Any]) -> Data? {
        var steady = snapshot
        steady["made"] = nil
        return try? JSONSerialization.data(withJSONObject: steady, options: [.sortedKeys])
    }

    /// Friday's words for what happened: its message when done, else what the Mac's pages say for that command
    /// (web/src/hooks/useCommand.ts SAID: "Added", "Marked done"); its reason when refused, else a plain one.
    static func words(of answer: Any?, ok: Bool, command: String = "") -> String {
        let said = answer as? [String: Any]
        let result = said?["result"] as? [String: Any]
        if ok {
            if let message = result?["message"] as? String, !message.isEmpty { return message }
            return PhoneLink.said[command] ?? sentence(command)
        }
        if let message = said?["message"] as? String, !message.isEmpty {
            return withoutKeys(message, field: said?["field"] as? String)
        }
        if let detail = said?["detail"] as? [[String: Any]], detail.contains(where: { $0["type"] as? String == "extra_forbidden" }) {
            // something this Friday doesn't know yet, from a newer phone (23 Dec, the audit: only that it couldn't)
            return "Update Friday on your Mac to do that from your iPhone"
        }
        return "Friday on your Mac couldn't do that"
    }

    /// The Mac's pages' words for a command done that said nothing itself (web/src/hooks/useCommand.ts SAID).
    static let said = [
        "add": "Added", "done": "Marked done", "drop": "Dropped", "edit": "Saved", "pin": "Pinned",
        "progress": "Progress saved", "reopen": "Reopened", "shove": "Shoved", "start": "Timer started",
        "stop": "Timer stopped", "unpin": "Unpinned",
    ]

    /// "late_accept" → "Late accept", as the pages say a command they have no words for; "Done" for none.
    static func sentence(_ command: String) -> String {
        let words = command.replacingOccurrences(of: "_", with: " ")
        return words.isEmpty ? "Done" : words.prefix(1).uppercased() + words.dropFirst()
    }

    /// A refusal's words without the name of what it's about in front, as the Mac's pages say them (web/src/api/
    /// client.ts withoutKeys): "command: that's done …" → "That's done …"; after "value: ", a setting's path too.
    static func withoutKeys(_ message: String, field: String?) -> String {
        var said = message
        if let field, !field.isEmpty {
            while said.hasPrefix("\(field): ") { said.removeFirst(field.count + 2) }
        }
        if field == "value", let path = said.range(of: "^[a-z_]+(\\.[a-z_]+)*: ", options: .regularExpression) {
            said.removeSubrange(path)
        }
        return said.isEmpty ? message : said.prefix(1).uppercased() + said.dropFirst()
    }

}

/// Friday's server on this Mac over its own HTTP API.
final class LocalFriday: FridayAPI {
    let base: URL

    init(base: URL) {
        self.base = base
    }

    func query(_ name: String) async -> Any? {
        var request = URLRequest(url: base.appendingPathComponent("api/q/\(name)"))
        request.timeoutInterval = 60  // a week's snapshot asks the Dock's question, slow on a big week
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }

    func ask(_ name: String, _ input: [String: Any]) async -> (status: Int, answer: Any?)? {
        var url = URLComponents(url: base.appendingPathComponent("api/q/\(name)"), resolvingAgainstBaseURL: false)
        url?.queryItems = input.keys.sorted().map { URLQueryItem(name: $0, value: "\(input[$0] ?? "")") }
        guard let asked = url?.url else { return nil }
        var request = URLRequest(url: asked)
        request.timeoutInterval = 180  // other ways are found by planning again: a minute or two on a big week
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode else { return nil }
        return (status, try? JSONSerialization.jsonObject(with: data))
    }

    func send(_ command: String, _ input: [String: Any], once: String) async -> (status: Int, answer: Any?)? {
        var request = URLRequest(url: base.appendingPathComponent("api/c/\(command)"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "content-type")
        request.setValue("phone", forHTTPHeaderField: "X-Friday-Client")
        request.setValue(once, forHTTPHeaderField: "Idempotency-Key")
        request.httpBody = try? JSONSerialization.data(withJSONObject: input)
        request.timeoutInterval = 30
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode else { return nil }
        return (status, try? JSONSerialization.jsonObject(with: data))
    }

    func tell(_ command: String, _ input: [String: Any]) async -> Bool {
        var request = URLRequest(url: base.appendingPathComponent("api/c/\(command)"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "content-type")
        request.setValue("mac", forHTTPHeaderField: "X-Friday-Client")
        request.httpBody = try? JSONSerialization.data(withJSONObject: input)
        request.timeoutInterval = 30
        guard let (_, response) = try? await URLSession.shared.data(for: request) else { return false }
        return (response as? HTTPURLResponse)?.statusCode == 200
    }
}
