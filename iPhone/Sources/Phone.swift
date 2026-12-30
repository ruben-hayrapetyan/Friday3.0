import Combine
import Foundation

/// A change made on this phone, as it shows here until the Mac's next snapshot has it (UI principles §2: every tap
/// shows its result at once, the Mac after).
enum Change: Equatable, Codable {
    case added(String)  // the words typed into Add, as quick add reads them on the Mac
    case addedEvent(title: String, start: String, end: String, alert: Int? = nil, calendar: String? = nil)  // calendar: its name
    case started(itemId: Int, title: String, at: String, began: String? = nil)  // began: the tap to the second, UTC
    case stopped(itemId: Int?, done: Bool, at: String? = nil)  // nil: the main timer; else one alongside; at: when
    case startedAt(itemId: Int, at: String)  // when you really started what's being timed ("Wrong start time?")
    case done(itemId: Int, at: String? = nil)  // at: when, so what's behind you of it stays (18 Dec)
    case skipped(key: String, itemId: Int? = nil)
    case startedAlongside(itemId: Int, title: String, at: String, began: String? = nil)
    case settled(key: String, done: Bool)  // a past block: done, or missed (planned again)
    case pinned(itemId: Int, how: String?, key: String? = nil)  // key: that block alone (Pin here, Lock here); else all  // "preferred" (pinned here), "locked", nil (Friday decides)
    case moved(key: String, itemId: Int, start: String, end: String, how: String)  // moved by hand: pinned where let go
    case eventEdited(eventId: Int, title: String?, start: String?, end: String?, location: String?, notes: String?,
                     alert: Int?? = nil)  // alert: .some(nil) took it off
    case loosely(itemId: Int, tentative: Bool)  // might not happen, or will
    case dropped(itemId: Int)
    case seriesFrom(seriesId: Int, start: String, ended: Bool)  // a repeat's times from this one go (or after it, ended)
    case chose(eventId: Int, choice: String)  // going, through or skip
    case recalendared(eventId: Int, name: String?, color: String?)  // moved to another calendar (nil: only Friday)
    case answered(decision: String)  // an Inbox question answered
    case undone
    case reopened(itemId: Int)  // a done one open again: back on the list
    case mealStarted(kind: String, at: String)  // the Meals & sleep tab's (11 Dec), as the Mac's Now bar taps them
    case mealEnded(at: String)
    case mealSkipped(kind: String, day: String)
    case sleepMarked(kind: String, at: String)
    case napStarted(at: String)
    case napEnded
    case ticked(date: String, itemId: Int, ticked: Bool)  // a break day's list, ticked off or not (17 Dec)
    case pickedWay(seed: Int, blocks: [Snapshot.Block] = [])  // another way picked: its blocks shown until the Mac's plan
}

/// A change sent to the Mac: a command record (LinkZone.swift) with its id, until it's answered and then shown.
struct Sent: Equatable, Codable {
    let id: String
    let name: String
    let input: String  // JSON
    let change: Change
    var says: String? = nil  // its toast, as the Mac words it, where the Mac's own message is for its log
    let local: Int  // negative: the id a to-do added here has until the Mac gives it one
    var saved = false  // in the zone: false while offline, saved on the next round
    var answered = false  // the Mac made it: shown as it was until a snapshot made after has it
    var generation: Int? = nil  // which of the plan's changes it was, as the Mac answered (none: it didn't touch the plan)
    var seen = false  // a snapshot saved after the Mac made it came: all of it is in that but, maybe, the plan's blocks
    var commandId: Int? = nil  // the Mac's id for it once made: what its Undo names
    var savedAt: Date? = nil  // when it last went into the zone, by this phone's clock; none: an older Friday's, kept
    var mac: String? { LinkZone.mac(of: id) }  // the Mac whose plan it was made on, which alone makes it

    /// Whether a snapshot has it: one the Mac made, in a snapshot saved after; a change to the plan's blocks only once
    /// the snapshot's plan has seen it (12 Dec: else a block moved here jumped back while the Mac planned again), and is
    /// a plan, not the quick placement meanwhile, which says the newest generation before Friday has planned with it
    /// (13 Dec: a block locked here showed unlocked again until the plan came).
    func isIn(_ snapshot: Snapshot) -> Bool {
        guard answered else { return false }
        guard change.showsOnPlan, let generation else { return true }
        return snapshot.generation >= generation && snapshot.provisional != true
    }
}

extension Change {
    /// Whether it shows on the plan's blocks, which a snapshot has only once Friday planned with it. The rest (a to-do
    /// added, an event, a timer) is in the next snapshot as it is: kept longer, it would show twice.
    var showsOnPlan: Bool {
        switch self {
        case .moved, .pinned, .skipped, .settled, .loosely, .done, .dropped, .pickedWay: return true
        default: return false
        }
    }
}

/// What the phone keeps between launches (13 Dec, the review: offline, a launch showed nothing, and what was changed
/// offline was lost when iOS closed the app): the Mac's last snapshot as it came, where the zone was read to, the
/// changes not yet in a snapshot, the count that names them, and the refusals not yet seen.
struct Kept: Codable, Equatable {
    var snapshot: [String: String]?  // the snapshot record's fields: its body, made, version
    var token: String?
    var sent: [Sent]
    var counter: Int
    var account: String? = nil  // the iCloud account it's of, by CloudKit's name for it (24 Dec); none in one kept before
    var refused: [String]? = nil  // in the Mac's words (24 Dec, the audit); none in one kept before
    var look: Snapshot.LookOut? = nil  // this phone's own (29 Dec); none in one kept before
}

/// Where it's kept: a file on this phone (FileKeep), or memory in the tests.
protocol PhoneKeep: AnyObject {
    func load() -> Kept?
    func save(_ kept: Kept)
}

/// A file in the app's own Application Support folder.
final class FileKeep: PhoneKeep {
    let url: URL
    init(url: URL) { self.url = url }

    /// The file for one zone (iCloud's, or a test's stand-in): a phone's tests never read its real one.
    static func named(_ key: String) -> FileKeep? { url("friday-phone", key).map(FileKeep.init(url:)) }

    static func url(_ what: String, _ key: String) -> URL? {
        guard let folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
        else { return nil }
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let safe = key.map { $0.isLetter || $0.isNumber ? $0 : "-" }
        return folder.appendingPathComponent("\(what)-\(String(safe)).json")
    }

    func load() -> Kept? { (try? Data(contentsOf: url)).flatMap { try? JSONDecoder().decode(Kept.self, from: $0) } }
    func save(_ kept: Kept) { try? JSONEncoder().encode(kept).write(to: url, options: .atomic) }
}

/// What came of a change, in Friday's words, with Undo when it can be undone (UI principles §1: anything that can be
/// undone just happens, with Undo in its toast).
struct Said: Equatable {
    let id = UUID()  // each time something's said, for its own six seconds: the same words twice are two
    let message: String
    let ok: Bool
    let undo: Int?  // the command to undo: the Mac's id for it

    init(message: String, ok: Bool, undo: Int?) { (self.message, self.ok, self.undo) = (message, ok, undo) }
    static func == (a: Said, b: Said) -> Bool { (a.message, a.ok, a.undo) == (b.message, b.ok, b.undo) }
}

