import Foundation

/// Times and lengths as Friday on your Mac writes them (web/src/lib/format.ts and lib/time.ts), so the phone's words
/// are the Mac's (C143: "its words kept the same as the Mac's"). Times are local to the Mac's zone, as the snapshot
/// gives them: "2026-10-19T14:30".
struct Words {
    var clock: String = "12h"  // your Clock setting: "12h" or "24h"
    var dayStart: String = "04:00"  // when your planning day turns

    static let weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    static let monthNames = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                             "October", "November", "December"]
    static let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    /// "2:30pm" or "14:30".
    func clockTime(_ local: String) -> String {
        let (hour, minute) = Words.hourMinute(local)
        if clock == "24h" { return String(format: "%02d:%02d", hour % 24, minute) }
        let twelve = (hour + 11) % 12 + 1
        return "\(twelve)\(minute == 0 ? "" : String(format: ":%02d", minute))\(hour % 24 < 12 ? "am" : "pm")"
    }

    /// An event's alert, as the Mac's Alert row says it (web/src/shell/alerts.ts sayAlert, 21 Dec): "10 minutes
    /// before"; an all-day one's, a day and a time ("The day before at 9am"); "None".
    func alert(_ minutes: Int?, allDay: Bool) -> String {
        guard let minutes else { return "None" }
        let day = 24 * 60
        if allDay {
            let days = (minutes + day - 1) / day
            let at = days * day - minutes
            let time = clockTime(String(format: "%02d:%02d", at / 60, at % 60))
            let before = days == 0 ? "On the day" : days == 1 ? "The day before" : days == 7 ? "1 week before" : "\(days) days before"
            return "\(before) at \(time)"
        }
        if minutes == 0 { return "At its start" }
        let count = { (n: Int, unit: String) in "\(n) \(unit)\(n == 1 ? "" : "s")" }
        if minutes % (7 * day) == 0 { return "\(count(minutes / (7 * day), "week")) before" }
        if minutes % day == 0 { return "\(count(minutes / day, "day")) before" }
        let parts = [minutes / 60 > 0 ? count(minutes / 60, "hour") : "", minutes % 60 > 0 ? count(minutes % 60, "minute") : ""]
        return "\(parts.filter { !$0.isEmpty }.joined(separator: " ")) before"
    }

    /// When something starts, for a glance (23 Dec): "2pm" today, "Tue 2pm" within the week, "Nov 6, 2pm" further off.
    /// Never "end of day", as `when` says a due at your day's start.
    func at(_ local: String, today: String?) -> String {
        guard let day = Words.otherDay(local, today: today) else { return clockTime(local) }
        return "\(day)\(day.contains(" ") ? "," : "") \(clockTime(local))"
    }

    /// Its day, unless it's today's: "Tue", or "Nov 6" from a week off, when a weekday would read as a nearer one.
    static func otherDay(_ local: String, today: String?) -> String? {
        let date = calendarDay(local)
        guard let today, date != today, let parts = ymd(date) else { return nil }
        let off = days(from: today, to: date) ?? 7
        return (1..<7).contains(off) ? weekday(date) : "\(months[parts.month - 1]) \(parts.day)"
    }

    /// "2pm" today, "Tue 2pm" within the week, "Fri, Nov 6, 5pm" further off (US order, the user's choice 13 Dec); a
    /// bare date has no time. A time at your day start is the end of the day before.
    func when(_ local: String, today: String) -> String {
        dayEnded(by: local).map { "\(startWhen($0, today: today)), end of day" } ?? startWhen(local, today: today)
    }

    /// The day that ends at a time at your day start; none for any other time.
    private func dayEnded(by local: String) -> String? {
        guard local.count >= 16, String(local.dropFirst(11).prefix(5)) == dayStart else { return nil }
        return Words.adding(-1, to: String(local.prefix(10)))
    }

    /// When something starts, in the same words, as the Mac's (web/src/lib/format.ts startWhen): at your day start too, a
    /// flight on Wednesday at 4am is "Wed 4am" (24 Dec, the audit: "Tue, end of day").
    func startWhen(_ local: String, today: String) -> String {
        let date = String(local.prefix(10))
        let time = local.count > 10 ? clockTime(local) : ""
        if local.hasPrefix(today), !time.isEmpty { return time }
        let days = Words.days(from: today, to: date) ?? -1
        if days >= 0 && days < 7 { return time.isEmpty ? Words.weekday(date) : "\(Words.weekday(date)) \(time)" }
        return time.isEmpty ? Words.dayLabel(date) : "\(Words.dayLabel(date)), \(time)"
    }

    /// The day something's due, alone, where there's no room for its time: at your day start the day before, as `when` says
    /// it (24 Dec, the audit: "due Tue" for one due as Monday ends).
    func dueBy(_ due: String, today: String) -> String { startWhen(dayEnded(by: due) ?? String(due.prefix(10)), today: today) }

    /// "2:30–3pm", "2pm–3:30pm"'s short form "2–3:30pm" when both are pm, or "14:30–15:00".
    func span(_ start: String, _ end: String) -> String {
        let a = clockTime(start), b = clockTime(end)
        if clock == "24h" { return "\(a)–\(b)" }
        return a.suffix(2) == b.suffix(2) ? "\(a.dropLast(2))–\(b)" : "\(a)–\(b)"
    }

    /// When a block is, in a list's time column.
    func listTime(_ b: Snapshot.Block) -> String { b.isAllDay ? "all-day" : span(b.start, b.end) }

    /// When a block is, on its card, as the web says it (web/src/plan/wholeDay.ts cardTime): "Monday, Oct 19 · 2–3pm";
    /// an all-day event's days, to its last; and one of a day or more, the day it ends too (24 Dec, the audit: a trip
    /// from Friday 5pm to Sunday 2pm read "5–2pm").
    func cardTime(_ b: Snapshot.Block) -> String {
        let first = Words.calendarDay(b.start), day = Words.longDay(first)
        guard b.isAllDay else {
            guard (Words.minutes(from: b.start, to: b.end) ?? 0) >= 24 * 60 else { return "\(day) · \(span(b.start, b.end))" }
            return "\(day) · \(clockTime(b.start))–\(Words.longDay(Words.calendarDay(b.end))), \(clockTime(b.end))"
        }
        let last = Words.adding(-1, to: Words.calendarDay(b.end)) ?? first
        return "\(day)\(last == first ? "" : " to \(Words.longDay(last))") · all day"
    }

    /// "2h 30m", "45m".
    /// A running time as the Mac's timers count it (web/src/lib/format.ts hms): "4:05", "1:23:45".
    static func hms(_ seconds: Double) -> String {
        let s = max(0, Int(seconds))
        let h = s / 3600, m = s / 60 % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, s % 60) : String(format: "%d:%02d", m, s % 60)
    }

    static func dur(_ minutes: Int) -> String {
        let h = minutes / 60, r = minutes % 60
        return h > 0 ? "\(h)h\(r > 0 ? " \(r)m" : "")" : "\(r)m"
    }

    /// How late the plan finishes something, roughly: "30m", "3h", "2 days".
    static func lateBy(_ hours: Double) -> String {
        if hours >= 24 {
            let days = Int((hours / 24).rounded())
            return "\(days) day\(days == 1 ? "" : "s")"
        }
        return dur(max(15, Int((hours * 60 / 15).rounded()) * 15))
    }

    /// "Mon, Oct 19".
    static func dayLabel(_ date: String) -> String {
        guard let parts = ymd(date) else { return date }
        return "\(weekday(date)), \(months[parts.month - 1]) \(parts.day)"
    }

    /// "November", or "November 2027" in another year than `today`'s.
    static func monthTitle(_ date: String, today: String) -> String {
        guard let parts = ymd(date) else { return "" }
        let name = monthNames[parts.month - 1]
        return date.prefix(4) == today.prefix(4) ? name : "\(name) \(parts.year)"
    }

    /// "Thursday, Nov 12": a day named in full, as the calendar's detail says it.
    static func longDay(_ date: String) -> String {
        let full = ["Sun": "Sunday", "Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday",
                    "Fri": "Friday", "Sat": "Saturday"]
        let short = dayLabel(date)
        let day = weekday(date)
        return short.replacingOccurrences(of: day, with: full[day] ?? day, options: .anchored)
    }

    static func weekday(_ date: String) -> String {
        guard let parts = ymd(date), let day = utcDate(parts) else { return "" }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return weekdays[calendar.component(.weekday, from: day) - 1]
    }

    /// The calendar's date of a local time: its day runs midnight to midnight, as the Mac's Plan page draws days and
    /// says today (17 Dec, a test user: the phone's day began at 4am). Friday's planning day (below) stays behind it.
    static func calendarDay(_ local: String) -> String { String(local.prefix(10)) }

    /// Whether something from `start` to `end` shows on `date`'s calendar day: any of it between that midnight and the
    /// next (one ending at midnight is the day before's).
    static func covers(_ start: String, _ end: String, on date: String) -> Bool { covering(date)(start, end) }

    /// The same, asked of many: the day's midnights worked out once (22 Dec: again for each event and block, a full
    /// calendar's month took 180 ms).
    static func covering(_ date: String) -> (_ start: String, _ end: String) -> Bool {
        guard let next = adding(1, to: date) else { return { _, _ in false } }
        let from = "\(date)T00:00", to = "\(next)T00:00"
        return { start, end in start < to && end > from && (end > start || start >= from) }
    }

    /// The day a due is on: one as a planning day starts, where a repeat's window ends, is the end of the day before
    /// (web/src/lib/format.ts dueDay; 24 Dec, the audit: a problem set due "Mon, end of day" was listed under Tuesday).
    func dueDay(_ local: String) -> String {
        dayEnded(by: local) ?? String(local.prefix(10))
    }

    /// The planning day a local time belongs to: before your day start it's still the day before.
    func planningDay(_ local: String) -> String {
        let date = String(local.prefix(10))
        guard local.count >= 16, String(local.dropFirst(11).prefix(5)) < dayStart else { return date }
        return Words.adding(-1, to: date) ?? date
    }

    /// The time picked on a wheel of hours and minutes, as a moment gone by: today's, or yesterday's when that's still to
    /// come today (Dock.tsx startedOn; 23 Dec, the audit: 11:30pm picked at 8am was tonight, and sprang back to now).
    static func lately(_ picked: String, now: String) -> String {
        let today = String(now.prefix(10)), time = picked.dropFirst(11).prefix(5)
        return "\(time <= now.dropFirst(11).prefix(5) ? today : adding(-1, to: today) ?? today)T\(time)"
    }

    /// The time picked for when you stopped, as a moment: the first such time after you started, as the Mac takes it
    /// (Dock.tsx ForgotToStop, spanOn; 24 Dec, the audit: 11am picked on Tuesday for a timer left on since Monday at 10
    /// was Tuesday's, a day's work never done).
    static func stopped(_ picked: String, started: String) -> String {
        let day = calendarDay(started), at = "\(day)T\(picked.dropFirst(11).prefix(5))"
        return at > started ? at : "\(adding(1, to: day) ?? day)T\(picked.dropFirst(11).prefix(5))"
    }

    /// What a timer's time sheet says of the time picked (`lately`, `stopped`): its day when that's not today; or, for a stop,
    /// why it can't be: no later than the start, or still to come.
    func pickedWords(_ at: String, started: String, stopping: Bool, now: String) -> (words: String?, ok: Bool) {
        let today = Words.calendarDay(now)
        if stopping, at > now, at > started, Words.calendarDay(at) == Words.calendarDay(started) {
            return ("It's only \(clockTime(now)). Pick a time before that.", false)
        }
        if stopping, at <= started || at > now {
            let day = Words.dayGone(started, today: today).map { $0 == "Yesterday" ? " yesterday" : " on \($0)" } ?? ""
            return ("You started at \(clockTime(started))\(day). Pick a time after that.", false)
        }
        return (Words.dayGone(at, today: today).map { "\($0), \(clockTime(at))" }, true)
    }

    /// A day gone by, in words: "Yesterday", "Monday" within the week, "Monday, Oct 19" further back; today, none.
    private static func dayGone(_ local: String, today: String) -> String? {
        let date = calendarDay(local), ago = days(from: date, to: today) ?? 0
        if ago == 0 { return nil }
        if ago == 1 { return "Yesterday" }
        return ago < 7 ? String(longDay(date).prefix { $0 != "," }) : longDay(date)
    }

    /// Now, as a local time in the Mac's zone: "2026-10-19T14:30".
    static func localNow(_ timezone: String, at moment: Date = Date()) -> String {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = TimeZone(identifier: timezone) ?? .current
        format.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return format.string(from: moment)
    }

    /// A moment as local time to the second, "2026-10-19T14:05:23": a tap's, as the Mac reads one (18 Dec).
    static func localSeconds(_ timezone: String, at moment: Date = Date()) -> String {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = TimeZone(identifier: timezone) ?? .current
        format.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return format.string(from: moment)
    }

    /// A local time moved by minutes: "2026-10-19T23:30" by 60 is "2026-10-20T00:30".
    static func shifted(_ local: String, by minutes: Int) -> String {
        guard let at = utcMinutes(local) else { return local }
        let moved = Date(timeIntervalSince1970: Double(at + minutes) * 60)
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = TimeZone(identifier: "UTC")
        format.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return format.string(from: moved)
    }

    /// A local time in the Mac's zone as a moment, for a date picker; and back.
    static func date(_ local: String, in timezone: String) -> Date? {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = TimeZone(identifier: timezone) ?? .current
        format.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return format.date(from: String(local.prefix(16)))
    }

    /// A moment to the second in UTC, "2026-10-19T13:08:47Z", and back (a timer's start).
    static func instant(_ utc: String) -> Date? { ISO8601DateFormatter().date(from: utc) }
    static func utcSeconds(_ moment: Date) -> String { ISO8601DateFormatter().string(from: moment) }

    static func minutes(from start: String, to end: String) -> Int? {
        guard let a = utcMinutes(start), let b = utcMinutes(end) else { return nil }
        return b - a
    }

    // MARK: - plain date arithmetic on local strings, as the web does it (UTC days: no zone shifts a date)

    static func hourMinute(_ local: String) -> (Int, Int) {
        let time = local.suffix(5).split(separator: ":").compactMap { Int($0) }
        return time.count == 2 ? (time[0], time[1]) : (0, 0)
    }

    static func ymd(_ date: String) -> (year: Int, month: Int, day: Int)? {
        let parts = date.prefix(10).split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, (1...12).contains(parts[1]) else { return nil }
        return (parts[0], parts[1], parts[2])
    }

    static func utcDate(_ parts: (year: Int, month: Int, day: Int)) -> Date? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar.date(from: DateComponents(year: parts.year, month: parts.month, day: parts.day))
    }

    static func utcMinutes(_ local: String) -> Int? {
        guard let parts = ymd(local), let day = utcDate(parts) else { return nil }
        let (hour, minute) = local.count >= 16 ? hourMinute(String(local.prefix(16))) : (0, 0)
        return Int(day.timeIntervalSince1970 / 60) + hour * 60 + minute
    }

    static func days(from a: String, to b: String) -> Int? {
        guard let x = ymd(a).flatMap(utcDate), let y = ymd(b).flatMap(utcDate) else { return nil }
        return Int((y.timeIntervalSince(x) / 86400).rounded())
    }

    static func adding(_ days: Int, to date: String) -> String? {
        guard let day = ymd(date).flatMap(utcDate) else { return nil }
        let moved = day.addingTimeInterval(Double(days) * 86400)
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let c = calendar.dateComponents([.year, .month, .day], from: moved)
        return String(format: "%04d-%02d-%02d", c.year!, c.month!, c.day!)
    }
}
