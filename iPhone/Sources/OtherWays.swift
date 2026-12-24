import Foundation

/// Other ways to plan the week, as the Mac finds them (web/src/plan/finding.ts, OtherWays.tsx; 17 Dec, the user chose
/// them for the phone): asked of Friday on your Mac one at a time (other_way, a seed each, about half a minute of
/// planning on a full term) until two unlike your plan and each other come back, each shown as it comes.
enum OtherWays {
    /// Another way to plan the same work (OtherWay).
    struct Way: Decodable, Equatable {
        var weights: [String: Double]
        var seed: Int
        var summary: String
        var blocks: [Snapshot.Block]
        var hours: Double
        var sessions: Int
        var late: [String: Double]  // title → hours late
        var ruleTotals: [String: Int]
        var signature: String = ""  // two ways with the same one are the same way
    }

    /// One seed's answer (OneWayOut): its way, none when it came out as your plan.
    struct OneWay: Decodable {
        var way: Way?
        var tries: Int
        var wanted: Int
    }

    /// The search under way (finding.ts Finding).
    struct Finding: Equatable {
        enum State: Equatable { case planning, done, stopped, failed(String) }
        var began: Date
        var wayBegan: Date
        var tried = 0
        var tries = 6
        var wanted = 2
        var ways: [Way] = []
        var state = State.planning
        var lastSeconds: Double? = nil  // how long one way took, last time

        init(began: Date, lastSeconds: Double? = nil) {
            self.began = began
            wayBegan = began
            self.lastSeconds = lastSeconds
        }

        /// One seed's answer: its way kept unless it's one already found; done with enough ways or no seeds left.
        func found(_ way: Way?, tries: Int, wanted: Int, now: Date) -> Finding {
            guard state == .planning else { return self }
            var next = self
            if let way, !ways.contains(where: { $0.signature == way.signature }) { next.ways.append(way) }
            next.tried += 1
            next.tries = tries
            next.wanted = wanted
            next.lastSeconds = now.timeIntervalSince(wayBegan)
            next.wayBegan = now
            if next.ways.count >= wanted || next.tried >= tries { next.state = .done }
            return next
        }

        func stopped() -> Finding { var f = self; if f.state == .planning { f.state = .stopped }; return f }
        func failed(_ why: String) -> Finding { var f = self; if f.state == .planning { f.state = .failed(why) }; return f }
    }

    /// The minute of the day the ways' little weeks start at: 8am, or the hour of the earliest work any of the ways has in
    /// them, the same on every card so they compare, as the Mac's (web/src/plan/OtherWays.tsx stripFrom; 24 Dec, the audit:
    /// work at 6am was drawn at 8, over what was there).
    static func stripFrom(_ ways: [Way], today: String) -> Int {
        let past = Words.adding(7, to: today) ?? today
        let starts = ways.flatMap(\.blocks).map(\.start).filter { Words.calendarDay($0) >= today && $0 < past }
        return min(480, starts.map { Words.hourMinute($0).0 * 60 }.min() ?? 480)
    }

    /// "12s", "1m 05s".
    static func seconds(_ s: Double) -> String {
        let whole = max(0, Int(s))
        return whole < 60 ? "\(whole)s" : "\(whole / 60)m \(String(format: "%02d", whole % 60))s"
    }

    /// Each of the ways wanted: found, being planned (with its seconds), or next.
    static func slots(_ f: Finding, now: Date) -> [(way: Way?, line: String)] {
        (0..<f.wanted).map { i in
            if i < f.ways.count { return (f.ways[i], "") }
            if i > f.ways.count || f.state != .planning { return (nil, f.state == .planning ? "Next" : "Not planned") }
            let again = f.tried > f.ways.count ? ", another try: the last came out like yours" : ""
            return (nil, "Planning way \(i + 1)… \(seconds(now.timeIntervalSince(f.wayBegan)))\(again)")
        }
    }

    /// Whether they're planned afresh as they're opened (finding.ts stale): none yet, a failure, or found over ten minutes
    /// ago, as your week has moved on (23 Dec, the audit: the morning's ways came back in the evening as if new).
    static func stale(_ f: Finding?, now: Date) -> Bool {
        guard let f else { return true }
        if case .failed = f.state { return true }
        return f.state != .planning && now.timeIntervalSince(f.began) > 600
    }

    /// The line under the title, and once it's slow, that you needn't wait (the Mac's: "Friday says when they're
    /// ready"; on the phone the search goes on with the sheet closed, and shows when it's opened again).
    static func heading(_ f: Finding, now: Date) -> (String, String?) {
        switch f.state {
        case .planning:
            let each = f.lastSeconds.map { ", about \(max(5, Int(($0 / 5).rounded()) * 5))s each" } ?? ""
            let ready = f.ways.isEmpty ? "Each shows here as it's ready" : "\(f.ways.count) of \(f.wanted) ready"
            let note = now.timeIntervalSince(f.began) >= 8 ? "You can close this: the ways keep coming while it's closed." : nil
            return ("Planning your week two more ways\(each). \(ready).", note)
        case .stopped:
            return (f.ways.isEmpty ? "Stopped." : "Stopped: the ways found so far.", nil)
        case .done:
            switch f.ways.count {
            case 0: return ("No other way would change much.", nil)
            case 1: return ("Another way to plan your week.", nil)
            default: return ("Two other ways to plan your week.", nil)
            }
        case .failed(let why):
            return (why, nil)
        }
    }

    /// A way's facts, as the Mac's card tags them: its hours, sittings, and how many would be late.
    static func tags(_ way: Way) -> [String] {
        let hours = way.hours == way.hours.rounded() ? String(Int(way.hours)) : String(way.hours)
        return ["\(hours) h", "\(way.sessions) sitting\(way.sessions == 1 ? "" : "s")", way.late.isEmpty ? "nothing late" : "\(way.late.count) late"]
    }
}
