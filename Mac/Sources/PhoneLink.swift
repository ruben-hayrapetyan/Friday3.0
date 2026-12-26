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
    /// A change made on the phone, sent as the phone's (X-Friday-Client: phone) with its id, and the time zone its times
    /// are in when the phone said it (X-Friday-Zone): the server's status and answer, or nil when nothing answered.
    func send(_ command: String, _ input: [String: Any], once: String, zone: String?) async -> (status: Int, answer: Any?)?
    /// What a page of the phone's reads, by its path ("/api/q/load?weeks=8"), as the Mac's own pages ask it; with a body,
    /// posted: the status, and the answer as it was written. Nil when nothing answered.
    func look(_ path: String, _ body: [String: Any]?) async -> (status: Int, body: String)?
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
    private var answers: [String: Date] = [:]  // the answers in the zone, by name: when each got there
    private let asked = Questions()
    private let pages = Questions()  // the pages' own turn: other ways take the planner minutes (26 Dec)
    private(set) var failure: String?  // what kept the last round from going through, in the zone's words
    private(set) var phoneHere = false  // a phone has shown up: the zone it makes when it first opens is there

    /// How the last round went, as Settings → Phone says it; nothing while no phone has shown up (14 Dec: everyone's
    /// Friday would have said "Not linked", sending people to an app not yet in the App Store).
    var report: LinkReport? {
        guard phoneHere else { return nil }
        return failure.map(LinkReport.failed) ?? .linked
    }

    private let was: (mac: String, at: Date)?  // the Mac this one was set up from, and when (PhoneLinkService.movedFrom)
    private var heardAgain = false
    private var tried: [String: Int] = [:]  // how often each change tripped the server, by name (`run`)

    init(store: RecordStore, api: FridayAPI, mac: String, was: (mac: String, at: Date)? = nil) {
        self.store = store
        self.api = api
        self.mac = mac
        self.was = was
    }

    /// One round, once a phone has shown up: the phone's changes made, each answered, then what the phone shows saved
    /// if it changed; its questions are answered beside the rounds. Until one has, nothing is read or saved: a Mac without
    /// the iPhone app keeps nothing in iCloud; nor once the zone is gone (Friday's data deleted in iCloud's settings):
    /// anything saved would make it again, for no phone.
    func round() async {
        guard await phoneShowedUp() else { return }
        await apply()
        guard phoneHere else { return }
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
    /// past what's been answered. One made on another Mac's plan is left for that Mac (LinkZone), unless this one was set
    /// up from it and it hasn't been heard since (`replaces`). Returns how many were answered; questions aren't among them.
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
        for record in found.records where record.type == "Result" { answers[record.name] = record.at ?? clock() }
        for name in found.deleted { answers[name] = nil }
        let old = replaces(found.records)
        var answered = 0
        var questions: [LinkRecord] = [], pagesAsk: [LinkRecord] = []
        for record in found.records where record.type == "Command" {
            guard [nil, mac, old].contains(LinkZone.mac(of: record.name)) else { continue }
            if record.fields["name"] == PhonePage.name {
                pagesAsk.append(record)
                continue
            }
            if PhoneLink.questions.contains(record.fields["name"] ?? "") {
                questions.append(record)
                continue
            }
            guard let result = await run(record), await attempt({ try await self.store.save(result) }) != nil
            else { return answered }
            _ = await attempt { try await self.store.delete(record.name) }
            answered += 1
        }
        token = found.token
        await clear()
        await asked.take(questions, withdrawn: found.deleted) { await self.answer($0) }
        await pages.take(pagesAsk, withdrawn: found.deleted) { await self.answer($0) }
        return answered
    }

    /// The Mac this one was set up from (Migration Assistant, a backup), while that one hasn't saved its plan since: what
    /// waits for it is made here, where its data and numbers are now (24 Dec, the audit: nothing ever made it). Once it's
    /// heard again its numbers are its own, and so for good: its later plan is in the zone. One whose time iCloud doesn't
    /// say may be from now.
    private func replaces(_ records: [LinkRecord]) -> String? {
        guard let was, !heardAgain else { return nil }
        heardAgain = records.contains { $0.name == "snapshot/\(was.mac)" && ($0.at.map { $0 > was.at } ?? true) }
        return heardAgain ? nil : was.mac
    }

    /// How long an answer waits for its phone, seconds: each phone takes out its own (23 Dec), so one that's gone leaves
    /// its own behind.
    static let kept: TimeInterval = 3 * 86_400

    private func clear() async {
        for (name, at) in answers where clock().timeIntervalSince(at) > PhoneLink.kept {
            if (try? await store.delete(name)) != nil { answers[name] = nil }
        }
    }

    /// The questions the phone may ask, each the server's query of that name (17 Dec, the user chose the Mac's Try
    /// elsewhere and Other ways for the phone): its answer goes back in the Result, packed; nothing is changed.
    static let questions: Set<String> = ["why_not", "other_way"]

    /// After this, seconds, nobody waits for a question's answer any more (the phone gives up after four minutes).
    static let stale: TimeInterval = 5 * 60

    /// Once the questions found so far are answered: for whoever ends after a round (the tests, tools/PhoneLinkRound).
    func answered() async {
        await asked.finish()
        await pages.finish()
    }

    /// How often a change that trips the server is asked before it's refused.
    static let tries = 4
    static let tripped = "Friday on your Mac couldn't do that just now. Try it again in a minute."

    /// What came of one change, as its Result record; nil when the server didn't answer, or tripped (another write held
    /// its data, say): asked again next round, the same once, a few times before it's refused, as the ones after it wait
    /// (24 Dec, the audit: a moment's trouble undid what was done on the phone).
    func run(_ command: LinkRecord) async -> LinkRecord? {
        let id = LinkZone.id(of: command.name)
        let name = command.fields["name"] ?? ""
        var input = PhoneLink.input(of: command)
        // the zone its times are in comes in its input, where iCloud's schema takes it: no field of the command's own
        let zone = input.removeValue(forKey: "zone") as? String
        guard let reply = await api.send(name, input, once: id, zone: zone) else { return nil }
        let trips = reply.status >= 500 ? (tried[id] ?? 0) + 1 : 0
        tried[id] = trips == 0 || trips >= PhoneLink.tries ? nil : trips
        if tried[id] != nil { return nil }
        let ok = reply.status == 200
        // a trip's own words send you to a Settings page the phone doesn't have
        let message = trips > 0 ? PhoneLink.tripped : PhoneLink.words(of: reply.answer, ok: ok, command: name)
        var fields = ["ok": ok ? "true" : "false", "message": message, "command": name]
        if let answer = reply.answer as? [String: Any], let commandID = answer["command_id"] as? Int {
            fields["command_id"] = String(commandID)
        }
        // the change's place among the plan's changes: the phone shows it until a snapshot's plan has seen it (12 Dec)
        if let answer = reply.answer as? [String: Any], let generation = answer["generation"] as? Int {
            fields["generation"] = String(generation)
        }
        return LinkRecord(type: "Result", name: "result/\(id)", fields: fields)
    }

    private static func input(of command: LinkRecord) -> [String: Any] {
        command.fields["input"].flatMap { try? JSONSerialization.jsonObject(with: Data($0.utf8)) } as? [String: Any] ?? [:]
    }

    /// A question answered, its Result saved: the server's answer packed in its message, or why it couldn't, in words. In
    /// the message, a field iCloud's Production schema has: a new field it refuses until the schema is deployed again.
    /// False when it's to be asked again next round: the server isn't there, or iCloud didn't take the answer.
    private func answer(_ question: LinkRecord) async -> Bool {
        let id = LinkZone.id(of: question.name)
        let name = question.fields["name"] ?? ""
        if let at = question.at, clock().timeIntervalSince(at) > PhoneLink.stale {  // the Mac was asleep: nobody waits now
            return (try? await store.delete(question.name)) != nil
        }
        let input = PhoneLink.input(of: question)
        let asking = name == PhonePage.name ? await PhonePage.answer(input, once: id, api) : await api.ask(name, input)
        guard let reply = asking else { return false }
        let packed = reply.status == 200 ? reply.answer.flatMap { try? JSONSerialization.data(withJSONObject: $0) }
            .flatMap(LinkZone.packed) : nil
        let message = packed ?? (reply.status >= 500 ? PhoneLink.tripped : PhoneLink.words(of: reply.answer, ok: false, command: name))
        let result = LinkRecord(type: "Result", name: "result/\(id)",
                                fields: ["ok": packed != nil ? "true" : "false", "command": name, "message": message])
        guard (try? await store.save(result)) != nil else { return false }
        try? await store.delete(question.name)
        return true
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
            if store.gone(error) {  // as before any phone, until one makes the zone again: then all of it anew
                phoneHere = false
                token = nil
                published = nil
                publishedAt = nil
                answers = [:]
            }
            return nil
        }
    }

    /// A snapshot without what changes with the clock alone, the same bytes for the same snapshot: what says whether it
    /// changed. Its time, how long each timer has run (the phone counts from its start), and of what's on now all but the
    /// block and the next (23 Dec, the audit: with a timer running it was saved every minute, each waking the phone).
    /// What the server's changes in a minute: tests/commands/test_phone_link.py, a minute apart.
    static func steady(_ snapshot: [String: Any]) -> Data? {
        var steady = snapshot
        steady["made"] = nil
        steady["made_utc"] = nil
        let still = { (timer: Any?) -> Any? in  // one with no start said has only its count to be drawn from
            guard let timer = timer as? [String: Any], timer["started"] is String else { return timer }
            return timer.filter { $0.key != "minutes" && $0.key != "elapsed_s" }
        }
        steady["timer"] = still(snapshot["timer"])
        steady["alongside"] = (snapshot["alongside"] as? [Any])?.compactMap(still)
        steady["now"] = (snapshot["now"] as? [String: Any])?.filter { $0.key == "current" || $0.key == "next" }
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

/// What a page behind the phone's eye asks (26 Dec, the user, of Projects, Rules, Insights and Settings: "Behind the eye,
/// top left"): the Mac's own pages, on the phone. One trip through iCloud carries the changes made there (`do`: each a
/// command and its input), if any, and then all that the page shows (`ask`: Friday's questions, by path). Each answer goes
/// back as the server here wrote it, a text of JSON: read and written again, its lists by name lost their order.
enum PhonePage {
    static let name = "page"
    /// The most the answers of one trip may weigh, packed: iCloud takes a record of 1 MB.
    static let most = 700_000

    static func answer(_ input: [String: Any], once: String, _ api: FridayAPI) async -> (status: Int, answer: Any?)? {
        var did: [[String: Any]] = []
        for (index, change) in (input["do"] as? [[String: Any]] ?? []).enumerated() {  // in the order they were made there
            let command = change["name"] as? String ?? ""
            guard isName(command) else { did.append(said(404)); continue }
            guard let reply = await api.send(command, change["input"] as? [String: Any] ?? [:],
                                             once: index == 0 ? once : "\(once)+\(index)", zone: nil) else { return nil }
            did.append(said(reply.status, text(reply.answer)))
        }
        let asks = (input["ask"] as? [[String: Any]] ?? []).map { ($0["path"] as? String ?? "", $0["body"] as? [String: Any]) }
        let answers = await withTaskGroup(of: (Int, (status: Int, body: String)?).self) { group in
            for (index, (path, body)) in asks.enumerated() {
                group.addTask { (index, isQuestion(path) ? await api.look(path, body) : (404, "null")) }
            }
            return await group.reduce(into: [Int: (status: Int, body: String)]()) { found, one in found[one.0] = one.1 }
        }
        guard answers.count == asks.count else { return nil }  // the server went meanwhile: all of it next round
        var weighs = 0
        let told = asks.indices.map { index -> [String: Any] in
            let one = answers[index]!
            let size = LinkZone.packed(Data(one.body.utf8))?.count ?? .max
            guard size <= most - weighs else { return said(413, text(["message": tooMuch])) }
            weighs += size
            return said(one.status, one.body)
        }
        return (200, ["did": did, "answers": told])
    }

    static let tooMuch = "That's too much to show on your iPhone. Open it in Friday on your Mac."

    static func text(_ answer: Any?) -> String {
        answer.flatMap { try? JSONSerialization.data(withJSONObject: $0, options: .fragmentsAllowed) }
            .map { String(decoding: $0, as: UTF8.self) } ?? "null"
    }

    private static func said(_ status: Int, _ body: String = "null") -> [String: Any] { ["status": status, "body": body] }

    private static func isName(_ word: any StringProtocol) -> Bool {
        !word.isEmpty && word.allSatisfy { $0 == "_" || ($0.isASCII && ($0.isLowercase || $0.isNumber)) }
    }

    /// One of Friday's questions ("/api/q/load?weeks=8") and nothing else on this Mac.
    static func isQuestion(_ path: String) -> Bool {
        let asks = "/api/q/"
        return path.hasPrefix(asks) && isName(path.dropFirst(asks.count).prefix { $0 != "?" })
    }
}

/// The phone's questions, answered one at a time beside the rounds: the planner takes a minute or two over other ways, and
/// a round that waited for it made no change and saved no plan meanwhile (23 Dec, the audit). One the server didn't answer
/// stays for the next round.
private actor Questions {
    private var waiting: [LinkRecord] = []
    private var current: String?  // the one being answered
    private var going: Task<Void, Never>?

    func take(_ found: [LinkRecord], withdrawn: [String], _ answer: @escaping (LinkRecord) async -> Bool) {
        waiting.removeAll { withdrawn.contains($0.name) }  // given up on the phone
        if let current, withdrawn.contains(current) { self.current = nil }
        waiting += found.filter { new in new.name != current && !waiting.contains { $0.name == new.name } }
        guard going == nil, !waiting.isEmpty else { return }
        going = Task {
            while !waiting.isEmpty {
                let question = waiting.removeFirst()
                current = question.name
                let done = await answer(question)
                let wanted = current == question.name
                current = nil
                if !done {
                    if wanted { waiting.insert(question, at: 0) }
                    break
                }
            }
            going = nil
        }
    }

    func finish() async { await going?.value }
}

/// Friday's server on this Mac over its own HTTP API.
final class LocalFriday: FridayAPI {
    private let address: () -> URL
    private var base: URL { address() }

    /// `base` is asked for each time: Friday's server may have had to move to another port since (24 Dec, the audit: the
    /// iPhone's link kept asking the old one).
    init(base: @autoclosure @escaping () -> URL) {
        address = base
    }

    func query(_ name: String) async -> Any? {
        var request = URLRequest(url: base.appendingPathComponent("api/q/\(name)"))
        request.timeoutInterval = 60  // a week's snapshot asks the Dock's question, slow on a big week
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }

    /// How long a question may take, seconds: other ways are found by planning again, a minute or two on a big week.
    static var thinks: TimeInterval = 180

    func ask(_ name: String, _ input: [String: Any]) async -> (status: Int, answer: Any?)? {
        var url = URLComponents(url: base.appendingPathComponent("api/q/\(name)"), resolvingAgainstBaseURL: false)
        url?.queryItems = input.keys.sorted().map { URLQueryItem(name: $0, value: "\(input[$0] ?? "")") }
        guard let asked = url?.url else { return nil }
        var request = URLRequest(url: asked)
        request.timeoutInterval = LocalFriday.thinks
        do {
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let status = (response as? HTTPURLResponse)?.statusCode else { return nil }
            return (status, try? JSONSerialization.jsonObject(with: data))
        } catch URLError.timedOut {  // it's there, only slow: said, not asked again every round (23 Dec, the audit)
            return (504, ["message": "Friday on your Mac took too long to work that out. Try again."])
        } catch {
            return nil
        }
    }

    func send(_ command: String, _ input: [String: Any], once: String, zone: String?) async -> (status: Int, answer: Any?)? {
        var request = URLRequest(url: base.appendingPathComponent("api/c/\(command)"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "content-type")
        request.setValue("phone", forHTTPHeaderField: "X-Friday-Client")
        request.setValue(once, forHTTPHeaderField: "Idempotency-Key")
        if let zone { request.setValue(zone, forHTTPHeaderField: "X-Friday-Zone") }
        request.httpBody = try? JSONSerialization.data(withJSONObject: input)
        request.timeoutInterval = 30
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode else { return nil }
        return (status, try? JSONSerialization.jsonObject(with: data))
    }

    func look(_ path: String, _ body: [String: Any]?) async -> (status: Int, body: String)? {
        guard let url = URL(string: path, relativeTo: base) else { return (404, "null") }
        var request = URLRequest(url: url)
        request.timeoutInterval = 60
        request.setValue("phone", forHTTPHeaderField: "X-Friday-Client")
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "content-type")
            request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        }
        do {
            let (data, response) = try await URLSession.shared.data(for: request)
            guard let status = (response as? HTTPURLResponse)?.statusCode else { return nil }
            return (status, String(decoding: data, as: UTF8.self))
        } catch URLError.timedOut {
            return (504, PhonePage.text(["message": "Friday on your Mac took too long to work that out. Try again."]))
        } catch {
            return nil
        }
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
