import Foundation

/// What the Mac app asks of the web app: a menu item, a global hotkey. Each is a `friday:host` event
/// the web app listens for (web/src/shell/useHost.ts), so the menus and the page share one implementation.
enum HostAction: Equatable {
    case newEvent
    case newTodo
    case notAdded(String, why: String)  // a link's to-do Friday didn't take: back in the add box, with the reason
    case search
    case askClaude
    case today, previous, next
    case view(String)  // "day" | "week" | "month"
    case drawer  // opens or closes it
    case openDrawer  // the summon hotkey: open, whatever it was
    case go(String)  // a page: "/", "/todo", "/projects", "/inbox", "/insights", "/rules", "/settings"
    case otherWays, shove, pace, brief, triage
    case tour  // the tour of Friday
    case setup  // Setup's questions again
    case join(String)  // an invite opened from its link (H233): the page joins with it, on Settings → Updates

    var name: String {
        switch self {
        case .newEvent: return "newEvent"
        case .newTodo, .notAdded: return "newTodo"
        case .search: return "search"
        case .askClaude: return "ask"
        case .today: return "today"
        case .previous: return "previous"
        case .next: return "next"
        case .view: return "view"
        case .drawer, .openDrawer: return "drawer"
        case .go: return "go"
        case .otherWays: return "ways"
        case .shove: return "shove"
        case .pace: return "pace"
        case .brief: return "brief"
        case .triage: return "triage"
        case .tour: return "tour"
        case .setup: return "setup"
        case .join: return "join"
        }
    }

    var argument: String? {
        switch self {
        case .view(let v): return v
        case .go(let path): return path
        case .join(let invite): return invite
        case .openDrawer: return "open"
        case .notAdded(let text, _): return text
        default: return nil
        }
    }

    private var why: String? {
        if case .notAdded(_, let why) = self { return why }
        return nil
    }

    /// The JavaScript that sends this action to the page.
    var script: String {
        let detail = ["action": name, "argument": argument, "why": why].compactMapValues { $0 }
        let json = (try? JSONSerialization.data(withJSONObject: detail, options: [.sortedKeys]))
            .flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        return "window.dispatchEvent(new CustomEvent('friday:host', { detail: \(json) }))"
    }
}

/// What's asked before the page has loaded waits for it: a friday:// link that started Friday was asked of a page still
/// empty, and lost (23 Dec). From then on the page keeps what comes before it can do it (web/src/shell/host.ts).
struct EarlyActions {
    private var waiting: [HostAction]? = []

    /// What to ask of the page now: this, or nothing yet.
    mutating func now(_ action: HostAction) -> [HostAction] {
        guard waiting != nil else { return [action] }
        waiting?.append(action)
        return []
    }

    /// The page has loaded: what waited for it.
    mutating func loaded() -> [HostAction] {
        defer { waiting = nil }
        return waiting ?? []
    }
}
