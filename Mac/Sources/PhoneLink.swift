import Foundation

/// Friday on your iPhone, the Mac's side (C94, C143–C145, 9 Dec: "making an app to go with this and then somehow
/// linking it via icloud to the persons friday on their mac"). The phone and this Mac share one zone of records in
/// your iCloud's private database (a stand-in for it in tests: tests/phone/standin.py):
///
///     snapshot/<mac>   Snapshot   what the phone shows: the server's `phone_snapshot`, compressed; saved here
///                                 whenever it changes (its time aside)
///     command/<id>     Command    a change made on the phone, as a Friday command (`name`) and its `input` (JSON);
///                                 saved by the phone, run here once (its id is the Idempotency-Key), then deleted
///     result/<id>      Result     what came of it: `ok`, and Friday's words (`message`); saved here for the phone
///
/// Planning, rules and settings stay on the Mac: the server runs only what the phone may send (actor `phone`,
/// registry.PHONE_COMMANDS) and says why it won't the rest, which goes back as the Result's message.
struct LinkRecord: Equatable {
    var type: String
    var name: String
    var fields: [String: String]
}

/// Where the records are kept: iCloud (step 3), the stand-in over HTTP, or memory in the tests.
protocol RecordStore: AnyObject {
    func save(_ record: LinkRecord) async throws
    func delete(_ name: String) async throws
    /// Every record changed after `token` as it is now, oldest first; the names deleted after it; the token to ask
    /// with next time. A nil token is the zone's start.
    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?)
}

/// Friday's server on this Mac, as the link asks it.
protocol FridayAPI: AnyObject {
    func query(_ name: String) async -> Any?
    /// A change made on the phone, sent as the phone's (X-Friday-Client: phone) with its id: the server's status
    /// and answer, or nil when nothing answered.
    func send(_ command: String, _ input: [String: Any], once: String) async -> (status: Int, answer: Any?)?
}

final class PhoneLink {
    static let snapshotVersionKey = "version"
    private let store: RecordStore
    private let api: FridayAPI
    let mac: String
    private(set) var token: String?
    private var published: Data?  // the last snapshot saved, without its time: saved again only when this changes

    init(store: RecordStore, api: FridayAPI, mac: String) {
        self.store = store
        self.api = api
        self.mac = mac
    }

    /// One round: the phone's changes made, each answered, then what the phone shows saved if it changed.
    func round() async {
        await apply()
        await publish()
    }

    /// The phone's changes since the last round, run in the order they were made, each answered. One the server
    /// didn't answer (it was starting, or busy) stays, with every later one, for the next round: the token only moves
    /// past what's been answered. Returns how many were answered.
    @discardableResult
    func apply() async -> Int {
        guard let found = try? await store.changes(since: token) else { return 0 }
        if published == nil, let mine = found.records.first(where: { $0.name == "snapshot/\(mac)" }),
           let body = mine.fields["body"].flatMap(PhoneLink.unpacked),
           let saved = try? JSONSerialization.jsonObject(with: body) as? [String: Any] {
            published = PhoneLink.steady(saved)  // what this Mac saved before it was restarted: not saved again as new
        }
        var answered = 0
        for record in found.records where record.type == "Command" {
            guard let result = await run(record), (try? await store.save(result)) != nil else { return answered }
            try? await store.delete(record.name)
            answered += 1
        }
        token = found.token
        return answered
    }

    /// What came of one change, as its Result record; nil when the server didn't answer.
    func run(_ command: LinkRecord) async -> LinkRecord? {
        let id = PhoneLink.id(of: command.name)
        let name = command.fields["name"] ?? ""
        let input = command.fields["input"].flatMap { try? JSONSerialization.jsonObject(with: Data($0.utf8)) }
        guard let reply = await api.send(name, input as? [String: Any] ?? [:], once: id) else { return nil }
        let ok = reply.status == 200
        var fields = ["ok": ok ? "true" : "false", "message": PhoneLink.words(of: reply.answer, ok: ok), "command": name]
        if let answer = reply.answer as? [String: Any], let commandID = answer["command_id"] as? Int {
            fields["command_id"] = String(commandID)
        }
        return LinkRecord(type: "Result", name: "result/\(id)", fields: fields)
    }

