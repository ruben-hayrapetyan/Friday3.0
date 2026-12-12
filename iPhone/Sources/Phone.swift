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
    case stopped(itemId: Int?, done: Bool)  // nil: the main timer; else one timed alongside it
    case done(itemId: Int)
    case skipped(key: String)
    case startedAlongside(itemId: Int, title: String, at: String)
    case settled(key: String, done: Bool)  // a past block: done, or not (planned again)
    case pinned(itemId: Int, how: String?)  // "preferred" (pinned here), nil (Friday decides)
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

    private var localNow: String { Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now()) }

    /// Eating now, as the Mac's Now bar's Eating now: the meal it's time for, or the one you chose.
    func mealStart(_ kind: String) async {
        await send("meal_start", ["kind": kind], shows: .mealStarted(kind: kind, at: localNow))
    }

    func mealEnd() async {
        await send("meal_end", [:], shows: .mealEnded(at: localNow))
    }

    func mealSkip(_ kind: String) async {
        await send("meal_skip", ["kind": kind], shows: .mealSkipped(kind: kind, day: String(localNow.prefix(10))))
    }

    /// Done with work, going to bed, up, ready to work: the Mac's sleep taps.
    func sleepMark(_ kind: String) async {
        await send("sleep_mark", ["kind": kind], shows: .sleepMarked(kind: kind, at: localNow))
    }

    func napStart() async {
        await send("nap_start", [:], shows: .napStarted(at: localNow))
    }

    func napEnd() async {
        await send("nap_end", [:], shows: .napEnded)
    }

    func start(_ itemId: Int, _ title: String) async {
        let at = Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now())
        await send("start", ["id": itemId], shows: .started(itemId: itemId, title: title, at: at))
    }

    /// The main timer stopped, or one timed alongside it (`itemId`), as the Mac's Dock stops either; done marks it done.
    func stop(_ itemId: Int? = nil, done: Bool) async {
        var input: [String: Any] = done ? ["done": true] : [:]
        if let itemId { input["id"] = itemId }
        await send("stop", input, shows: .stopped(itemId: itemId, done: done))
    }

    func done(_ itemId: Int) async {
        await send("done", ["id": itemId], shows: .done(itemId: itemId))
    }

    /// Something else timed too, as the Mac's card's Alongside: what you're timing goes on.
    func startAlongside(_ itemId: Int, _ title: String) async {
        let at = Words.localNow(snapshot?.timezone ?? TimeZone.current.identifier, at: Clock.now())
        await send("start", ["id": itemId, "alongside": true], shows: .startedAlongside(itemId: itemId, title: title, at: at))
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
                               "from_start": block.start, "from_end": block.end], shows: .pinned(itemId: block.itemId, how: "preferred"))
        } else {
            await send("unpin", ["id": block.itemId], shows: .pinned(itemId: block.itemId, how: nil))
        }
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
        if event.optional == true, (choice == "going") != (event.going == true) {
            await send("event_keep", ["id": event.id, "going": choice == "going"], shows: .undone)
        }
        await send("event_choice", ["id": event.id, "choice": choice], shows: .chose(eventId: event.id, choice: choice))
    }

    /// An event to another calendar, as Calendar's Calendar row moves it (11 Dec): `to` a target's id, "" only Friday.
    func moveCalendar(_ event: Snapshot.Event, to: String) async {
        let target = snapshot?.calendarTargets?.first { $0.id == to }
        await send("event_calendar", ["id": event.id, "calendar": to],
                   shows: .recalendared(eventId: event.id, name: target?.name, color: target?.color))
    }

    func skip(_ block: Snapshot.Block) async {
        await send("skip", ["key": block.key], shows: .skipped(key: block.key))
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
        case .stopped(let itemId, let done):
            let item = itemId ?? s.timer?.itemId
            if done, let item { s = apply(.done(itemId: item), to: s, local: local) }
            if itemId == nil || s.timer?.itemId == itemId { s.timer = nil }
            s.alongside?.removeAll { $0.itemId == item }
        case .done(let itemId):
            if var finished = s.todos.first(where: { $0.id == itemId }) {  // done today: shown so at once (Show done, its card)
                finished.status = "done"
                s.doneToday = [finished] + (s.doneToday ?? []).filter { $0.id != itemId }
            }
            s.todos.removeAll { $0.id == itemId }
            s.plan.blocks.removeAll { $0.itemId == itemId }
            if s.timer?.itemId == itemId { s.timer = nil }
            s.alongside?.removeAll { $0.itemId == itemId }
        case .skipped(let key):
            s.plan.blocks.removeAll { $0.key == key }
        case .startedAlongside(let itemId, let title, let at):
            s.alongside = (s.alongside ?? []) + [Snapshot.Timer(itemId: itemId, title: title, started: at, minutes: 0)]
        case .settled(let key, let done):
            if done {
                s.plan.blocks = s.plan.blocks.map { b in var b = b; if b.key == key { b.state = "done" }; return b }
            } else {
                s.plan.blocks.removeAll { $0.key == key }  // planned again: where, the Mac says
            }
        case .pinned(let itemId, let how):
            s.plan.blocks = s.plan.blocks.map { b in var b = b; if b.itemId == itemId { b.pinned = how }; return b }
        case .loosely(let itemId, let tentative):
            s.plan.blocks = s.plan.blocks.map { b in var b = b; if b.itemId == itemId { b.tentative = tentative }; return b }
            s.todos = s.todos.map { t in var t = t; if t.id == itemId { t.certainty = tentative ? "tentative" : "planned" }; return t }
        case .dropped(let itemId):
            s.todos.removeAll { $0.id == itemId }
            s.plan.blocks.removeAll { $0.itemId == itemId }
            s.plan.fixed.removeAll { $0.id == itemId }
        case .seriesFrom(let seriesId, let start, let ended):
            let goes = { (at: String?) in at.map { ended ? $0 > start : $0 >= start } ?? false }
            let gone = Set(s.plan.fixed.filter { $0.seriesId == seriesId && goes($0.start) }.map(\.id)
                           + s.todos.filter { $0.seriesId == seriesId && goes($0.due ?? $0.release) }.map(\.id))
            s.plan.fixed.removeAll { gone.contains($0.id) }
            s.todos.removeAll { gone.contains($0.id) }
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
                    e.leftOut = choice == "skip" ? "skipped" : choice == "through" ? "through" : nil
                    if e.optional == true { e.going = choice == "going" }
                }
                return e
            }
        case .answered(let decision):
            s.decisions.removeAll { $0.key == decision }
        case .undone:
            break
        case .mealStarted(let kind, let at):
            s.meals?.eating = Snapshot.Meals.Meal(id: -1, kind: kind, date: String(at.prefix(10)), start: at, end: nil)
            s.meals?.next = nil
        case .mealEnded(let at):
            if var meal = s.meals?.eating {  // eaten: on today's list at once
                meal.end = at
                s.meals?.eating = nil
                s.meals = s.meals.map { Self.listing(meal, in: $0) }
            }
        case .mealSkipped(let kind, let day):
            let skipped = Snapshot.Meals.Meal(id: -1, kind: kind, date: day, start: nil, end: nil, skipped: true)
            s.meals = s.meals.map { Self.listing(skipped, in: $0) }
            s.meals?.next = nil
        case .sleepMarked(let kind, let at):
            if kind == "up" { s.sleep?.up = at }
            if kind == "ready" { s.sleep?.ready = at }
            if kind == "done" { s.sleep?.done = at }
            s.sleep?.next = Snapshot.Sleep.after[kind]
        case .napStarted(let at):
            s.sleep?.napping = Snapshot.Sleep.Nap(start: at)
        case .napEnded:
            s.sleep?.napping = nil
        case .reopened(let itemId):
            if var open = s.doneToday?.first(where: { $0.id == itemId }) {
                open.status = "todo"
                s.doneToday?.removeAll { $0.id == itemId }
                if !s.todos.contains(where: { $0.id == itemId }) { s.todos.append(open) }
            }
        }
        return s
    }
}