/// Friday on your iPhone: the snapshot the Mac saved, the changes made here on top of it, and what came of them.
@MainActor
final class Phone: ObservableObject {
    @Published private(set) var snapshot: Snapshot?
    @Published private(set) var sent: [Sent] = []
    @Published private var saying: [Said] = []  // what's to be said: refusals first, then what was done last
    @Published private(set) var looked = false  // the zone has been read once: no snapshot then means no Mac yet
    @Published private(set) var planned: Date?  // when another plan of your Mac's came, since Friday opened (saysPlanned)
    @Published private(set) var reachable = true
    @Published var iCloud: String?  // what keeps this iPhone from your iCloud, when something does
    @Published private(set) var newerMac = false  // the Mac's Friday is newer than this phone's: update the phone
    @Published private(set) var unreadable = false  // a snapshot this phone can't read: update the phone
    @Published private(set) var unsent: String?  // why a change couldn't be saved to iCloud, in its words; nil: all sent
    @Published private(set) var failed: String?  // why the zone couldn't be read, when it couldn't
    /// How this phone looks (29 Dec, the user: "the iphone visual customization should be seperate from the macs"): as the
    /// Mac did when its first plan came, then only as chosen here, in Settings behind the eye. Worn by every screen, the
    /// widgets and the live timer (`shown`); whichever iCloud account's plan it shows.
    @Published private(set) var look: Snapshot.LookOut?

    /// What the banner says of iCloud, with a plan on the phone: why it can't be reached, when that's known (23 Dec, the
    /// audit: signed out, it said "goes when it's back", and never to sign in).
    nonisolated static func cloudWords(iCloud: String?, failed: String?, reachable: Bool) -> String? {
        if reachable { return nil }
        guard let why = iCloud ?? failed else { return "Can't reach iCloud. What you change waits here and goes when it's back." }
        return "\(why) What you change waits here."
    }

    /// Why there's no plan yet, on the first screen: iCloud's own words are whole sentences, and say it once (23 Dec, the
    /// audit: "Can't reach iCloud right now: iCloud can't be reached right now.").
    nonisolated static func firstWords(iCloud: String?, failed: String?) -> String? {
        if let iCloud { return iCloud }
        return failed.map { why in
            (why.contains("iCloud") ? why : "Can't reach iCloud right now: \(why)")
                + (why.contains("tries again") ? "" : " Friday keeps trying.")
        }
    }

    private var aloud: UUID?  // the last thing said aloud

    /// Whether this toast is still to be said aloud: once, though a sheet's toast is up over the calendar's (23 Dec, the
    /// audit: VoiceOver said each twice).
    func saysAloud(_ what: Said) -> Bool {
        guard aloud != what.id else { return false }
        aloud = what.id
        return true
    }

    /// What's said now: the toast.
    var said: Said? { saying.first }

    private let store: RecordStore
    private let keep: PhoneKeep?
    private var token: String?
    private var counter = 0
    private var snapshotFields: [String: String]?  // the snapshot shown, as it came: what's kept
    private let rounds = Rounds()
    private var sending: Task<Void, Never>?  // what goes into the zone, going
    private var account: String?  // the iCloud account what's kept is of
    private var accounts = 0  // how many have been signed in to since Friday opened
    private var wakes = false  // iCloud has agreed to wake the phone
    private var givenUp: Set<String> = []  // questions nobody waits for any more, by id: their answers are taken out
    private var still: (shown: Snapshot, with: Set<String>)?  // while a finger holds a block (hold): what showed, the changes in it

    let sample: Bool  // the sample week (Sample.swift): changes stay on this phone

    /// What Settings behind the eye shows (Pages.swift).
    private(set) lazy var pages = Pages(keep: keptPages, trip: { [weak self] input in
        await self?.ask("page", input, within: Pages.patience) ?? .unanswered
    }, look: .init(now: { [weak self] in self?.look }, set: { [weak self] in self?.wear($0) }))
    private let keptPages: PagesKeep?

    /// The eye opened: Settings asked for before it's opened.
    func warmPages(today: String) { pages.warm(for: mac, today: today) }

    init(store: RecordStore, sample: Bool = false, keep: PhoneKeep? = nil, pages: PagesKeep? = nil) {
        self.store = store
        keptPages = pages
        self.sample = sample
        self.keep = keep
        guard let kept = keep?.load() else { return }  // the last launch's: shown at once, offline too
        token = kept.token
        account = kept.account
        counter = kept.counter
        sent = kept.sent
        saying = (kept.refused ?? []).map { Said(message: $0, ok: false, undo: nil) }
        // as it was kept, with the changes on it: one the Mac has made since is in the next plan, not this one (24 Dec, the
        // audit: taken for a plan just come, it dropped them, and offline a to-do just added wasn't there)
        if let fields = kept.snapshot, let read = readable(fields) { (snapshot, snapshotFields) = (read, fields) }
        look = kept.look ?? snapshot.map { $0.look ?? .standard }  // kept before it had its own: as it looked then
    }

    /// A look chosen on this phone.
    private func wear(_ new: Snapshot.LookOut) {
        guard new != look else { return }
        look = new
        remember()
    }

    /// The iCloud account this phone is signed in to, by CloudKit's name for it; none while that can't be said (offline,
    /// signed out), which changes nothing. Another than what's kept is of: from the start, with no plan, nothing waiting
    /// (24 Dec, the audit: the last account's calendar stayed, and changes went to its Mac, which never reads this
    /// one's iCloud). Whether it was another.
    @discardableResult
    func signedIn(as name: String?) -> Bool {
        guard let name, name != account else { return false }
        let another = account != nil  // none in one kept before 24 Dec: this one's
        account = name
        if another {
            accounts += 1
            (snapshot, snapshotFields, token, still, unsent, planned) = (nil, nil, nil, nil, nil, nil)
            (sent, saying) = ([], [])
            (looked, newerMac, unreadable) = (false, false, false)
            pages.forget()
        }
        remember()
        return another
    }

    /// Asks iCloud whether it's there, and to wake the phone when the Mac saves something; whether it will. Asked as Friday
    /// comes to the front, and after a round that reads the zone, until it has agreed, as the Mac does (24 Dec, the audit:
    /// opened first on a poor connection, the phone was never woken till it was next opened).
    var linkUp: (() async -> Bool)?
    func link() async { if let linkUp { wakes = await linkUp() } }

    /// Tells `hear` each time what's shown changes, whether or not a window draws it: iOS starts Friday in the background,
    /// with none, for iCloud's push and for Pause or Done on the live timer (23 Dec, the last audit).
    func onShown(_ hear: @escaping (Snapshot?) -> Void) -> AnyCancellable {
        var last = shown
        return objectWillChange.receive(on: DispatchQueue.main).sink { [weak self] _ in  // once it has changed
            MainActor.assumeIsolated {
                guard let now = self?.shown, now != last else { return }
                last = now
                hear(now)
            }
        }
    }

    /// What's kept between launches, written after each change to it.
    private func remember() {
        keep?.save(Kept(snapshot: snapshotFields, token: token, sent: sent, counter: counter, account: account,
                        refused: saying.filter { !$0.ok }.map(\.message), look: look))
    }

    /// Whether the calendar says when your Mac planned: for a minute after another plan comes, and after that only under
    /// the eye (26 Dec, the user: "don't show the as you rmac planned all of the itme").
    func saysPlanned(at now: Date) -> Bool {
        planned.map { (0..<Phone.saysFor).contains(now.timeIntervalSince($0)) } ?? false
    }
    nonisolated static let saysFor: TimeInterval = 60

    /// What a to-do or event added here says until the Mac has it: in the sample, it stays here.
    var sendingWords: (long: String, short: String) {
        sample ? ("Kept on this phone (a sample)", "Kept here") : ("Sending to your Mac", "Sending")
    }

    /// A finger took hold of a block or its edge, or let it go. While it holds one the day stands still, as Calendar's
    /// does: what the Mac sends meanwhile is read and kept, and shows once it's let go (23 Dec: a new plan took the block
    /// from under the finger, and the drag with it).
    func hold(_ on: Bool) {
        if on {
            if still == nil, let shown { still = (shown, Set(sent.map(\.id))) }
        } else if still != nil {
            objectWillChange.send()
            still = nil
        }
    }

