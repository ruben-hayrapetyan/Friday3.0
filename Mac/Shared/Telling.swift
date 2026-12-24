import Foundation

/// What a device tells you from Friday's `notifications` (21 Dec, approved: UI/goals-4-2/notifications.html; the user
/// then chose "Only Friday's own"): Friday's own events at their alerts, and the Inbox's new things, each once. The Mac
/// app and the iPhone app both tell from it; each is quieted in its own Notifications settings, nothing in Friday.
enum Telling {
    struct Event: Codable, Equatable {
        var id: Int
        var title: String
        var start: String  // local
        var at: String  // when it alerts, with its offset
        var allDay: Bool?
        var location: String?
    }

    /// When an event starting at a local time in `zone` alerts, `before` minutes ahead, as the server says it: local, with
    /// its offset ("2026-10-19T12:50:00-04:00").
    static func at(_ start: String, before: Int, zone: String) -> String? {
        guard let zone = TimeZone(identifier: zone) else { return nil }
        let f = formatter
        f.timeZone = zone
        f.dateFormat = "yyyy-MM-dd'T'HH:mm"
        guard let begins = f.date(from: String(start.prefix(16))) else { return nil }
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ssxxx"
        return f.string(from: begins.addingTimeInterval(TimeInterval(-before * 60)))
    }

    struct Waiting: Codable, Equatable {
        var key: String  // what's kept as told: "decision:late", "suggestion:12"
        var title: String
    }

    struct Said: Codable, Equatable {
        var inbox: Bool  // Settings → Inbox notifications
        var clock: String?  // Friday's Clock setting, for the banners' times
        var events: [Event]
        var waiting: [Waiting]
    }

    /// The Inbox's new things to tell now, and what's seen after. A first look tells nothing (what's there already
    /// isn't new); with the switch off they're seen, not told; one answered is forgotten, so it's new if it comes back.
    static func inbox(_ said: Said, seen: Set<String>?) -> (tell: [Waiting], seen: Set<String>) {
        let now = Set(said.waiting.map(\.key))
        guard let seen else { return ([], now) }
        return (said.inbox ? said.waiting.filter { !seen.contains($0.key) } : [], now)
    }

    /// The banner for the Inbox's new things: one, what it is; several at once, counted.
    static func banner(_ tell: [Waiting]) -> (title: String, body: String)? {
        guard let first = tell.first else { return nil }
        return ("New in your Inbox", tell.count == 1 ? first.title : "\(tell.count) new things")
    }

    /// Whether there's anything to tell: only then is the system's question about notifications worth asking (23 Dec,
    /// the audit: it came up as Friday first opened, among its other questions).
    static func asks(_ said: Said) -> Bool {
        (said.inbox && !said.waiting.isEmpty) || !said.events.isEmpty
    }

    /// An event's banner: its title; when it starts and where ("1pm · Baker 200"; an all-day one, "Thu, all day"). One
    /// told on another day names the event's: "Fri 1pm", or "Oct 23, 1pm" from a week off, when a weekday would read as
    /// a nearer one (23 Dec, the audit: a day before, it said "1pm", as if today).
    static func banner(_ e: Event, clock: String) -> (title: String, body: String) {
        let off = days(from: e.at, to: e.start), far = off >= 7
        let time = time(e.start, clock: clock)
        let when = e.allDay == true ? "\(far ? date(e.start) : weekday(e.start)), all day"
            : far ? "\(date(e.start)), \(time)" : off == 0 ? time : "\(weekday(e.start)) \(time)"
        let place = e.location.map { $0.trimmingCharacters(in: .whitespaces) } ?? ""
        return (e.title, place.isEmpty ? when : "\(when) · \(place)")
    }

    /// What changes among the alerts waiting with the system: those no longer wanted (gone, moved, its alert changed)
    /// taken away, the new ones added; the rest left as they wait.
    static func reschedule(_ events: [Event], clock: String, waiting: [String]) -> (remove: [String], add: [Event]) {
        let id = { (e: Event) in Telling.id(e, clock: clock) }
        let wanted = Set(events.map(id))
        let ours = waiting.filter { $0.hasPrefix("friday.event.") }
        return (ours.filter { !wanted.contains($0) }, events.filter { !waiting.contains(id($0)) })
    }

    /// The id its alert goes by: the event, its moment and what it says, so one moved, renamed or in another room (23
    /// Dec, the last audit: its alert still said the old) is a new one and the old is taken away. "at": it waits for its
    /// moment; those from before waited for a time on the clock on the wall, so they're set again.
    static func id(_ e: Event, clock: String) -> String {
        let banner = banner(e, clock: clock)
        return "friday.event.at.\(e.id).\(e.at).\(banner.title).\(banner.body)"
    }

    /// When it alerts.
    static func moment(_ e: Event) -> Date? { ISO8601DateFormatter().date(from: e.at) }

    /// That moment as the system waits for it, in UTC and saying so: parts without a zone ring by the clock on the wall
    /// wherever the phone is then, hours off after a flight (23 Dec, the audit).
    static func parts(_ at: Date) -> DateComponents {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar.dateComponents([.timeZone, .year, .month, .day, .hour, .minute, .second], from: at)
    }

    /// "1pm", "1:30pm", or "13:00" on a 24-hour clock (Friday's Clock setting).
    static func time(_ local: String, clock: String) -> String {
        let parts = local.suffix(5).split(separator: ":").compactMap { Int($0) }
        guard parts.count == 2 else { return "" }
        let (hour, minute) = (parts[0], parts[1])
        if clock == "24h" { return String(format: "%02d:%02d", hour, minute) }
        return "\((hour + 11) % 12 + 1)\(minute == 0 ? "" : String(format: ":%02d", minute))\(hour < 12 ? "am" : "pm")"
    }

    /// "Thu", for a local date or time.
    static func weekday(_ local: String) -> String { said(local, "EEE") }

    /// "Oct 23".
    static func date(_ local: String) -> String { said(local, "MMM d") }

    /// How many days the second's date is after the first's, each a local date or time.
    static func days(from: String, to: String) -> Int {
        guard let from = day(from), let to = day(to) else { return 0 }
        return Int((to.timeIntervalSince(from) / 86400).rounded())
    }

    private static func said(_ local: String, _ how: String) -> String {
        guard let day = day(local) else { return "" }
        let f = formatter
        f.dateFormat = how
        return f.string(from: day)
    }

    private static func day(_ local: String) -> Date? { formatter.date(from: String(local.prefix(10))) }

    private static var formatter: DateFormatter {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }
}
