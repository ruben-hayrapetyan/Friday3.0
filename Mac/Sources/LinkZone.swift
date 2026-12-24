import Foundation

/// The zone of records Friday on your iPhone and Friday on your Mac share in your iCloud's private database (C145), and
/// what both sides do with it: the Mac app (PhoneLink.swift) and the iPhone app (iPhone/) compile this same file.
///
///     snapshot/<mac>   Snapshot   what the phone shows: the server's `phone_snapshot`, packed; the Mac saves it
///     command/<id>     Command    a change made on the phone: a Friday command (`name`) and its `input` (JSON); the
///                                 phone saves it, the Mac runs it once (its id is the Idempotency-Key) and deletes it
///     result/<id>      Result     what came of it: `ok`, Friday's words (`message`), `command`; the Mac saves it, the
///                                 phone that made the change deletes it
///
/// A command's id ends in "@<mac>", the Mac whose plan it was made on: only that one runs it (23 Dec, the audit: with
/// Friday on two Macs, whichever read it first ran it against its own numbers). One without, an older phone's: any Mac.
/// It's in the id as iCloud's Production schema refuses a field it doesn't have, and an older Mac an input it doesn't.
struct LinkRecord: Equatable {
    var type: String
    var name: String
    var fields: [String: String]
    var at: Date? = nil  // when iCloud got it, as it says for each record; none from the stand-in

    static func == (a: LinkRecord, b: LinkRecord) -> Bool { a.type == b.type && a.name == b.name && a.fields == b.fields }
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
    /// Whether what went wrong is that the zone isn't there any more (Friday's data deleted in iCloud's settings).
    func gone(_ error: Error) -> Bool
    /// Whether it's this record the zone won't take, however often it's asked: the rest may still go.
    func refuses(_ error: Error) -> Bool
}

extension RecordStore {
    func words(for error: Error) -> String { "The link's records can't be reached right now." }
    func hasZone() async throws -> Bool { true }  // the stand-in's and memory's: always there
    func passing(_ error: Error) -> Bool { true }  // the stand-in's: a token it doesn't know reads from its start
    func gone(_ error: Error) -> Bool { false }
    func refuses(_ error: Error) -> Bool { false }

    /// What changed after `token`, as `changes(since:)`; a token the zone refuses is dropped and the zone read from its
    /// start, as on a first launch. Kept, it was refused every round, and the iPhone said "Can't reach iCloud" for
    /// good (15 Dec, the user: "my friday app can't connect to my macbook anymore", most likely the token kept by the
    /// Xcode build, on iCloud's Development side, refused on the Production side once TestFlight's build replaced it).
    /// A zone made again (its iCloud data deleted, a test's zone dropped) refuses the token it gave out before too.
    func changes(after token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        do {
            return try await changes(since: token)
        } catch where token != nil && !passing(error) && !gone(error) {  // (a zone that's gone has no start)
            return try await changes(since: nil)
        }
    }
}

enum LinkZone {
    /// A record's id: what follows its kind ("command/abc" → "abc").
    static func id(of name: String) -> String {
        name.firstIndex(of: "/").map { String(name[name.index(after: $0)...]) } ?? name
    }

    /// The Mac a command is for: what follows "@" in its id; none in an older phone's.
    static func mac(of id: String) -> String? {
        id.lastIndex(of: "@").map { String(id[id.index(after: $0)...]) }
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

/// The zone's rounds, one at a time (13 Dec: two at once crashed the phone). Asked while one runs, there's one more after
/// it, for all who asked meanwhile, and each waits for that one: the round that was running may have read the zone
/// already (23 Dec, the audit: the phone's push came back at once and iOS put Friday to sleep with the old plan; the
/// Mac's was dropped, and its change waited for the next 15 seconds).
@MainActor
final class Rounds {
    private final class Asker {
        var waiting: CheckedContinuation<Void, Never>?
        func go() { waiting?.resume(); waiting = nil }
    }

    private(set) var going = false
    private var asked: [Asker] = []

    /// A round that begins after this is asked, waited for, but no longer than `seconds` (one that hangs goes on alone).
    /// It isn't the asker's: a window closed doesn't stop it for the others.
    func run(within seconds: Double? = nil, _ round: @escaping @MainActor () async -> Void) async {
        let me = Asker()
        await withCheckedContinuation { waiting in
            me.waiting = waiting
            asked.append(me)
            if let seconds {
                Task {
                    try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
                    me.go()
                }
            }
            guard !going else { return }
            going = true
            Task {
                while !asked.isEmpty {
                    let these = asked
                    asked = []
                    await round()
                    these.forEach { $0.go() }
                }
                going = false
            }
        }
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