    /// What the phone shows, saved when it changed since the last one saved (its time aside: made every round).
    @discardableResult
    func publish() async -> Bool {
        guard let snapshot = await api.query("phone_snapshot") as? [String: Any],
              let whole = try? JSONSerialization.data(withJSONObject: snapshot, options: [.sortedKeys]) else { return false }
        let key = PhoneLink.steady(snapshot)
        guard key != published, let body = PhoneLink.packed(whole) else { return false }
        let fields = [
            "version": "\(snapshot["version"] ?? "")", "generation": "\(snapshot["generation"] ?? "")",
            "made": snapshot["made"] as? String ?? "", "mac": mac, "body": body,
        ]
        guard (try? await store.save(LinkRecord(type: "Snapshot", name: "snapshot/\(mac)", fields: fields))) != nil
        else { return false }
        published = key
        return true
    }

    /// A snapshot without its time, the same bytes for the same snapshot: what says whether it changed.
    static func steady(_ snapshot: [String: Any]) -> Data? {
        var steady = snapshot
        steady["made"] = nil
        return try? JSONSerialization.data(withJSONObject: steady, options: [.sortedKeys])
    }

    /// A record's id: what follows its kind ("command/abc" → "abc").
    static func id(of name: String) -> String {
        name.firstIndex(of: "/").map { String(name[name.index(after: $0)...]) } ?? name
    }

    /// Friday's words for what happened: its message when done, its reason when refused, else a plain one.
    static func words(of answer: Any?, ok: Bool) -> String {
        let said = answer as? [String: Any]
        let result = said?["result"] as? [String: Any]
        if ok { return result?["message"] as? String ?? "Done" }
        if let message = said?["message"] as? String, !message.isEmpty {
            return withoutKeys(message, field: said?["field"] as? String)
        }
        return "Friday on your Mac couldn't do that"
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

    /// The snapshot as the phone reads it: deflated (raw, RFC 1951), then base64. A week's snapshot of 418 KB is
    /// about 14 KB so (9 Dec, measured on a user's data with 350 open to-dos).
    static func packed(_ data: Data) -> String? {
        (try? (data as NSData).compressed(using: .zlib))?.base64EncodedString()
    }

    static func unpacked(_ text: String) -> Data? {
        Data(base64Encoded: text).flatMap { try? ($0 as NSData).decompressed(using: .zlib) as Data }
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
}

/// The stand-in for iCloud (tests/phone/standin.py) over HTTP, for the tests and the simulator.
final class StandInStore: RecordStore {
    struct Refused: Error { let status: Int }
    let base: URL

    init(base: URL) {
        self.base = base
    }

    func save(_ record: LinkRecord) async throws {
        var request = URLRequest(url: base.appendingPathComponent("records"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "content-type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["type": record.type, "name": record.name,
                                                                        "fields": record.fields])
        try check(try await URLSession.shared.data(for: request).1)
    }

    func delete(_ name: String) async throws {
        var request = URLRequest(url: base.appendingPathComponent("records/\(name)"))
        request.httpMethod = "DELETE"
        let status = (try await URLSession.shared.data(for: request).1 as? HTTPURLResponse)?.statusCode ?? 0
        if status != 200 && status != 404 { throw Refused(status: status) }  // already gone is gone
    }

    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        var parts = URLComponents(url: base.appendingPathComponent("changes"), resolvingAgainstBaseURL: false)!
        parts.queryItems = [URLQueryItem(name: "since", value: token ?? "0")]
        let (data, response) = try await URLSession.shared.data(from: parts.url!)
        try check(response)
        let said = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let records = (said["records"] as? [[String: Any]] ?? []).map { found in
            LinkRecord(type: found["type"] as? String ?? "", name: found["name"] as? String ?? "",
                       fields: (found["fields"] as? [String: Any] ?? [:]).mapValues { "\($0)" })
        }
        return (records, said["deleted"] as? [String] ?? [], (said["token"] as? Int).map(String.init))
    }

    private func check(_ response: URLResponse) throws {
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status != 200 { throw Refused(status: status) }
    }
}
