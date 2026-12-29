import Combine
import Foundation

/// One of Friday's answers to a page, as its server on your Mac wrote it: the status, and the body (JSON).
struct PageAnswer: Equatable {
    let status: Int
    let body: String

    /// Why there's none, in words, as the server says its own: the page shows them.
    static func none(_ why: String) -> PageAnswer {
        let said = (try? JSONSerialization.data(withJSONObject: ["message": why])).map { String(decoding: $0, as: UTF8.self) }
        return PageAnswer(status: 503, body: said ?? "{}")
    }
}

/// What the pages were last told, kept on this iPhone: each answer by what was asked, all one Mac's.
struct KeptPages: Codable, Equatable {
    struct Answer: Codable, Equatable {
        var body: String
        var at: Date  // when your Mac said it
        var wanted: Date  // when a page last asked for it
    }
    var mac: String? = nil
    var answers: [String: Answer] = [:]
}

/// Where they're kept: a file on this phone (PagesFile), or memory in the tests.
protocol PagesKeep: AnyObject {
    func load() -> KeptPages?
    func save(_ kept: KeptPages)
}

/// A file beside the plan's (Phone.swift FileKeep), written away from the screen's own work.
final class PagesFile: PagesKeep {
    let url: URL
    private let writing = DispatchQueue(label: "friday.pages")
    init(url: URL) { self.url = url }

    static func named(_ key: String) -> PagesFile? { FileKeep.url("friday-pages", key).map(PagesFile.init(url:)) }

    func load() -> KeptPages? { (try? Data(contentsOf: url)).flatMap { try? JSONDecoder().decode(KeptPages.self, from: $0) } }
    func save(_ kept: KeptPages) {
        writing.async { [url] in try? JSONEncoder().encode(kept).write(to: url, options: .atomic) }
    }
}

/// Settings behind the eye (26 Dec, the user: "Behind the eye, top left. don't show this without a mac"): the Mac's own
/// page, drawn here (PagesView), its questions and changes answered by Friday on your Mac (PhoneLink.swift PhonePage).
/// What it said last is kept, so it shows at once, and is asked again. One trip through iCloud at a time: all it asks
/// together goes in one, and what's asked or changed meanwhile goes in the next, the changes first and in the order they
/// were made, so what comes back is always as it is after them.
@MainActor
final class Pages: ObservableObject {
    /// How long a trip is waited for, seconds: the Mac looks every 15, and iCloud's push may be late both ways.
    static let patience: Double = 40
    static let asleep = "Your Mac didn't answer. Try again once it's awake."
    /// How long what the Mac said stands, seconds, when nothing says it changed.
    private static let stands: TimeInterval = 300
    /// How long what no page asks for any more is kept.
    private static let lately: TimeInterval = 3 * 86400

    /// What Settings opens with, each section of it, asked as the eye opens (web/src/app/Pages.screen.test.tsx holds it to
    /// them).
    static func first(today: String) -> [String] {
        ["settings", "status", "areas", "calendar?start=\(today)&days=1",
         "google_calendars", "mac_calendars", "calendar_targets", "calendars_elsewhere", "google_connect_status",
         "week_review", "paces", "series_list", "calendar_repeats", "vacations", "break_choices", "inbox"].map { "/api/q/\($0)" }
    }

    /// When what shows is from, while your Mac doesn't answer; none while it does.
    @Published private(set) var asOf: Date?
    /// Tells the page open that something it shows is another now.
    var heard: (() -> Void)?

    private struct Change {
        let name: String
        let input: [String: Any]
        let done: CheckedContinuation<PageAnswer, Never>
    }

    /// This phone's own look, told and chosen here, never by your Mac (29 Dec, the user: "the iphone visual customization
    /// should be seperate from the macs"). A setting like the others to the page: it's put in the settings it's told.
    struct OwnLook {
        let now: () -> Snapshot.LookOut?
        let set: (Snapshot.LookOut) -> Void
    }

