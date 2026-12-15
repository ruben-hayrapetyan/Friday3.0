import Foundation

/// The zone of records Friday on your iPhone and Friday on your Mac share in your iCloud's private database (C145), and
/// what both sides do with it: the Mac app (PhoneLink.swift) and the iPhone app (iPhone/) compile this same file.
///
///     snapshot/<mac>   Snapshot   what the phone shows: the server's `phone_snapshot`, packed; the Mac saves it
///     command/<id>     Command    a change made on the phone: a Friday command (`name`) and its `input` (JSON); the
///                                 phone saves it, the Mac runs it once (its id is the Idempotency-Key) and deletes it
///     result/<id>      Result     what came of it: `ok`, Friday's words (`message`), `command`; the Mac saves it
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
    /// What went wrong with the zone, in words for Settings → Phone ("This Mac isn't online.").
    func words(for error: Error) -> String
    /// Whether the zone is there, asked without making it: the iPhone app makes it when it first opens, so until it is
    /// no phone has shown up, and the Mac saves nothing in iCloud (14 Dec, the user: "When a phone shows up").
    func hasZone() async throws -> Bool
    /// Whether what went wrong passes by itself (offline, signed out, iCloud busy or full): the next round asks the
    /// same again. Anything else may be the token itself, refused (`changes(after:)`).
    func passing(_ error: Error) -> Bool
}

extension RecordStore {
    func words(for error: Error) -> String { "The link's records can't be reached right now." }
    func hasZone() async throws -> Bool { true }  // the stand-in's and memory's: always there
    func passing(_ error: Error) -> Bool { true }  // the stand-in's: a token it doesn't know reads from its start

    /// What changed after `token`, as `changes(since:)`; a token the zone refuses is dropped and the zone read from its
    /// start, as on a first launch. Kept, it was refused every round, and the iPhone said "Can't reach iCloud" for
    /// good (15 Dec, the user: "my friday app can't connect to my macbook anymore", most likely the token kept by the
    /// Xcode build, on iCloud's Development side, refused on the Production side once TestFlight's build replaced it).
    /// A zone made again (its iCloud data deleted, a test's zone dropped) refuses the token it gave out before too.
    func changes(after token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        do {
            return try await changes(since: token)
        } catch where token != nil && !passing(error) {
            return try await changes(since: nil)
        }
    }
}

enum LinkZone {
    /// A record's id: what follows its kind ("command/abc" → "abc").
    static func id(of name: String) -> String {
        name.firstIndex(of: "/").map { String(name[name.index(after: $0)...]) } ?? name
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

/// The stand-in for iCloud (tests/phone/standin.py) over HTTP, for the tests and the simulator.
final class StandInStore: RecordStore {
    struct Refused: Error { let status: Int }
    let base: URL

    init(base: URL) {
        self.base = base
    }

    func words(for error: Error) -> String {
        (error as? Refused).map { "The stand-in for iCloud answered \($0.status)." } ?? "The stand-in for iCloud can't be reached."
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
