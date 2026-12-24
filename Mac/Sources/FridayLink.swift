import Foundation

/// Friday's own links (C114), opened by a link anywhere, the join page's Accept invite, or `open friday://…` in a
/// terminal (Siri and Shortcuts were taken out on 2 Dec, your choice). Friday Test answers to fridaytest:// instead,
/// so the two never take each other's.
///
///     friday://add?text=essay 3h due fri     a to-do, read the way the add box reads it, without opening Friday;
///                                            everything after text= is the to-do, & and # included (13 Nov)
///     friday://open?page=inbox               a page: plan, todo, projects, inbox, insights, rules, settings
///     friday://new?what=event                the new-event (or to-do) box, Friday in front
///     friday://join?invite=…                 a test user's invite (H233), from the join page's Accept invite:
///                                            Friday in front on Settings → Updates, joining with it
enum FridayLink: Equatable {
    case add(String)
    case open(HostAction)

    static let pages = ["plan": "/", "todo": "/todo", "projects": "/projects", "inbox": "/inbox",
                        "insights": "/insights", "rules": "/rules", "settings": "/settings"]

    /// What a link asks; nil for one Friday doesn't know (it's ignored, nothing happens). Its query is read as a URL's,
    /// not a form's: a + stays a + ("C++", "+1"), %2B is one too, and only %20 (or a space) is a space.
    static func of(_ url: URL, scheme: String) -> FridayLink? {
        guard url.scheme?.lowercased() == scheme, let parts = URLComponents(url: url, resolvingAgainstBaseURL: false)
        else { return nil }
        let asked = Dictionary((parts.queryItems ?? []).map { ($0.name, $0.value ?? "") }, uniquingKeysWith: { a, _ in a })
        switch (url.host ?? "").lowercased() {
        case "add":
            let text = (everythingAfterText(url) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return text.isEmpty ? nil : .add(text)
        case "open":
            return pages[(asked["page"] ?? "plan").lowercased()].map { .open(.go($0)) }
        case "new":
            return (asked["what"] ?? "todo").lowercased() == "event" ? .open(.newEvent) : .open(.newTodo)
        case "join":
            let invite = asked["invite"] ?? ""
            return invite.range(of: "^[A-Za-z0-9_-]{16,}$", options: .regularExpression) != nil ? .open(.join(invite)) : nil
        default:
            return nil
        }
    }

    /// An add link's text: all of the link after its text=, decoded, with any & or # in it. Shortcuts' Open URLs puts
    /// the Provided Input there as it is, so "Tom & Jerry" or "ch. 4 #2" would otherwise end at the & or #. nil when the
    /// link has no text=.
    static func everythingAfterText(_ url: URL) -> String? {
        let whole = url.absoluteString
        guard let mark = whole.firstIndex(of: "?") else { return nil }
        let rest = whole[whole.index(after: mark)...]
        let start: Substring.Index
        if rest.hasPrefix("text=") {
            start = rest.index(rest.startIndex, offsetBy: 5)
        } else if let found = rest.range(of: "&text=") {
            start = found.upperBound
        } else {
            return nil
        }
        let raw = String(rest[start...])
        return raw.removingPercentEncoding ?? raw  // a stray % ("100% done") is read as it is
    }
}

/// A to-do from a link, sent to Friday's server (23 Dec, the audit: one it refused, or that came while Friday took over
/// twenty seconds to start, was lost without a word, and a slow answer added it up to twenty times).
enum AddLink {
    private static let tries = 5

    /// nil once it's added; else why it wasn't, in words. It waits for Friday to start however long that takes, a
    /// failure is tried again, and `post` is told the key all its tries share, so the server adds it once.
    static func send(_ text: String, state: () async -> Server.State, pause: () async -> Void,
                     post: (_ key: String) async -> (status: Int, said: Any?)?) async -> String? {
        let key = UUID().uuidString, notAdded = "\(named(text)) wasn't added."
        var why = "Friday didn't answer"
        var tried = 0
        while tried < tries {
            switch await state() {
            case .failed: return "\(notAdded) Friday's server isn't running"
            case .looking, .starting, .goingBack: break
            case .ready:
                let answer = await post(key), said = answer?.said as? [String: Any]
                if answer?.status == 200, said?["result"] != nil { return nil }
                if let message = said?["message"] as? String { why = PhoneLink.withoutKeys(message, field: said?["field"] as? String) }
                if let answer, (400 ..< 500).contains(answer.status) { return "\(notAdded) \(why)" }
                tried += 1
            }
            await pause()
        }
        return "\(notAdded) \(why)"
    }

    /// A to-do in a sentence: a long one by how it begins, as all of it is back in the add box (24 Dec, the audit: a link
    /// with over 500 letters was left without a word; now it's added like any other).
    private static func named(_ text: String) -> String { "“\(text.count > 60 ? text.prefix(59) + "…" : text[...])”" }
}