    private let keep: PagesKeep?
    private let own: OwnLook?
    private let trip: ([String: Any]) async -> Phone.Asked
    private var kept: KeptPages
    private var said: [String: Date] = [:]  // when each was answered, with nothing since that could have changed it
    private var showing: Set<String> = []  // all the page open has asked for
    private var open = false
    private var asks: [String] = []  // for the next trip
    private var changes: [Change] = []  // for the next trip
    private var under: Set<String> = []  // asked by the trip under way
    private var waits: [String: [CheckedContinuation<PageAnswer, Never>]] = [:]
    private var going = false
    private var era = 0  // counts the Macs and accounts: a trip begun in another's isn't kept

    init(keep: PagesKeep? = nil, trip: @escaping ([String: Any]) async -> Phone.Asked, look own: OwnLook? = nil) {
        self.keep = keep
        self.trip = trip
        self.own = own
        kept = keep?.load() ?? KeptPages()
    }

    /// A page's question: what your Mac said last, at once, and asked again unless that still stands; else its answer.
    func look(_ path: String) async -> PageAnswer {
        let said = await told(path)
        return path == "/api/q/settings" ? dressed(said) : said
    }

    private func told(_ path: String) async -> PageAnswer {
        showing.insert(path)
        if let last = kept.answers[path] {
            kept.answers[path]?.wanted = Clock.now()
            if !stands(path) { ask(path) }
            return PageAnswer(status: 200, body: last.body)
        }
        return await withCheckedContinuation { waiting in
            waits[path, default: []].append(waiting)
            ask(path)
        }
    }

    /// A page's change: made by your Mac, answered once all the page shows is here as it is after it.
    func change(_ name: String, _ input: [String: Any]) async -> PageAnswer {
        if name == "settings_set", input["key"] as? String == "look", let own { return choose(input["value"], own) }
        return await withCheckedContinuation { done in
            changes.append(Change(name: name, input: input, done: done))
            leave()
        }
    }

    /// The Mac's settings, with this phone's look for its own.
    private func dressed(_ said: PageAnswer) -> PageAnswer {
        guard said.status == 200, let look = own?.now(), let worn = look.asSettings,
              var settings = (try? JSONSerialization.jsonObject(with: Data(said.body.utf8))) as? [String: Any] else { return said }
        settings["look"] = worn
        guard let body = try? JSONSerialization.data(withJSONObject: settings) else { return said }
        return PageAnswer(status: 200, body: String(decoding: body, as: UTF8.self))
    }

