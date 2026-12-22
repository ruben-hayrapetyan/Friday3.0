import Foundation

/// A calendar's repeat, drawn on the phone (11 Dec, the user: "what's stopping the calendar from being shown 10 years
/// ahead", then "do the proper fix"): sent once, as the calendar keeps it, rather than every time of it for years
/// (src/friday/core/repeats.py gives the parts; tests/phone/repeats.json holds what each day should show, as
/// `dateutil` expands it, and iPhone/Tests checks this against every day of it). Drawn from `after`, where what was
/// read time by time ends; until its end; never on a time taken out of it. Local wall-clock times throughout: a 7pm
/// class stays at 7pm when the clocks change.
struct Repeat: Decodable, Equatable {
    var title: String
    var calendar: String? = nil
    var calendarColor: String? = nil
    var category: String? = nil
    var categoryColor: String? = nil
    var filtered: Bool? = nil
    var hiddenCalendar: String? = nil
    var leftOut: String? = nil
    var location: String? = nil
    var start: String  // its first time, "2026-09-01T19:00"
    var minutes: Int
    var allDay: Bool? = nil
    var gone: [String]? = nil  // times taken out of it
    var after: String  // drawn from here on
    var rule: Rule

    struct Rule: Decodable, Equatable {
        var freq: String  // DAILY, WEEKLY, MONTHLY, YEARLY
        var interval: Int
        var byDay: [String]  // "TU", or numbered in a month: "2TU", "-1FR"
        var byMonthDay: [Int]  // from the month's end when below zero
        var byMonth: [Int]
        var until: String?  // its last time, at most
        var wkst: String  // the day its weeks start on
    }

