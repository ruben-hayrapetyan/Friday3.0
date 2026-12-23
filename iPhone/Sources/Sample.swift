import Combine
import Foundation

/// Friday on your iPhone without a Mac: a sample week to try it with (12 Dec, for App Review and anyone curious, from
/// "See a sample week" on the no-Mac screen). Resources/SampleWeek.json is what a Mac's Friday sends the phone
/// (tests/phone/sample_week.py made it: the screen tests' made-up student, Alex, at 2pm on Thursday 12 Nov 2026). It's
/// a zone of its own on this phone: each change is answered at once, in the Mac's words, and stays here until you
/// leave; nothing is sent anywhere, and with no Mac there's nothing to undo against, so no Undo.
final class SampleStore: RecordStore {
    private(set) var records: [LinkRecord]
    let made: String  // the sample's moment, on its clock: "2026-11-12T14:00"
    let timezone: String

    /// The Mac's word for each change it makes (its toasts, as the phone shows them); a pin, a move, an edit are
    /// worded by the phone itself (Sent.says).
    static let words = [
        "add": "Added", "start": "Started", "stop": "Stopped", "started_at": "Saved", "done": "Done",
        "reopen": "Open again", "skip": "Skipped", "drop": "Deleted", "pin": "Pinned", "unpin": "Unpinned",
        "edit": "Saved", "event_choice": "Saved", "event_calendar": "Moved", "resolve": "Answered",
        "late_accept": "Left late", "meal_start": "Eating", "meal_end": "Eaten", "meal_skip": "Skipped",
        "sleep_mark": "Saved", "nap_start": "Napping", "nap_end": "Saved", "vacation_tick": "Ticked off",
    ]

    init?(json: Data) {
        guard let object = try? JSONSerialization.jsonObject(with: json) as? [String: Any],
              let made = object["made"] as? String, let timezone = object["timezone"] as? String,
              let body = LinkZone.packed(json) else { return nil }
        self.made = made
        self.timezone = timezone
        records = [LinkRecord(type: "Snapshot", name: "snapshot/sample",
                              fields: ["version": "\(object["version"] ?? 1)", "made": made, "mac": "sample", "body": body])]
    }

    /// The sample the app carries.
    static func bundled() -> SampleStore? {
        guard var json = Bundle.main.url(forResource: "SampleWeek", withExtension: "json")
            .flatMap({ try? Data(contentsOf: $0) }) else { return nil }
        // the screen tests' look (FRIDAY_SAMPLE_LOOK: the Mac's, as its settings keep it): the sample dressed in it
        if let look = ProcessInfo.processInfo.environment["FRIDAY_SAMPLE_LOOK"],
           let worn = try? JSONSerialization.jsonObject(with: Data(look.utf8)),
           var object = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any] {
            object["look"] = worn
            json = (try? JSONSerialization.data(withJSONObject: object)) ?? json
        }
        // the screen tests' break (FRIDAY_SAMPLE_BREAK: a break day's list, as the Mac's vacation_day says it): its
        // day put on it, its list beside
        if let given = ProcessInfo.processInfo.environment["FRIDAY_SAMPLE_BREAK"],
           let day = (try? JSONSerialization.jsonObject(with: Data(given.utf8))) as? [String: Any],
           let date = day["date"] as? String,
           var object = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any] {
            object["days"] = ((object["days"] as? [[String: Any]]) ?? []).map { d in
                var d = d
                if d["date"] as? String == date { d["vacation"] = day["vacation"] }
                return d
            }
            object["break_days"] = [day]
            json = (try? JSONSerialization.data(withJSONObject: object)) ?? json
        }
        return SampleStore(json: json)
    }

    /// Minutes from `now` to the sample's moment: the phone's clock while it's open, so it's that Thursday at 2pm.
    func shift(from now: Date = Date()) -> Double {
        guard let at = Words.date(made, in: timezone) else { return 0 }
        // rounded up: its clock starts on the minute it was made, never the one before (13 Dec: rounded, the store's
        // shots read "1:58pm" under a status bar at 2:00)
        return (at.timeIntervalSince(now) / 60).rounded(.up)
    }

    /// The Mac planned again, for the screen tests (FRIDAY_SAMPLE_WHILE_HELD): the work still to come half an hour later,
    /// each block's key with it, as a new plan's are.
    func replan() {
        guard let json = records.first?.fields["body"].flatMap(LinkZone.unpacked),
              var object = (try? JSONSerialization.jsonObject(with: json)) as? [String: Any],
              var plan = object["plan"] as? [String: Any], let blocks = plan["blocks"] as? [[String: Any]] else { return }
        let later = { (at: Any?) in (at as? String).map { Repeat.later($0, by: 30) } ?? "" }
        plan["blocks"] = blocks.map { b in
            guard let start = b["start"] as? String, start > made, let id = b["item_id"] as? Int else { return b }
            var b = b
            (b["start"], b["end"]) = (later(start), later(b["end"]))
            b["key"] = "T\(id)@\(later(start))"
            return b
        }
        object["plan"] = plan
        object["made"] = Repeat.later(made, by: 1)
        object["made_utc"] = nil  // the local time says it
        guard let body = (try? JSONSerialization.data(withJSONObject: object)).flatMap(LinkZone.packed) else { return }
        var fields = records[0].fields
        (fields["made"], fields["body"]) = (Repeat.later(made, by: 1), body)
        records.append(LinkRecord(type: "Snapshot", name: "snapshot/sample", fields: fields))
    }

    func save(_ record: LinkRecord) async throws {
        guard record.type == "Command" else { return }
        let name = record.fields["name"] ?? ""
        if ["why_not", "other_way"].contains(name) {  // a question the Mac's planner answers: the sample has none
            records.append(LinkRecord(type: "Result", name: "result/\(LinkZone.id(of: record.name))",
                                      fields: ["ok": "false", "command": name,
                                               "message": "Friday on your Mac looks for this; the sample week can't."]))
            return
        }
        records.append(LinkRecord(type: "Result", name: "result/\(LinkZone.id(of: record.name))",
                                  fields: ["ok": "true", "message": Self.words[name] ?? "Done", "command": name]))
    }

    func delete(_ name: String) async throws {}

    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        let after = min(Int(token ?? "0") ?? 0, records.count)
        return (Array(records[after...]), [], String(records.count))
    }

    func words(for error: Error) -> String { "" }
}

/// The sample week, open or not: its own Phone, on the sample's clock; leaving puts the clock back.
@MainActor
final class SampleSwitch: ObservableObject {
    @Published private(set) var phone: Phone?
    private(set) var store: SampleStore?  // its made-up Mac
    var quiet = false  // the App Store's screenshots: the sample without its banner

    func open(_ sample: SampleStore? = SampleStore.bundled()) {
        guard let store = sample else { return }
        Clock.shift = store.shift()
        // the App Store's pictures (FRIDAY_HOLD_CLOCK, iPhone/store-shots.sh): held at the sample's minute, the one
        // their status bar shows (16 Dec: a tour past the minute read 2:09 over a 2:10pm now line)
        if ProcessInfo.processInfo.environment["FRIDAY_HOLD_CLOCK"] != nil { Clock.hold(Words.date(store.made, in: store.timezone)) }
        self.store = store
        phone = Phone(store: store, sample: true)
    }

    func close() {
        Clock.shift = Clock.given
        Clock.hold(nil)
        store = nil
        phone = nil
    }
}