    /// A look chosen in Appearance: the phone's at once, with your Mac asleep too, answered as its server answers a setting.
    private func choose(_ value: Any?, _ own: OwnLook) -> PageAnswer {
        guard let value = value as? [String: Any], let look = Snapshot.LookOut(settings: value), let worn = look.asSettings,
              let body = try? JSONSerialization.data(withJSONObject: ["command_id": 0, "result": ["key": "look", "value": worn]] as [String: Any])
        else {
            return PageAnswer(status: 422, body: #"{"message":"Friday can't read that look, so nothing changed."}"#)
        }
        own.set(look)
        return PageAnswer(status: 200, body: String(decoding: body, as: UTF8.self))
    }

    /// The eye opened: what the pages open with, and what was looked at lately, asked for now, so a page is there before
    /// it's opened.
    func warm(for mac: String?, today: String) {
        settle(mac)
        let since = Clock.now().addingTimeInterval(-Pages.lately)
        kept.answers = kept.answers.filter { $0.value.wanted > since }
        for path in Pages.first(today: today) + kept.answers.keys.sorted() where !stands(path) { ask(path) }
    }

    func opened() { (open, showing) = (true, []) }

    func closed() {
        (open, showing, heard) = (false, [], nil)
        keep?.save(kept)  // what was wanted, and when
    }

    /// Friday on your Mac has changed something (another snapshot came): all the page open shows is asked again.
    func moved(mac: String?) {
        settle(mac)
        said = [:]
        guard open else { return }
        for path in showing.sorted() where !asks.contains(path) { asks.append(path) }  // one under way may be from before
        leave()
    }

    /// Signed in to iCloud as someone else: none of it is theirs.
    func forget() { clear(for: nil) }

    private func settle(_ mac: String?) {
        if let mac, mac != kept.mac { clear(for: mac) }
    }

    private func clear(for mac: String?) {
        era += 1
        (kept, said, asks, asOf) = (KeptPages(mac: mac), [:], [], nil)
        keep?.save(kept)
        for waiting in waits.values.flatMap({ $0 }) { waiting.resume(returning: .none("This was another Mac's. Open it again.")) }
        waits = [:]
    }

    private func stands(_ path: String) -> Bool {
        said[path].map { Clock.now().timeIntervalSince($0) < Pages.stands } ?? false
    }

    private func ask(_ path: String) {
        guard !asks.contains(path), !under.contains(path) else { return }
        asks.append(path)
        leave()
    }

    /// The next trip, unless one is under way: a moment from now, with all that's asked by then.
    private func leave() {
        guard !going, !(asks.isEmpty && changes.isEmpty) else { return }
        going = true
        Task {
            try? await Task.sleep(nanoseconds: 30_000_000)
            await travel()
            (going, under) = (false, [])
            leave()
        }
    }

    private func travel() async {
        let mine = changes
        let paths = asks + (mine.isEmpty ? [] : showing.subtracting(asks).sorted())
        (changes, asks, under) = ([], [], Set(paths))
        guard !(mine.isEmpty && paths.isEmpty) else { return }
        let begun = era
        let came = await trip(["do": mine.map { ["name": $0.name, "input": $0.input] as [String: Any] },
                               "ask": paths.map { ["path": $0] }])
        guard case .answer(let data) = came, let told = Self.read(data), told.did.count == mine.count, told.answers.count == paths.count
        else {
            var why = Pages.asleep
            if case .refused(let words) = came { why = words }
            return failed(mine, why, begun)
        }
        if begun == era { take(paths, told.answers, after: !mine.isEmpty) }
        for (change, answer) in zip(mine, told.did) { change.done.resume(returning: answer) }
    }

    /// What your Mac said, kept; whoever waits for it is answered, and the page told when something it shows is another.
    private func take(_ paths: [String], _ answers: [PageAnswer], after change: Bool) {
        if change { said = [:] }  // what it wasn't asked again may have changed
        let now = Clock.now()
        var another = false
        for (path, answer) in zip(paths, answers) {
            let was = kept.answers[path]
            if answer.status == 200 {
                kept.answers[path] = .init(body: answer.body, at: now, wanted: was?.wanted ?? now)
                said[path] = now
            } else {
                kept.answers[path] = nil
            }
            if let was, showing.contains(path), kept.answers[path]?.body != was.body { another = true }
            for waiting in waits.removeValue(forKey: path) ?? [] { waiting.resume(returning: answer) }
        }
        if asOf != nil { asOf = nil }
        keep?.save(kept)
        if another { heard?() }
    }

    /// No answer: whoever waits is told why, the next trip's too, as your Mac is asleep for them all; what's kept stays,
    /// with the time it's from.
    private func failed(_ mine: [Change], _ why: String, _ begun: Int) {
        let all = mine + changes
        changes = []
        for change in all { change.done.resume(returning: .none(why)) }
        guard begun == era else { return }
        asks = []
        for waiting in waits.values.flatMap({ $0 }) { waiting.resume(returning: .none(why)) }
        waits = [:]
        asOf = showing.compactMap { kept.answers[$0]?.at }.min()
    }

    private static func read(_ data: Data) -> (did: [PageAnswer], answers: [PageAnswer])? {
        guard let said = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return nil }
        let all = { (part: String) in
            (said[part] as? [[String: Any]] ?? []).map { PageAnswer(status: $0["status"] as? Int ?? 500, body: $0["body"] as? String ?? "null") }
        }
        return (all("did"), all("answers"))
    }
}
