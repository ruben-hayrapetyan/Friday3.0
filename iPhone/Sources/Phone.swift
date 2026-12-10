import Combine
import Foundation

/// The phone's clock: now, unless it's told to live ahead, as `fridayd demo --shift-minutes` serves a Friday ahead for
/// screen tests (FRIDAY_SHIFT_MINUTES; tests/phone/demo.py --at). Never set outside tests.
enum Clock {
    static let shift = Double(ProcessInfo.processInfo.environment["FRIDAY_SHIFT_MINUTES"] ?? "") ?? 0
    static func now(_ date: Date = Date()) -> Date { date.addingTimeInterval(shift * 60) }
}

/// A change made on this phone, as it shows here until the Mac's next snapshot has it (UI principles §2: every tap
/// shows its result at once, the Mac after).
enum Change: Equatable {
    case added(String)  // the words typed into Add, as quick add reads them on the Mac
    case addedEvent(title: String, start: String, end: String)
    case started(itemId: Int, title: String, at: String)
    case stopped(done: Bool)
    case done(itemId: Int)
    case skipped(key: String)
    case answered(decision: String)  // an Inbox question answered
    case undone
}

/// A change sent to the Mac: a command record (LinkZone.swift) with its id, until it's answered and then shown.
struct Sent: Equatable {
    let id: String
    let name: String
    let input: String  // JSON
    let change: Change
    let local: Int  // negative: the id a to-do added here has until the Mac gives it one
    var saved = false  // in the zone: false while offline, saved on the next round
    var answered = false  // the Mac made it: shown as it was until a snapshot made after has it
}

/// What came of a change, in Friday's words, with Undo when it can be undone (UI principles §1: anything that can be
/// undone just happens, with Undo in its toast).
struct Said: Equatable {
    let message: String
    let ok: Bool
    let undo: Int?  // the command to undo: the Mac's id for it
}

/// Friday on your iPhone: the snapshot the Mac saved, the changes made here on top of it, and what came of them.
@MainActor
final class Phone: ObservableObject {
    @Published private(set) var snapshot: Snapshot?
    @Published private(set) var sent: [Sent] = []
    @Published private(set) var said: Said?
    @Published private(set) var looked = false  // the zone has been read once: no snapshot then means no Mac yet
    @Published private(set) var reachable = true
    @Published var iCloud: String?  // what keeps this iPhone from your iCloud, when something does
    @Published private(set) var newerMac = false  // the Mac's Friday is newer than this phone's: update the phone

    private let store: RecordStore
    private var token: String?
    private var counter = 0

    init(store: RecordStore) {
        self.store = store
    }

    /// The snapshot with the changes made here on top: what every screen shows.
    var shown: Snapshot? {
        guard var shown = snapshot else { return nil }
        for each in sent {
            shown = Phone.apply(each.change, to: shown, local: each.local)
        }
        shown.badge = shown.decisions.count
        return shown
    }

    /// Whether a to-do shown is one added here that the Mac hasn't shown yet.
    static func isSending(_ todo: Snapshot.Todo) -> Bool { todo.id < 0 }

    /// One round: changes not yet saved are saved, then what changed in the zone is read: results, then snapshots.
    func refresh() async {
        for index in sent.indices where !sent[index].saved {
            if (try? await store.save(record(of: sent[index]))) != nil { sent[index].saved = true }
        }
        guard let found = try? await store.changes(since: token) else {
            reachable = false
            return
        }
        reachable = true
        for record in found.records {
            switch record.type {
            case "Result": heard(record)
            case "Snapshot": seen(record)
            default: break
            }
        }
        token = found.token
        looked = true
    }

