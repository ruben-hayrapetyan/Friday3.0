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

    /// An event's banner: its title; when it starts and where ("1pm · Baker 200"; an all-day one, "Thu, all day").
    static func banner(_ e: Event, clock: String) -> (title: String, body: String) {
        let when = e.allDay == true ? "\(weekday(e.start)), all day" : time(e.start, clock: clock)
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
    /// Dec, the last audit: its alert still said the old) is a new one and the old is taken away.
    static func id(_ e: Event, clock: String) -> String {
        let banner = banner(e, clock: clock)
        return "friday.event.\(e.id).\(e.at).\(banner.title).\(banner.body)"
    }

    /// When it alerts.
    static func moment(_ e: Event) -> Date? { ISO8601DateFormatter().date(from: e.at) }

    /// "1pm", "1:30pm", or "13:00" on a 24-hour clock (Friday's Clock setting).
    static func time(_ local: String, clock: String) -> String {
        let parts = local.suffix(5).split(separator: ":").compactMap { Int($0) }
        guard parts.count == 2 else { return "" }
        let (hour, minute) = (parts[0], parts[1])
        if clock == "24h" { return String(format: "%02d:%02d", hour, minute) }
        return "\((hour + 11) % 12 + 1)\(minute == 0 ? "" : String(format: ":%02d", minute))\(hour < 12 ? "am" : "pm")"
    }

    /// "Thu", for a local date or time.
    static func weekday(_ local: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd"
        guard let day = f.date(from: String(local.prefix(10))) else { return "" }
        f.dateFormat = "EEE"
        return f.string(from: day)
    }
}
