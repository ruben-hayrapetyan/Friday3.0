import Foundation

/// The calendar's day and the to-do list, worked out from the snapshot without drawing them (iPhone/test.sh tests
/// these): where each block sits on the day's timeline, what's on now, and To-do's sections and search.
enum Day {
    /// A block placed on its day's timeline: minutes from the day's start (your day start, as the Mac's day runs), and
    /// its column among the blocks it overlaps.
    struct Placed: Identifiable, Equatable {
        let block: Snapshot.Block
        let top: Int
        let length: Int
        let column: Int
        let columns: Int
        var id: String { block.key }
    }

    /// Minutes from the start of `date`'s planning day to `local`.
    static func minutes(_ local: String, on date: String, dayStart: String) -> Int? {
        Words.minutes(from: "\(date)T\(dayStart)", to: local)
    }

    /// The day's blocks laid out as a calendar lays out events: side by side where they overlap, each cluster of
    /// overlapping blocks sharing the width, each block in the first column free; clipped to the day.
    static func layout(_ blocks: [Snapshot.Block], on date: String, dayStart: String) -> [Placed] {
        let spans = blocks.compactMap { b -> (block: Snapshot.Block, top: Int, end: Int)? in
            guard let a = minutes(b.start, on: date, dayStart: dayStart),
                  let z = minutes(b.end, on: date, dayStart: dayStart), z > 0, a < 1440 else { return nil }
            return (b, max(0, a), min(1440, max(z, a + 1)))
        }.sorted { ($0.top, $0.end, $0.block.key) < ($1.top, $1.end, $1.block.key) }
        var out: [Placed] = []
        var cluster: [(block: Snapshot.Block, top: Int, end: Int, column: Int)] = []
        var clusterEnd = Int.min
        func flush() {
            let columns = (cluster.map(\.column).max() ?? -1) + 1
            out += cluster.map { Placed(block: $0.block, top: $0.top, length: $0.end - $0.top, column: $0.column,
                                        columns: columns) }
            cluster = []
        }
        for span in spans {
            if span.top >= clusterEnd {
                flush()
                clusterEnd = span.end
            } else {
                clusterEnd = max(clusterEnd, span.end)
            }
            var column = 0
            while cluster.contains(where: { $0.column == column && $0.end > span.top }) { column += 1 }
            cluster.append((span.block, span.top, span.end, column))
        }
        flush()
        return out
    }

    /// What's on now, as the Mac's Now bar says it (web/src/now/Dock.tsx): the timer, else the block at this time
    /// (work before an event it's over), else free time until the next block today.
    enum Now: Equatable {
        case timing(itemId: Int, title: String, since: String?, block: Snapshot.Block?)
        case on(Snapshot.Block)
        case free(next: Snapshot.Block?)
    }

    static func now(_ s: Snapshot, at local: String) -> Now {
        let today = s.day(s.words.planningDay(local))
        let at = today.filter { $0.start <= local && local < $0.end }
        if let timer = s.timer, let item = timer.itemId {
            return .timing(itemId: item, title: timer.title ?? "", since: timer.started,
                           block: at.first { $0.itemId == item })
        }
        if let block = at.first(where: { !$0.isFixed }) ?? at.first { return .on(block) }
        return .free(next: today.first { $0.start > local })
    }

    /// How much of a block's time has gone by at `local`: 0 before it starts, 1 once it's over.
    static func progress(_ block: Snapshot.Block, at local: String) -> Double {
        guard let length = Words.minutes(from: block.start, to: block.end), length > 0,
              let gone = Words.minutes(from: block.start, to: local) else { return 0 }
        return min(1, max(0, Double(gone) / Double(length)))
    }

    // MARK: - To-do

    /// To-do's sections, as the Mac's To-do page names them grouped by when (web/src/lib/todo.ts SECTIONS).
    static let sections = ["Today", "This week", "Later", "Someday", "Ongoing", "Waiting on"]

    /// A to-do's section (web/src/lib/todo.ts sectionOf): waiting on something, ongoing, else by its next block or
    /// its due: today, within the week, later, or someday without either.
    static func section(of todo: Snapshot.Todo, next: String?, today: String) -> String {
        if !(todo.waitingOn ?? []).isEmpty { return "Waiting on" }
        if todo.amount == "open" { return "Ongoing" }
        guard let day = (next ?? todo.due).map({ String($0.prefix(10)) }) else { return "Someday" }
        if day <= today { return "Today" }
        return day < (Words.adding(7, to: today) ?? today) ? "This week" : "Later"
    }

    /// Whether a to-do is one a search finds: every word typed in its title or its kind, case and accents aside.
    static func matches(_ todo: Snapshot.Todo, _ query: String) -> Bool {
        let words = query.split(whereSeparator: \.isWhitespace)
        let haystack = "\(todo.title) \(todo.preset ?? "")"
        return words.allSatisfy { haystack.range(of: $0, options: [.caseInsensitive, .diacriticInsensitive]) != nil }
    }
}

extension Snapshot {
    /// Each item's next block's start.
    var nextBlocks: [Int: String] {
        var next: [Int: String] = [:]
        for block in plan.blocks where next[block.itemId].map({ block.start < $0 }) ?? true {
            next[block.itemId] = block.start
        }
        return next
    }

    /// To-do in its sections, in the order work happens, what a search finds; what you just added, still on its way
    /// to the Mac, first. Sections with nothing in them aren't shown.
    func todoSections(today: String, query: String = "") -> [(name: String, todos: [Todo])] {
        let next = nextBlocks
        let found = todoList.filter { Day.matches($0, query) }
        let sending = found.filter { $0.id < 0 }
        var out: [(name: String, todos: [Todo])] = sending.isEmpty ? [] : [("", sending)]
        for name in Day.sections {
            let rows = found.filter { $0.id >= 0 && Day.section(of: $0, next: next[$0.id], today: today) == name }
            if !rows.isEmpty { out.append((name, rows)) }
        }
        return out
    }
}