    /// The Mac whose plan shows (its name in the zone); none before any.
    private var mac: String? { snapshotFields?["mac"] }

    /// Whether a change was made on this Mac's plan: another's isn't drawn on it, or taken for made by it. An older
    /// Friday's change names none.
    private func ours(_ change: Sent) -> Bool { change.mac == nil || mac == nil || change.mac == mac }

    /// The snapshot with the changes made here on top: what every screen shows.
    var shown: Snapshot? { (still?.shown ?? snapshot).map { changed($0, but: still?.with ?? []) } }

    private func changed(_ base: Snapshot, but: Set<String> = []) -> Snapshot {
        var shown = base
        for each in sent where !but.contains(each.id) && ours(each) {
            let applied = Phone.apply(each.change, to: shown, local: each.local)
            // in a snapshot already but for the plan's blocks: only those (the list, the timer are the snapshot's own,
            // with any change made after it, as a to-do opened again after it was done)
            if each.seen { shown.plan.blocks = applied.plan.blocks } else { shown = applied }
        }
        shown.badge = shown.decisions.count
        shown.look = look ?? shown.look
        return shown
    }

    /// What the phone tells you: the Mac's word (`notifications`), with the events changed here ringing as they show now
    /// (24 Dec, the audit: with the Mac asleep one deleted on the phone still rang, one moved rang at its old time, and a
    /// new one never did). Worked out when it's told, never for each drawing.
    var telling: Telling.Said? {
        guard let snapshot, var said = snapshot.notifications else { return nil }
        guard sent.contains(where: ours) else { return said }
        let now = changed(snapshot)
        let before = Dictionary(snapshot.plan.fixed.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let left = Set(now.plan.fixed.filter { before[$0.id] == $0 }.map(\.id))  // as the Mac has them: as it says
        let rang = Set(said.events.map(\.id))
        said.events.removeAll { before[$0.id] != nil && !left.contains($0.id) }
        said.events += now.plan.fixed.filter { !left.contains($0.id) && Phone.rings($0, was: before[$0.id], rang: rang.contains($0.id)) }
            .compactMap { Telling.Event($0, in: now.timezone) }.filter { Telling.moment($0).map { $0 > Clock.now() } ?? false }
        said.events = said.events.sorted { (Telling.moment($0) ?? .distantPast) < (Telling.moment($1) ?? .distantPast) }
        return said
    }

    /// Whether an event's alert is Friday's to ring, as the Mac tells them (src/friday/commands/notifying.py rung_here):
    /// not one you're not going to; one only in Friday; on a calendar that never hears of it, one it `rang` or set here.
    private static func rings(_ e: Snapshot.Event, was: Snapshot.Event?, rang: Bool) -> Bool {
        if e.leftOut == "skipped" || e.leftOut == "paused" { return false }
        if e.calendar == nil { return true }
        return e.savesToCalendar != true && (rang || (was != nil && was?.alertMin != e.alertMin))
    }

    /// What's said when another Mac's plan shows and changes made on the last one's still wait for it (24 Dec, the audit:
    /// they went from the screen without a word).
    nonisolated static func waitingWords(_ changes: Int) -> String {
        "This is another Mac's plan now. " + (changes == 1 ? "Your last change waits for the Mac it was made on."
                                                           : "Your last \(changes) changes wait for the Mac they were made on.")
    }

    /// Whether a to-do shown is one added here that the Mac hasn't shown yet.
    static func isSending(_ todo: Snapshot.Todo) -> Bool { todo.id < 0 }

    /// How long a round is waited for, seconds: iOS gives a push half a minute, then stops Friday whatever it's doing.
    static var patience: Double = 20

    /// The zone read, by a round that begins now or, while one runs, by the one after it (Rounds).
    func refresh() async {
        await rounds.run(within: Phone.patience) { await self.round() }
    }

    /// Changes not yet saved are saved, then what changed in the zone is read: results, then snapshots; the results
    /// read are taken out of the zone (each launch read every one ever made), this phone's own alone: another phone's
    /// are its to hear (23 Dec, the audit: read here first and deleted, its change stayed "Sending" for good).
    private func round() async {
        await sendWaiting()
        let asked = accounts
        let found: (records: [LinkRecord], deleted: [String], token: String?)
        do {
            found = try await store.changes(after: token)  // a token refused: read from the start (15 Dec)
        } catch {
            // said only when it changes: each round set them again, and every screen drew itself again (12 Dec)
            if reachable { reachable = false }
            let words = store.words(for: error)
            if failed != words { failed = words }
            return
        }
        guard asked == accounts else { return }  // read of the account before
        if !reachable { reachable = true }
        if failed != nil { failed = nil }
        let read = take(found.records)
        let lost = unsendLost()
        let moved = found.token != token || !read.isEmpty || lost
        token = found.token
        if !looked { looked = true }
        if moved { remember() }
        if lost { await sendWaiting() }
        for name in read where !sample { try? await store.delete(name) }
        if !wakes { await link() }
    }

    /// The changes not yet in the zone, put there one at a time in the order they were made, each at once when there's
    /// none before it: one sender for every tap and round (23 Dec, the audit: a Pause just out of a tunnel went before the
    /// Start still waiting, so the Mac refused it, then started the timer, and it ran on).
    private func sendWaiting() async {
        let going = sending ?? Task { await self.sendAll() }
        sending = going
        await going.value
    }

    /// What can't go now stops the rest too, for the next round: offline, iCloud full, or lost on the way (24 Dec, the
    /// audit: a Start lost so was overtaken by its Pause). Only what iCloud never takes is passed over. Either says why. A
    /// zone found gone is made again by the next save, so the same one is asked once more.
    private func sendAll() async {
        var refused: Set<String> = []
        var why: String?
        var again = false
        while let change = sent.first(where: { !$0.saved && !refused.contains($0.id) }) {
            do {
                try await store.save(record(of: change))
                if let index = sent.firstIndex(where: { $0.id == change.id }) {
                    sent[index].saved = true
                    sent[index].savedAt = Clock.now()
                }
                remember()
            } catch {
                if store.gone(error), !again {
                    again = true
                    continue
                }
                why = store.words(for: error)
                guard store.refuses(error) else { break }
                refused.insert(change.id)
            }
        }
        if unsent != why { unsent = why }
        sending = nil  // no wait between the last look at what's waiting and this: nothing can slip between
    }

    /// How much later than a change the Mac's plan is, seconds, when the Mac must have read it: its rounds are 15 seconds
    /// apart, and the phone's clock and the Mac's nearly the same.
    static let answered: TimeInterval = 120

    /// The changes in the zone whose answer was lost, to be sent again: a plan their Mac made clearly later is here, and
    /// no answer (23 Dec, the audit: another phone's older Friday deleted it, or the zone was made again; the change
    /// stayed on the screen over every later plan). The Mac makes each id once, so sending one again is harmless; those
    /// after it go again too, to keep their order. Whether there were any.
    private func unsendLost() -> Bool {
        guard let made = snapshot?.moment else { return false }
        let waiting = sent.indices.filter { sent[$0].saved && !sent[$0].answered && ours(sent[$0]) }
        for i in waiting where sent[i].savedAt == nil { sent[i].savedAt = Clock.now() }  // an older Friday's: from now
        guard let first = waiting.first(where: { sent[$0].savedAt.map { made >= $0 + Phone.answered } ?? false }) else { return false }
        for i in waiting where i >= first { sent[i].saved = false }
        return true
    }

    /// Keeps reading the zone while the app is open (iCloud tells the phone when it changes in step 3).
    func follow(every seconds: Double = 2) async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
        }
    }

    /// What came of a question asked of the Mac: its answer (JSON), why it couldn't, or nothing in the time allowed.
    enum Asked: Equatable {
        case answer(Data)
        case refused(String)
        case unanswered
    }

    private var asking: [String: CheckedContinuation<Asked, Never>] = [:]

    /// A question for Friday on your Mac (its PhoneLink.questions: why_not, other_way; 17 Dec, the user chose Try
    /// elsewhere and Other ways for the phone): asked as a command is sent, answered in its Result; nothing changes, so
    /// nothing shows meanwhile and there's nothing to undo. Within `seconds`, else unanswered (the Mac asleep, say); then,
    /// or when whoever asked stops waiting (Stop, on Other ways), it's withdrawn (23 Dec, the audit: it stayed, and the
    /// Mac planned the week again for nobody before it made your changes).
    func ask(_ name: String, _ input: [String: Any], within seconds: Double) async -> Asked {
        counter += 1
        let id = named("q\(counter)")
        let json = (try? JSONSerialization.data(withJSONObject: input, options: [.sortedKeys]))
            .flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        do {
            try await store.save(LinkRecord(type: "Command", name: "command/\(id)", fields: ["name": name, "input": json]))
        } catch {
            guard Task.isCancelled else { return .refused(store.words(for: error)) }
            Task { try? await store.delete("command/\(id)") }  // stopped meanwhile: it may have got there
            return .unanswered
        }
        return await withTaskCancellationHandler {
            await withCheckedContinuation { waiting in
                asking[id] = waiting
                if Task.isCancelled { giveUp(id) }  // stopped while iCloud took it
                Task { [weak self] in  // read for while it's waited for, in case iCloud's push is late
                    while self?.asking[id] != nil {
                        try? await Task.sleep(nanoseconds: 3_000_000_000)
                        if self?.asking[id] != nil { await self?.refresh() }
                    }
                }
                Task { [weak self] in
                    try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
                    self?.giveUp(id)
                }
            }
        } onCancel: {
            Task { @MainActor [weak self] in self?.giveUp(id) }
        }
    }

    /// Nobody waits for a question any more: over at once, and taken out of the zone, with its answer if one still comes.
    private func giveUp(_ id: String) {
        guard let waiting = asking.removeValue(forKey: id) else { return }  // answered already
        waiting.resume(returning: .unanswered)
        givenUp.insert(id)
        Task { try? await store.delete("command/\(id)") }
    }

    /// An id for what's sent: its own, for the Mac whose plan it's about (LinkZone).
    private func named(_ which: String) -> String {
        "\(UUID().uuidString.lowercased())-\(which)" + (mac.map { "@\($0)" } ?? "")
    }

    /// A change to be sent: the Mac's command with its input, what it shows at once, its toast's words.
    private struct Making {
        let name: String
        let input: [String: Any]
        let shows: Change
        var says: String? = nil
    }

    /// A change made here: shown at once, sent as a command for the Mac to make.
    func send(_ name: String, _ input: [String: Any], shows change: Change, says: String? = nil) async {
        await send([Making(name: name, input: input, shows: change, says: says)])
    }

    /// Changes made with one tap, each a command of its own: all shown and kept at once, then sent in order (23 Dec, the
    /// audit: the second waited for iCloud to have the first, so Going on an optional event showed nothing for a second
    /// or two, and Friday closed meanwhile lost it).
    private func send(_ all: [Making]) async {
        for each in all {
            counter += 1
            var input = each.input
            // its times are this zone's, whatever the Mac's has become when it gets it (23 Dec, the audit: after a flight,
            // each was read on the new zone's clock); the Mac's link takes it out (PhoneLink.run)
            if snapshot?.taps == true { input["zone"] = snapshot?.timezone }
            let json = (try? JSONSerialization.data(withJSONObject: input, options: [.sortedKeys]))
                .flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
            sent.append(Sent(id: named("\(counter)"), name: each.name, input: json, change: each.shows, says: each.says,
                             local: -counter))
        }
        saying.removeAll { $0.ok }  // what was done before is old now; a refusal is said till it's seen
        remember()  // kept before it's sent: closed offline, it goes on the next launch
        await sendWaiting()
    }

    /// To be said: a refusal after those not yet seen, before anything done; of what's done, only the last (23 Dec, the
    /// audit: of three answers read together only the last was said, and a refused change went without a word).
    private func say(_ what: Said) {
        if what.ok {
            saying.removeAll { $0.ok }
            saying.append(what)
        } else if !saying.contains(what) {
            saying.insert(what, at: saying.firstIndex { $0.ok } ?? saying.count)
        }
    }

    /// `what` has been seen: the next is said. Named, as two toasts can show the same one (the calendar's and a sheet's).
    func dismiss(_ what: Said?) {
        guard let i = saying.firstIndex(where: { $0 == what }) else { return }
        saying.remove(at: i)
        if what?.ok == false { remember() }  // seen: not said again on the next launch
    }

    // MARK: - the actions each screen offers, with the Mac's commands (registry.PHONE_COMMANDS)

    func add(_ typed: String) async {
        let words = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        await send("add", whenTapped(["text": words]), shows: .added(words))
    }

    /// An event, as the Mac's new-event pane sends it (web/src/shell/EventPane.tsx): shown on the calendar at once.
    func addEvent(_ draft: EventDraft) async {
        guard var input = draft.input else { return }
        if snapshot?.alerts == true { input["alert_min"] = draft.alert ?? NSNull() }  // an older Mac doesn't take one
        let target = draft.calendar ?? snapshot?.newEventsTo  // the one it goes on: that calendar rings its alert
        await send("add", whenTapped(input), shows: .addedEvent(
            title: draft.title.trimmingCharacters(in: .whitespaces), start: draft.start, end: draft.end,
            alert: snapshot?.alerts == true ? draft.alert : nil,
            calendar: snapshot?.calendarTargets?.first { $0.id == target }?.name))
    }

    private var localNow: String { Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now()) }

    /// When you tapped, to the second: sent with each tap, so one the Mac gets late counts from it (18 Dec, the audit
    /// for "every action instant"; the Mac's moment_said).
    private var tapped: String { Words.localSeconds(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now()) }

    /// An Add or a Done with when it was tapped, for a Mac that takes it (23 Dec, the audit: "tomorrow 3pm" typed with the
    /// Mac shut was the day after the Mac was opened, and Monday evening's Done was Tuesday morning's).
    private func whenTapped(_ input: [String: Any]) -> [String: Any] {
        snapshot?.taps == true ? input.merging(["at": tapped]) { given, _ in given } : input
    }

    /// Eating now, as the Mac's Now bar's Eating now: the meal it's time for, or the one you chose.
    func mealStart(_ kind: String) async {
        await send("meal_start", ["kind": kind, "at": tapped], shows: .mealStarted(kind: kind, at: localNow))
    }

    func mealEnd() async {
        await send("meal_end", ["at": tapped], shows: .mealEnded(at: localNow))
    }

    func mealSkip(_ kind: String) async {
        // its day too (23 Dec, the audit: the Mac took it for the day it got it, and skipped the next day's), the one you're
        // living: at 1am still the day before's, as the Mac says it
        let day = (snapshot?.words ?? Words()).planningDay(localNow)
        await send("meal_skip", ["kind": kind, "date": day], shows: .mealSkipped(kind: kind, day: day))
    }

    /// Done with work, going to bed, up, ready to work: the Mac's sleep taps.
    func sleepMark(_ kind: String) async {
        await send("sleep_mark", ["kind": kind, "at": tapped], shows: .sleepMarked(kind: kind, at: localNow))
    }

    func napStart() async {
        await send("nap_start", ["at": tapped], shows: .napStarted(at: localNow))
    }

    func napEnd() async {
        await send("nap_end", ["at": tapped], shows: .napEnded)
    }

    /// A Start with the tap's time, when the Mac takes one: 0.8.0's refused the whole Start for it (23 Dec, the audit).
    /// `week_start` came to the snapshot with it.
    private func timed(_ start: [String: Any]) -> [String: Any] {
        snapshot?.weekStart == nil ? start : start.merging(["at": tapped]) { given, _ in given }
    }

    func start(_ itemId: Int, _ title: String) async {
        let at = Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now())
        // a meal's routine started is that meal eaten, as the Mac takes it (progress.py meal_of): shown so at once (18 Dec)
        let meal = snapshot?.meals.flatMap { $0.on ? $0.routines?.first { $0.value == itemId }?.key : nil }
        await send("start", timed(["id": itemId]),
                   shows: meal.map { .mealStarted(kind: $0, at: at) } ?? .started(itemId: itemId, title: title, at: at, began: Words.utcSeconds(Clock.now())))
    }

    /// The main timer stopped, or one timed alongside it (`itemId`), as the Mac's Dock stops either; done marks it done.
    /// `at`: when you really stopped, earlier than now ("Forgot to stop?", as the Mac's Now bar asks it).
    func stop(_ itemId: Int? = nil, done: Bool, at: String? = nil) async {
        var input: [String: Any] = done ? ["done": true] : [:]
        if let itemId { input["id"] = itemId }
        input["at"] = at ?? tapped  // the time you chose ("Forgot to stop?"), else the tap's
        await send("stop", input, shows: .stopped(itemId: itemId, done: done, at: at ?? localNow))
    }

    /// When you really started what's being timed ("Wrong start time?", as the Mac's Now bar asks it): earlier, when you
    /// began before pressing Start; later, when you pressed it first.
    func startedAt(_ itemId: Int, at: String) async {
        await send("started_at", ["id": itemId, "at": at], shows: .startedAt(itemId: itemId, at: at))
    }

    func done(_ itemId: Int) async {
        await send("done", whenTapped(["id": itemId]), shows: .done(itemId: itemId, at: localNow))
    }

    /// Another way to plan the week, picked, as the Mac's Other ways' Pick this (17 Dec).
    func pick(_ way: OtherWays.Way) async {
        await send("other_way_pick", ["weights": way.weights, "seed": way.seed, "rule_totals": way.ruleTotals],
                   shows: .pickedWay(seed: way.seed, blocks: way.blocks))
    }

    /// A thing on a break day's list ticked off, or back on (the Mac's break day list, 17 Dec).
    func tick(_ date: String, _ itemId: Int, _ ticked: Bool) async {
        await send("vacation_tick", ["date": date, "item_id": itemId, "ticked": ticked],
                   shows: .ticked(date: date, itemId: itemId, ticked: ticked))
    }

    /// Something else timed too, as the Mac's card's Alongside: what you're timing goes on.
    func startAlongside(_ itemId: Int, _ title: String) async {
        // no more than three at once, as the Mac's Start alongside refuses a fourth: said at once (18 Dec)
        let timing = (shown?.timer != nil ? 1 : 0) + (shown?.alongside?.count ?? 0)
        guard timing < 3 else {
            say(Said(message: "3 things are being timed already; stop one first", ok: false, undo: nil))
            return
        }
        let at = Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now())
        await send("start", timed(["id": itemId, "alongside": true]),
                   shows: .startedAlongside(itemId: itemId, title: title, at: at, began: Words.utcSeconds(Clock.now())))
    }

    /// A past block settled: you did it after all, or you didn't and Friday plans it again.
    func settle(_ block: Snapshot.Block, done: Bool) async {
        await send("settle", ["block_key": block.key, "status": done ? "done" : "not_done", "until": block.end],
                   shows: .settled(key: block.key, done: done))
    }

    func reopen(_ itemId: Int) async {
        await send("reopen", ["id": itemId], shows: .reopened(itemId: itemId))
    }

    /// Pinned where it is (it resists moving), or Friday decides again; a locked one unlocked is pinned here.
    func pin(_ block: Snapshot.Block, here: Bool) async {
        if here {
            await send("pin", ["id": block.itemId, "start": block.start, "end": block.end, "kind": "preferred",
                               "from_start": block.start, "from_end": block.end], shows: .pinned(itemId: block.itemId, how: "preferred", key: block.key),
                       says: "Pinned \(block.title)")
        } else {
            await send("unpin", ["id": block.itemId], shows: .pinned(itemId: block.itemId, how: nil),
                       says: "Friday decides \(block.title) again")  // the Mac's words for letting a pin go
        }
    }

    /// Locked here: Friday never moves it (the Mac's Lock), as a pin it can't give way.
    func lock(_ block: Snapshot.Block) async {
        await send("pin", ["id": block.itemId, "start": block.start, "end": block.end, "kind": "locked",
                           "from_start": block.start, "from_end": block.end], shows: .pinned(itemId: block.itemId, how: "locked", key: block.key),
                   says: "Locked \(block.title)")
    }

    /// Moved or resized by hand, as the Mac's Plan page drags it: pinned where it's let go, locked if it was locked.
    func move(_ block: Snapshot.Block, to start: String, _ end: String) async {
        let how = block.pinned == "locked" ? "locked" : "preferred"
        await send("pin", ["id": block.itemId, "start": start, "end": end, "kind": how, "from_start": block.start,
                           "from_end": block.end],
                   shows: .moved(key: block.key, itemId: block.itemId, start: start, end: end, how: how),
                   says: "\(how == "locked" ? "Locked" : "Pinned") \(block.title): \(spoken(start, end))")
    }

    /// An event at a new time, as the Mac's drag gives it one (its calendar gets it, if it takes Friday's changes).
    func retime(_ eventId: Int, title: String, to start: String, _ end: String) async {
        await send("edit", ["id": eventId, "start": start, "end": end],
                   shows: .eventEdited(eventId: eventId, title: nil, start: start, end: end, location: nil, notes: nil),
                   says: "\(title): \(spoken(start, end))")  // the Mac's (web/src/hooks/useDrop.ts retimeEvent)
    }

    /// A time from `start` to `end` in Friday's words ("6:15–9:15pm"), on the Mac's clock.
    private func spoken(_ start: String, _ end: String) -> String { (shown?.words ?? Words()).span(start, end) }

    /// An event's details, as the Mac's event editor saves them: only what changed is sent. `calendar`: the one it's moved
    /// to with them, a target's id ("" only Friday); none, where it is.
    func editEvent(_ e: Snapshot.Event, title: String, start: String, end: String, location: String, notes: String,
                   alert: Int? = nil, calendar: String? = nil) async {
        var input: [String: Any] = ["id": e.id]
        let alerted = snapshot?.alerts == true && alert != e.alertMin  // only when you changed it (a calendar's stays)
        if alerted { input["alert_min"] = alert ?? NSNull() }
        if title != e.title { input["title"] = title }
        if start != e.start || end != e.end { input["start"] = start; input["end"] = end }
        if location != (e.location ?? "") { input["location"] = location }
        if notes != (e.notes ?? "") { input["notes"] = notes }
        var all: [Making] = []
        if input.count > 1 {
            all.append(Making(name: "edit", input: input,
                              shows: .eventEdited(eventId: e.id, title: input["title"] as? String,
                                                  start: input["start"] as? String, end: input["end"] as? String,
                                                  location: input["location"] as? String, notes: input["notes"] as? String,
                                                  alert: alerted ? .some(alert) : .none),
                              says: "Saved"))  // the Mac's event editor's
        }
        if let calendar { all.append(moving(e, to: calendar)) }
        if !all.isEmpty { await send(all) }
    }

    /// Might not happen: planned loosely, Friday doesn't count on it; or it will.
    func loosely(_ itemId: Int, _ tentative: Bool) async {
        await send("edit", ["id": itemId, "certainty": tentative ? "tentative" : "planned"],
                   shows: .loosely(itemId: itemId, tentative: tentative))
    }

    func drop(_ itemId: Int) async {
        await send("drop", ["id": itemId], shows: .dropped(itemId: itemId))
    }

    /// A meal on its day's list, the day made when it's the first.
    static func listing(_ meal: Snapshot.Meals.Meal, in meals: Snapshot.Meals) -> Snapshot.Meals {
        var meals = meals
        var days = meals.days ?? []
        if let i = days.firstIndex(where: { $0.date == meal.date }) {
            days[i].meals = (days[i].meals ?? []) + [meal]
        } else {
            days.insert(Snapshot.Meals.MealDay(date: meal.date, meals: [meal]), at: 0)
        }
        meals.days = days
        return meals
    }

    /// A repeating to-do from this one on, deleted from its To-do card: its times from its own on.
    func seriesFrom(todo: Snapshot.Todo, seriesId: Int) async {
        await send("series_delete", ["id": seriesId, "from_id": todo.id, "from_calendar": false],
                   shows: .seriesFrom(seriesId: seriesId, start: todo.due ?? todo.release ?? "", ended: false))
    }

    /// A repeat's times from this one on deleted (on its calendar too, when asked), or this one made the last.
    func seriesFrom(_ block: Snapshot.Block, seriesId: Int, fromCalendar: Bool = false, endHere: Bool = false) async {
        if endHere {
            await send("series_end", ["id": seriesId, "last_id": block.itemId],
                       shows: .seriesFrom(seriesId: seriesId, start: block.start, ended: true))
        } else {
            await send("series_delete", ["id": seriesId, "from_id": block.itemId, "from_calendar": fromCalendar],
                       shows: .seriesFrom(seriesId: seriesId, start: block.start, ended: false))
        }
    }

    /// What you'll do in an event's time: go, work through it, or skip it; an optional one (gym) gone to is kept.
    func choose(_ event: Snapshot.Event, _ choice: String) async {
        let chose = Making(name: "event_choice", input: ["id": event.id, "choice": choice],
                           shows: .chose(eventId: event.id, choice: choice))
        let kept = Making(name: "event_keep", input: ["id": event.id, "going": choice == "going"], shows: .undone)
        await send(event.optional == true && (choice == "going") != (event.going == true) ? [kept, chose] : [chose])
    }

    /// An event to another calendar, as Calendar's Calendar row moves it (11 Dec): `to` a target's id, "" only Friday.
    func moveCalendar(_ event: Snapshot.Event, to: String) async { await send([moving(event, to: to)]) }

    private func moving(_ event: Snapshot.Event, to: String) -> Making {
        let target = snapshot?.calendarTargets?.first { $0.id == to }
        return Making(name: "event_calendar", input: ["id": event.id, "calendar": to],
                      shows: .recalendared(eventId: event.id, name: target?.name, color: target?.color))
    }

    func skip(_ block: Snapshot.Block) async {
        // the Mac's skip names the time's own item (13 Dec, the review: sent by its key, the Mac refused every one)
        await send("skip", ["id": block.itemId], shows: .skipped(key: block.key, itemId: block.itemId))
    }

    /// An answer to what Friday learned against a rule of yours (its key without "learned:"), as the Mac's Inbox sends it.
    func resolve(_ decision: Snapshot.Decision, option: String) async {
        let key = decision.key.hasPrefix("learned:") ? String(decision.key.dropFirst("learned:".count)) : decision.key
        await send("conflict_resolve", ["key": key, "option": option], shows: .answered(decision: decision.key))
    }

    /// A break Friday saw coming, taken or not.
    func takeBreak(_ decision: Snapshot.Decision, take: Bool) async {
        await send("break_suggestion", ["key": decision.key, "take": take], shows: .answered(decision: decision.key))
    }

    func leaveLate(_ decision: Snapshot.Decision) async {
        await send("late_accept", ["item_ids": decision.late.map(\.itemId)], shows: .answered(decision: decision.key))
    }

    func keepLock(_ decision: Snapshot.Decision) async {
        guard let pin = decision.pinId else { return }
        await send("lock_keep", ["pin_ids": [pin]], shows: .answered(decision: decision.key))
    }

    func letMove(_ decision: Snapshot.Decision) async {
        guard let pin = decision.pinId else { return }
        await send("resolve", ["unlock_pin_ids": [pin]], shows: .answered(decision: decision.key))
    }

    /// Undone at once (13 Dec, the review: nothing changed until the Mac's next snapshot): the change it undoes no
    /// longer shown, when it's still the phone's to show.
    func undo(_ said: Said) async {
        guard let command = said.undo else { return }
        sent.removeAll { $0.commandId == command && ours($0) }
        await send("undo", ["command_id": command], shows: .undone)
    }

    // MARK: - reading the zone

    private func record(of sent: Sent) -> LinkRecord {
        LinkRecord(type: "Command", name: "command/\(sent.id)", fields: ["name": sent.name, "input": sent.input])
    }

    /// An answer, taken: whether it was this phone's (another's is left in the zone for it).
    private func heard(_ result: LinkRecord) -> Bool {
        let id = LinkZone.id(of: result.name)
        if givenUp.contains(id) { return true }  // its question given up: nobody's now
        if let waiting = asking.removeValue(forKey: id) {  // a question's answer: to whoever asked, nothing changed
            let ok = result.fields["ok"] == "true"
            // its answer packed in the message (PhoneLink.answer), else why not, in words
            waiting.resume(returning: ok ? result.fields["message"].flatMap(LinkZone.unpacked).map(Asked.answer) ?? .unanswered
                                         : .refused(result.fields["message"] ?? "Friday on your Mac couldn't answer"))
            return true
        }
        guard let index = sent.firstIndex(where: { $0.id == id }) else { return false }
        let ok = result.fields["ok"] == "true"
        var message = result.fields["message"] ?? (ok ? "Done" : "Friday on your Mac couldn't do that")
        if ok, message == "Added", case .addedEvent(let title, _, _, _, _) = sent[index].change {
            message = "Added \(title)"  // as the Mac's new-event pane says it (web/src/shell/EventPane.tsx)
        }
        if ok, let says = sent[index].says {  // as the Mac's page words it, never its log's "2026-11-12T18:15" (12 Dec)
            message = says
        }
        // an Undo is its Mac's own number: none on another's plan (24 Dec, the audit: it went to the Mac that shows)
        let undoable = ok && sent[index].name != "undo" && ours(sent[index])
        say(Said(message: message, ok: ok, undo: undoable ? result.fields["command_id"].flatMap { Int($0) } : nil))
        if ok {
            sent[index].answered = true
            sent[index].generation = result.fields["generation"].flatMap { Int($0) }
            sent[index].commandId = result.fields["command_id"].flatMap { Int($0) }
        } else {
            sent.remove(at: index)  // refused: as it was, and the Mac's words say why
        }
        return true
    }

    /// How long this phone's Mac has been quiet, seconds, before another Mac's plan is shown: longer than one that's on
    /// ever is (it saves its own every 10 minutes at the least, PhoneLink.heartbeat).
    static let quiet: TimeInterval = 15 * 60

    /// What a round read, in the zone's order, oldest first: the answers, and the snapshots, each weighed against the
    /// answers before it alone (24 Dec, the audit: a plan saved just before an answer, read with it, was taken for one
    /// that has the change, and it went from the screen till the next plan). On a first look the newest snapshot; then
    /// this phone keeps to that Mac's, and shows another's, weighed last, once its own has been quiet (23 Dec, the audit:
    /// with Friday on two Macs it went from one's plan to the other's and back). The names of the answers it heard.
    private func take(_ records: [LinkRecord]) -> [String] {
        let own = mac
        var read: [String] = []
        var others: [LinkRecord] = []
        for record in records {
            switch record.type {
            case "Result":
                if heard(record) { read.append(record.name) }
            case "Snapshot" where own == nil || record.fields["mac"] == nil || record.fields["mac"] == own:
                seen(record)
            case "Snapshot":
                others.append(record)
            default:
                break
            }
        }
        for record in others { seen(record, after: Phone.quiet) }
        return read
    }

    /// A snapshot record's fields read, when this phone can: a newer Friday's, or a shape it doesn't know, is said, never a
    /// blank screen.
    private func readable(_ fields: [String: String]) -> Snapshot? {
        guard let body = fields["body"] else { return nil }
        if let version = fields["version"].flatMap({ Int($0) }), version > Snapshot.version {
            if !newerMac { newerMac = true }
            return nil
        }
        guard let read = Snapshot.read(body) else {
            if !unreadable { unreadable = true }
            return nil
        }
        if unreadable { unreadable = false }
        return read
    }

    /// A snapshot, shown when it was made no earlier than `after` seconds past the one that shows.
    private func seen(_ record: LinkRecord, after: TimeInterval = 0) {
        guard let read = readable(record.fields) else { return }
        // another Mac's older one, by the moment it was made (13 Dec, the review: compared as the Mac's local times,
        // a snapshot made after the Mac's clock went back (flying west, autumn's change) was taken for an older one)
        if let current = snapshot?.moment, let then = read.moment, then < current + after { return }
        if let mac, mac != record.fields["mac"] {
            saying.removeAll { $0.undo != nil }  // an Undo is that Mac's own number
            let waiting = sent.filter { ours($0) && !$0.answered }.count
            if waiting > 0 { say(Said(message: Phone.waitingWords(waiting), ok: false, undo: nil)) }
        }
        // the Mac saves its plan again every ten minutes, unchanged: that's no other plan
        if read.plan != snapshot?.plan { planned = Clock.now() }
        let changed = read.generation != snapshot?.generation || read.plan != snapshot?.plan || read.todos != snapshot?.todos
        if look == nil { look = read.look ?? .standard }  // the first plan here: as that Mac looks
        snapshot = read
        snapshotFields = record.fields
        if changed { pages.moved(mac: mac) }
        sent.removeAll { ours($0) && $0.isIn(read) }  // made by the Mac before it saved this, and in its plan: in it now
        for index in sent.indices where sent[index].answered && ours(sent[index]) { sent[index].seen = true }  // its plan still to come
    }

    // MARK: - a change on top of a snapshot

    /// The main timer gone: the last one timed alongside goes on as the main one, as the Mac's Now bar has it
    /// (now/instant.ts stopped; 18 Dec: with only one alongside left, the phone's Now bar showed nothing of it).
    private static func promote(_ s: inout Snapshot) {
        s.timer = s.alongside?.last
        if s.timer != nil { s.alongside?.removeLast() }
    }

    /// The Mac's shortest sitting (its Settings start at 5 minutes): under it, a sitting counts for nothing.
    static let shortestSitting = 5

    /// What a timer timed, until `until`, as a sitting on the calendar (as the Mac's sessions are drawn), and as time done
    /// on its to-do (23 Dec, the audit: after Pause its card still said "Start", the whole length to do): shown until the
    /// Mac's own comes with its next snapshot.
    private static func sat(_ s: inout Snapshot, _ t: Snapshot.Timer, until: String) {
        guard let id = t.itemId, let start = t.started, until > start else { return }
        let preset = s.todos.first { $0.id == id }?.preset
        let sitting = Snapshot.Block(key: "S\(id)@\(start)", itemId: id, title: t.title ?? "", preset: preset, start: start,
                                     end: until, fixed: false, paint: nil)
        s.plan.sessions = (s.plan.sessions ?? []).filter { $0.key != sitting.key } + [sitting]
        guard let ran = Words.minutes(from: start, to: until), ran >= shortestSitting,
              let i = s.todos.firstIndex(where: { $0.id == id }) else { return }
        s.todos[i] = s.todos[i].underWay(ran)
        s.todos[i].leftAfter = nil  // that sitting's; the Mac says the next one's
    }

    static func apply(_ change: Change, to snapshot: Snapshot, local: Int) -> Snapshot {
        var s = snapshot
        switch change {
        case .added(let words):
            s.todos.append(Snapshot.Todo(id: local, title: words))
        case .addedEvent(let title, let start, let end, let alert, let calendar):
            var e = Snapshot.Event(id: local, title: title, start: start, end: end, preset: "Event")
            e.alertMin = alert
            if let calendar { (e.calendar, e.savesToCalendar) = (calendar, true) }
            s.plan.fixed.append(e)
        case .started(let itemId, let title, let at, let began):
            // as the Mac's Start: what was timed stops, the main timer and those alongside, each a sitting at once
            // (18 Dec: Switch left the others running until the Mac's answer)
            for t in [s.timer].compactMap({ $0 }) + (s.alongside ?? []) { sat(&s, t, until: at) }
            s.alongside = []
            s.timer = Snapshot.Timer(itemId: itemId, title: title, started: at, began: began, minutes: 0)
        case .stopped(let itemId, let done, let at):
            let item = itemId ?? s.timer?.itemId
            let main = itemId == nil || s.timer?.itemId == itemId
            // what it timed, a sitting at once (18 Dec: a pause left a hole until the Mac's sitting came)
            if let at, let t = main ? s.timer : s.alongside?.first(where: { $0.itemId == itemId }) {
                sat(&s, t, until: at)
            }
            // done takes its timer with it (23 Dec, the audit: moved up here too, the one alongside went as well)
            if done, let item {
                s = apply(.done(itemId: item, at: at), to: s, local: local)
            } else if main {
                promote(&s)
            } else {
                s.alongside?.removeAll { $0.itemId == item }
            }
        case .done(let itemId, let at):
            if var finished = s.todos.first(where: { $0.id == itemId }) {  // done today: shown so at once (Show done, its card)
                finished.status = "done"
                s.doneToday = [finished] + (s.doneToday ?? []).filter { $0.id != itemId }
            }
            s.todos.removeAll { $0.id == itemId }
            s.dues?.removeAll { $0.itemId == itemId }  // no longer due (23 Dec, the audit: "3 due" still counted it)
            // its blocks from then on go, as the Mac's next plan drops them; what was begun before stays (18 Dec), to the
            // tap (23 Dec, the audit: whole, the Now bar went on with it: "Now, until 3pm", Start and Done again)
            s.plan.blocks.removeAll { b in b.itemId == itemId && (at.map { b.start >= $0 } ?? true) }
            if let at {
                for i in s.plan.blocks.indices where s.plan.blocks[i].itemId == itemId && s.plan.blocks[i].end > at {
                    s.plan.blocks[i].end = at
                }
            }
            if s.timer?.itemId == itemId { promote(&s) }
            s.alongside?.removeAll { $0.itemId == itemId }
        case .skipped(let key, let itemId):
            s.plan.blocks.removeAll { $0.key == key }
            if let itemId {  // that time's own item: an event's time, or a repeating to-do's, off at once (18 Dec)
                s.plan.fixed.removeAll { $0.id == itemId }
                s.todos.removeAll { $0.id == itemId }
                s.dues?.removeAll { $0.itemId == itemId }
            }
        case .startedAt(let itemId, let at):  // the timer on it, the main one or one beside it, from then
            if s.timer?.itemId == itemId { s.timer?.started = at; s.timer?.began = nil; s.timer?.elapsedS = nil }
            s.alongside = s.alongside?.map { t in var t = t; if t.itemId == itemId { t.started = at; t.began = nil; t.elapsedS = nil }; return t }
        case .startedAlongside(let itemId, let title, let at, let began):
            s.alongside = (s.alongside ?? []) + [Snapshot.Timer(itemId: itemId, title: title, started: at, began: began, minutes: 0)]
        case .settled(let key, let done):
            // done, or missed (planned again: where, the Mac says), as the Mac's plan draws it (18 Dec: it went)
            s.plan.blocks = s.plan.blocks.map { b in var b = b; if b.key == key { b.state = done ? "done" : "missed" }; return b }
        case .pinned(let itemId, let how, let key):  // as the Mac pins: the block it's on; let go, all of its pins
            s.plan.blocks = s.plan.blocks.map { b in
                var b = b
                if b.itemId == itemId && (key == nil || b.key == key) { b.pinned = how }
                return b
            }
        case .moved(let key, let itemId, let start, let end, let how):
            // the block held; when a new plan came while it was (23 Dec), the item's block that starts where it was let go
            // (the Mac's pin, or the plan's own), else its nearest to where it was that isn't pinned, timed or done
            let mine = s.plan.blocks.indices.filter { s.plan.blocks[$0].itemId == itemId && !s.plan.blocks[$0].isFixed }
            let free = mine.filter { let b = s.plan.blocks[$0]; return b.pinned == nil && b.look == nil && b.state == nil }
            let was = key.split(separator: "@").last.map(String.init) ?? start
            let away = { (at: Int) in abs(Words.minutes(from: was, to: s.plan.blocks[at].start) ?? .max) }
            guard let at = s.plan.blocks.firstIndex(where: { $0.key == key })
                ?? mine.first(where: { s.plan.blocks[$0].start == start }) ?? free.min(by: { away($0) < away($1) }) else { break }
            s.plan.blocks[at].key = "\(key.split(separator: "@").first ?? "T")@\(start)"  // it names its start
            s.plan.blocks[at].start = start
            s.plan.blocks[at].end = end
            s.plan.blocks[at].pinned = how
        case .eventEdited(let id, let title, let start, let end, let location, let notes, let alert):
            s.plan.fixed = s.plan.fixed.map { e in
                var e = e
                if e.id == id {
                    if let title { e.title = title }
                    if let start { e.start = start }
                    if let end { e.end = end }
                    if let location { e.location = location }
                    if let notes { e.notes = notes }
                    if let alert { e.alertMin = alert }
                }
                return e
            }
        case .loosely(let itemId, let tentative):
            s.plan.blocks = s.plan.blocks.map { b in var b = b; if b.itemId == itemId { b.tentative = tentative }; return b }
            s.todos = s.todos.map { t in var t = t; if t.id == itemId { t.certainty = tentative ? "tentative" : "planned" }; return t }
        case .dropped(let itemId):
            // what you time, deleted: its timer stops at once, as the Mac's delete stops it (18 Dec); one alongside goes on
            // as the main one (23 Dec, the audit: the Now bar, which reads that one, said you were free)
            if s.timer?.itemId == itemId { promote(&s) }
            s.alongside?.removeAll { $0.itemId == itemId }
            s.todos.removeAll { $0.id == itemId }
            s.dues?.removeAll { $0.itemId == itemId }
            s.plan.blocks.removeAll { $0.itemId == itemId }
            s.plan.fixed.removeAll { $0.id == itemId }
        case .seriesFrom(let seriesId, let start, let ended):
            let goes = { (at: String?) in at.map { ended ? $0 > start : $0 >= start } ?? false }
            let gone = Set(s.plan.fixed.filter { $0.seriesId == seriesId && goes($0.start) }.map(\.id)
                           + s.todos.filter { $0.seriesId == seriesId && goes($0.due ?? $0.release) }.map(\.id))
            s.plan.fixed.removeAll { gone.contains($0.id) }
            s.todos.removeAll { gone.contains($0.id) }
            s.dues?.removeAll { gone.contains($0.itemId) }
            s.plan.blocks.removeAll { gone.contains($0.itemId) }
        case .recalendared(let eventId, let name, let color):
            s.plan.fixed = s.plan.fixed.map { e in
                var e = e
                if e.id == eventId {
                    e.calendar = name
                    e.calendarColor = color
                    e.savesToCalendar = name != nil
                }
                return e
            }
        case .chose(let eventId, let choice):
            s.plan.fixed = s.plan.fixed.map { e in
                var e = e
                if e.id == eventId {
                    // an all-day one keeps its day or doesn't, crossed out when skipped (fields.py event_facts)
                    if e.isAllDay { (e.blocksTime, e.leftOut) = (choice == "going", choice == "skip" ? "skipped" : nil); return e }
                    e.leftOut = choice == "skip" ? "skipped" : choice == "through" ? "through" : nil
                    if e.optional == true { (e.going, e.givesWayTo) = (choice == "going", nil) }  // chosen: not asked now
                }
                return e
            }
        case .answered(let decision):
            s.decisions.removeAll { $0.key == decision }
        case .undone:
            break
        case .mealStarted(let kind, let at):
            // each its own id, never another's (13 Dec, the review: two at -1, and the second meal drew nothing)
            let day = s.words.planningDay(at)  // as the Mac files it: a snack at 12:30am is still the day before's
            s.meals?.eating = Snapshot.Meals.Meal(id: local, kind: kind, date: day, start: at, end: nil)
            s.meals?.next = nil
        case .mealEnded(let at):
            if var meal = s.meals?.eating {  // eaten: on today's list at once
                meal.end = at
                s.meals?.eating = nil
                s.meals = s.meals.map { Self.listing(meal, in: $0) }
            }
        case .mealSkipped(let kind, let day):
            let skipped = Snapshot.Meals.Meal(id: local, kind: kind, date: day, start: nil, end: nil, skipped: true)
            s.meals = s.meals.map { Self.listing(skipped, in: $0) }
            s.meals?.next = nil
        case .sleepMarked(let kind, let at):
            if kind == "up" { s.sleep?.up = at }
            if kind == "ready" { s.sleep?.ready = at }
            if kind == "done" { s.sleep?.done = at }
            if kind == "bed" || kind == "up" { s.sleep?.tap(kind, at: at) }
            s.sleep?.next = Snapshot.Sleep.after[kind]
        case .napStarted(let at):
            s.sleep?.napping = Snapshot.Sleep.Nap(start: at)
        case .napEnded:
            s.sleep?.napping = nil
        case .pickedWay(_, let blocks):
            // the way's blocks over its span, at once, as the Mac's Pick this shows them (18 Dec); what's before stays
            guard let from = blocks.map(\.start).min(), let to = blocks.map(\.end).max() else { break }
            s.plan.blocks = s.plan.blocks.filter { $0.start < from || $0.start >= to } + blocks
        case .ticked(let date, let itemId, let ticked):
            guard let d = s.breakDays?.firstIndex(where: { $0.date == date }),
                  let t = s.breakDays?[d].items.firstIndex(where: { $0.itemId == itemId }) else { break }
            s.breakDays?[d].items[t].ticked = ticked
            let count = s.breakDays?[d].items.filter(\.ticked).count
            s.breakDays?[d].vacation?.ticked = count
            if let day = s.days?.firstIndex(where: { $0.date == date }) { s.days?[day].vacation?.ticked = count }
        case .reopened(let itemId):
            if var open = s.doneToday?.first(where: { $0.id == itemId }) {
                open.status = "todo"
                s.doneToday?.removeAll { $0.id == itemId }
                if !s.todos.contains(where: { $0.id == itemId }) { s.todos.append(open) }
                // due again, as the Mac marks one (commands/calendar.py dues: not where a soft repeat's window ends)
                if let due = open.due, open.seriesId == nil || open.firmness == "hard",
                   s.dues?.contains(where: { $0.itemId == itemId }) == false {
                    s.dues?.append(Snapshot.Due(itemId: itemId, title: open.title, due: due))
                }
            }
        }
        return s
    }
}
