import Foundation

/// Try elsewhere, as the Mac's block card has it (web/src/plan/Elsewhere.tsx; 17 Dec, the user chose it for the
/// phone): the cheapest other place for a block, asked of Friday on your Mac (why_not), with what it costs rule by
/// rule, and a Move there.
enum Elsewhere {
    /// The Mac's answer (WhyNotOut): where the block could go instead, and what that costs or why it can't.
    struct Found: Decodable, Equatable {
        var key: String
        var toStart: String?
        var toEnd: String? = nil  // where the moved block would end: what's left of one under way is shorter
        var wall: String?
        var difference: [String: Int]
        var total: Int
        var note: String? = nil
    }

    /// Whether a block offers it, as the Mac's card: work that's planned, not an event, a deadline, nor something past
    /// (a sitting you timed, a block missed or counted done), nor on its way to the Mac.
    static func offered(_ b: Snapshot.Block) -> Bool {
        !b.isFixed && b.look == nil && b.state == nil && b.itemId > 0 && b.itemId < Snapshot.aheadIDs
    }

    /// With nowhere to offer: the server's note (the block under way or being timed), else what keeps it where it is.
    static func nowhere(_ found: Found) -> String {
        if let note = found.note { return note }
        return found.wall.map { "Nowhere else it can go (\($0))." } ?? "Nowhere else is better."
    }

    /// "Tue 2pm costs 0.9 points more:", or "costs no more.".
    static func cost(_ found: Found, _ words: Words, today: String) -> String {
        let when = words.startWhen(found.toStart ?? "", today: today)
        return found.total > 0 ? "\(when) costs \(String(format: "%.1f", Double(found.total) / 100)) points more:"
                               : "\(when) costs no more."
    }

    /// What it costs rule by rule, by each rule's sentence (its name in words, without one), the biggest first:
    /// "+1.2" more, "-0.3" less.
    static func lines(_ found: Found, rules: [String: String]) -> [(String, String)] {
        found.difference.filter { $0.value != 0 }
            .sorted { abs($0.value) != abs($1.value) ? abs($0.value) > abs($1.value) : $0.key < $1.key }
            .map { name, d in
                (rules[name] ?? name.replacingOccurrences(of: "_", with: " "),
                 (d > 0 ? "+" : "") + String(format: "%.1f", Double(d) / 100))
            }
    }

    /// Where the block moved would end: the server's, else the block's length on.
    static func movedEnd(_ found: Found, length: Int) -> String {
        found.toEnd ?? Words.shifted(found.toStart ?? "", by: length)
    }
}

extension JSONDecoder {
    /// The Mac's JSON, its snake_case keys as Swift names.
    static var snake: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }
}