    /// Keeps reading the zone while the app is open (iCloud tells the phone when it changes in step 3).
    func follow(every seconds: Double = 2) async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
        }
    }

    /// A change made here: shown at once, sent as a command for the Mac to make.
    func send(_ name: String, _ input: [String: Any], shows change: Change) async {
        counter += 1
        let id = "\(UUID().uuidString.lowercased())-\(counter)"
        let json = (try? JSONSerialization.data(withJSONObject: input, options: [.sortedKeys]))
            .flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        sent.append(Sent(id: id, name: name, input: json, change: change, local: -counter))
        said = nil
        if (try? await store.save(record(of: sent[sent.count - 1]))) != nil, let index = sent.firstIndex(where: { $0.id == id }) {
            sent[index].saved = true
        }
    }

    func dismiss() { said = nil }

    // MARK: - the actions each screen offers, with the Mac's commands (registry.PHONE_COMMANDS)

    func add(_ typed: String) async {
        let words = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        await send("add", ["text": words], shows: .added(words))
    }

    /// An event, as the Mac's new-event pane sends it (web/src/shell/EventPane.tsx): shown on the calendar at once.
    func addEvent(_ draft: EventDraft) async {
        guard let input = draft.input else { return }
        await send("add", input, shows: .addedEvent(title: draft.title.trimmingCharacters(in: .whitespaces),
                                                    start: draft.start, end: draft.end))
    }

    func start(_ itemId: Int, _ title: String) async {
        let at = Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now())
        await send("start", ["id": itemId], shows: .started(itemId: itemId, title: title, at: at))
    }

    func stop(done: Bool) async {
        await send("stop", done ? ["done": true] : [:], shows: .stopped(done: done))
    }

    func done(_ itemId: Int) async {
        await send("done", ["id": itemId], shows: .done(itemId: itemId))
    }

    func skip(_ block: Snapshot.Block) async {
        await send("skip", ["key": block.key], shows: .skipped(key: block.key))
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

    func undo(_ said: Said) async {
        guard let command = said.undo else { return }
        await send("undo", ["command_id": command], shows: .undone)
    }

    // MARK: - reading the zone

    private func record(of sent: Sent) -> LinkRecord {
        LinkRecord(type: "Command", name: "command/\(sent.id)", fields: ["name": sent.name, "input": sent.input])
    }

    private func heard(_ result: LinkRecord) {
        let id = LinkZone.id(of: result.name)
        guard let index = sent.firstIndex(where: { $0.id == id }) else { return }
        let ok = result.fields["ok"] == "true"
        var message = result.fields["message"] ?? (ok ? "Done" : "Friday on your Mac couldn't do that")
        if ok, message == "Added", case .addedEvent(let title, _, _) = sent[index].change {
            message = "Added \(title)"  // as the Mac's new-event pane says it (web/src/shell/EventPane.tsx)
        }
        let undoable = ok && sent[index].name != "undo"
        said = Said(message: message, ok: ok, undo: undoable ? result.fields["command_id"].flatMap { Int($0) } : nil)
        if ok {
            sent[index].answered = true
        } else {
            sent.remove(at: index)  // refused: as it was, and the Mac's words say why
        }
    }

    private func seen(_ record: LinkRecord) {
        guard let body = record.fields["body"] else { return }
        if let version = record.fields["version"].flatMap({ Int($0) }), version > Snapshot.version {
            newerMac = true
            return
        }
        guard let read = Snapshot.read(body) else { return }
        if let current = snapshot, read.made < current.made { return }  // another Mac's older one
        snapshot = read
        sent.removeAll { $0.answered }  // made by the Mac before it saved this: in it now
    }

    // MARK: - a change on top of a snapshot

    static func apply(_ change: Change, to snapshot: Snapshot, local: Int) -> Snapshot {
        var s = snapshot
        switch change {
        case .added(let words):
            s.todos.append(Snapshot.Todo(id: local, title: words))
        case .addedEvent(let title, let start, let end):
            s.plan.fixed.append(Snapshot.Event(id: local, title: title, start: start, end: end, preset: "Event"))
        case .started(let itemId, let title, let at):
            s.timer = Snapshot.Timer(itemId: itemId, title: title, started: at, minutes: 0)
        case .stopped(let done):
            if done, let item = s.timer?.itemId { s = apply(.done(itemId: item), to: s, local: local) }
            s.timer = nil
        case .done(let itemId):
            s.todos.removeAll { $0.id == itemId }
            s.plan.blocks.removeAll { $0.itemId == itemId }
            if s.timer?.itemId == itemId { s.timer = nil }
        case .skipped(let key):
            s.plan.blocks.removeAll { $0.key == key }
        case .answered(let decision):
            s.decisions.removeAll { $0.key == decision }
        case .undone:
            break
        }
        return s
    }
}