    static let ids = 2_000_000_000  // an id of its own for each time drawn: never an item's, nor a time ahead's
    static let codes = ["Sun": "SU", "Mon": "MO", "Tue": "TU", "Wed": "WE", "Thu": "TH", "Fri": "FR", "Sat": "SA"]
    static let order = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]

    /// Its time on `day`, if it falls then: the start, at its first time's hour.
    func starts(on day: String) -> String? {
        let at = "\(day)T\(start.dropFirst(11).prefix(5))"
        guard at >= start, at >= after, rule.until.map({ at <= $0 }) ?? true, !(gone ?? []).contains(at),
              falls(on: day) else { return nil }
        return at
    }

    /// Whether `day` is one of its days, as RFC 5545 counts them (only the parts the server sends: `drawable`).
    func falls(on day: String) -> Bool {
        guard let d = Words.ymd(day), let s = Words.ymd(start), let code = Self.codes[Words.weekday(day)] else { return false }
        let days: [(Int, String)] = rule.byDay.compactMap(Self.numbered)
        let length = Self.length(d.year, d.month)
        let dayOK: () -> Bool = {  // the days of a month it names: by date, by (numbered) weekday, both
            Self.dated(d.day, rule.byMonthDay, length) && Self.named(d.day, code, days, length)
        }
        let monthOK = rule.byMonth.isEmpty || rule.byMonth.contains(d.month)
        switch rule.freq {
        case "DAILY":
            guard let gap = Words.days(from: String(start.prefix(10)), to: day), gap % rule.interval == 0 else { return false }
            return monthOK && dayOK()
        case "WEEKLY":
            let wanted = days.isEmpty ? [Self.codes[Words.weekday(String(start.prefix(10)))] ?? ""] : days.map(\.1)
            guard wanted.contains(code), monthOK,
                  let a = weekStart(String(start.prefix(10))), let b = weekStart(day),
                  let gap = Words.days(from: a, to: b) else { return false }
            return (gap / 7) % rule.interval == 0
        case "MONTHLY":
            let months = (d.year - s.year) * 12 + d.month - s.month
            guard months % rule.interval == 0, monthOK else { return false }
            return rule.byMonthDay.isEmpty && days.isEmpty ? d.day == s.day : dayOK()
        case "YEARLY":
            guard (d.year - s.year) % rule.interval == 0 else { return false }
            if rule.byMonthDay.isEmpty && days.isEmpty {  // its date each year (a 29 February, only in leap years)
                let inMonth: Bool = rule.byMonth.isEmpty ? d.month == s.month : monthOK
                return inMonth && d.day == s.day
            }
            return monthOK && dayOK()
        default:
            return false
        }
    }

    /// The day its week starts on, as its WKST says: the weeks an every-other-week counts.
    private func weekStart(_ day: String) -> String? {
        guard let code = Self.codes[Words.weekday(day)], let at = Self.order.firstIndex(of: code),
              let first = Self.order.firstIndex(of: rule.wkst) else { return nil }
        return Words.adding(-((at - first + 7) % 7), to: day)
    }

    /// Whether a month's `day` is one of `dates` (below zero: from the month's end, -1 its last).
    static func dated(_ day: Int, _ dates: [Int], _ length: Int) -> Bool {
        if dates.isEmpty { return true }
        for n in dates where (n > 0 && n == day) || (n < 0 && length + 1 + n == day) { return true }
        return false
    }

    /// Whether a month's `day`, a `code` weekday, is one of `days` (numbered: its place among them in the month).
    static func named(_ day: Int, _ code: String, _ days: [(Int, String)], _ length: Int) -> Bool {
        if days.isEmpty { return true }
        for (n, c) in days where c == code {
            if n == 0 { return true }
            let place: Int = n > 0 ? (day - 1) / 7 + 1 : -((length - day) / 7 + 1)
            if place == n { return true }
        }
        return false
    }

    /// "2TU" → (2, "TU"), "-1FR" → (-1, "FR"), "MO" → (0, "MO").
    static func numbered(_ token: String) -> (Int, String)? {
        let code = String(token.suffix(2)), number = token.dropLast(2)
        guard order.contains(code) else { return nil }
        if number.isEmpty || number == "+" { return (0, code) }
        return Int(number).map { ($0, code) }
    }

    static func length(_ year: Int, _ month: Int) -> Int {
        let leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0
        return [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
    }

    /// A local time `minutes` later ("2026-09-01T19:00" + 120 → "2026-09-01T21:00").
    static func later(_ local: String, by minutes: Int) -> String {
        guard let at = Words.utcMinutes(local) else { return local }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let c = calendar.dateComponents([.year, .month, .day, .hour, .minute],
                                        from: Date(timeIntervalSince1970: Double(at + minutes) * 60))
        return String(format: "%04d-%02d-%02dT%02d:%02d", c.year!, c.month!, c.day!, c.hour!, c.minute!)
    }
}

extension Snapshot {
    /// The repeats' times that may show on `date`: those starting from the day their length reaches back to, to the
    /// next morning (before your day start it's still this day), as events the calendar draws like any other.
    func repeating(around date: String) -> [Event] {
        guard let all = repeats, !all.isEmpty, let base = Words.days(from: "2020-01-01", to: date) else { return [] }
        var out: [Event] = []
        var days: [Int: String] = [:]  // the days around it, worked out once for every repeat (22 Dec)
        for (i, r) in all.enumerated() {
            let back = max(1, (r.minutes + 1439) / 1440)  // a long weekend away reaches back its days
            for offset in -back...1 {
                guard let day = days[offset] ?? Words.adding(offset, to: date) else { continue }
                days[offset] = day
                guard let at = r.starts(on: day) else { continue }
                out.append(Event(id: Repeat.ids + i * 100_000 + base + offset, title: r.title, start: at,
                                 end: Repeat.later(at, by: r.minutes), preset: nil, color: nil, chromaColor: nil,
                                 categoryColor: r.categoryColor, calendarColor: r.calendarColor, calendar: r.calendar,
                                 hiddenCalendar: r.hiddenCalendar, filtered: r.filtered, leftOut: r.leftOut,
                                 location: r.location, ahead: true))
            }
        }
        return out
    }
}
