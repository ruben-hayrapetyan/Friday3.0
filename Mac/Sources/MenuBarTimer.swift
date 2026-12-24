import AppKit

/// The running timer in the menu bar: what you're timing and for how long, with Pause and Done, so
/// it's in sight with Friday's window away. Hidden while nothing is timed. Its ring (21 Dec, approved:
/// UI/goals-4-2/index.html) is how far along your estimate you are, the extra past it in red, as the phone's.
@MainActor
final class MenuBarTimer: NSObject {
    private var item: NSStatusItem?
    private var poll: Timer?
    private var tick: Timer?
    private var shown: Shown?
    private var since: Date?
    /// Friday's window brought back, by the app's own way in (24 Dec, the audit: Open Friday looked for a window that
    /// could be the main one, which a closed or minimized one can't, so Friday came forward with no window).
    var openFriday: () -> Void = {}

    func start() {
        poll = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { _ in
            Task { @MainActor in await self.refresh() }
        }
        Task { await refresh() }
    }

    private func refresh() async {
        let on = UserDefaults.standard.object(forKey: "menuBarTimer") as? Bool ?? true
        let status = on ? await Server.status() : nil
        let id = (status?["timer"] as? [String: Any])?["item_id"] as? Int
        let found = id == nil ? nil : await Server.get("api/q/item?id=\(id!)") as? [String: Any]
        switch MenuBarTimer.look(on: on, status: status, item: found?["item"] as? [String: Any], was: shown) {
        case .keep: return
        case .hide: hide()
        case .show(let now):
            shown = now
            since = Date().addingTimeInterval(-now.elapsed)
            show()
        }
    }

    private func show() {
        if item == nil {
            item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
            let menu = NSMenu()
            menu.addItem(withTitle: "Pause", action: #selector(pause), keyEquivalent: "").target = self
            menu.addItem(withTitle: "Done", action: #selector(done), keyEquivalent: "").target = self
            menu.addItem(.separator())
            menu.addItem(withTitle: "Open Friday", action: #selector(open), keyEquivalent: "").target = self
            item?.menu = menu
            let timer = Timer(timeInterval: 1, repeats: true) { _ in
                Task { @MainActor in self.draw() }
            }
            RunLoop.main.add(timer, forMode: .common)  // ticking while its menu is open too (audit, 12 Nov: it froze)
            tick = timer
        }
        draw()
    }

    private func draw() {
        guard let shown, let since, let button = item?.button else { return }
        let seconds = Date().timeIntervalSince(since)
        if let fraction = MenuBarTimer.fraction(before: shown.before, seconds: seconds, length: shown.length) {
            button.image = MenuBarTimer.ring(fraction)
            button.imagePosition = .imageLeading
            button.title = " " + MenuBarTimer.words(title: shown.title, seconds: seconds, more: shown.more)
        } else {
            button.image = nil
            button.title = MenuBarTimer.label(title: shown.title, seconds: seconds, more: shown.more)
        }
    }

    /// What it shows: the thing timed last, as the server last said, and how many more are timed beside it.
    struct Shown: Equatable {
        var id: Int?
        var title: String
        var elapsed: Double
        var before = 0  // minutes done before this sitting
        var length: Int?  // its estimate, done and left; none for open-ended work
        var more = 0
    }

    enum Look: Equatable { case keep, hide, show(Shown) }

    /// What to show for the server's answer. None (it's busy) is no news: the timer went, closing its open menu, and
    /// came back seconds later (23 Dec, the audit). Its item not answered: the same ring as before.
    nonisolated static func look(on: Bool, status: [String: Any]?, item: [String: Any]?, was: Shown?) -> Look {
        guard on else { return .hide }
        guard let status else { return .keep }
        guard let timer = status["timer"] as? [String: Any],
              let elapsed = (timer["elapsed_s"] as? NSNumber)?.doubleValue else { return .hide }
        let id = timer["item_id"] as? Int
        var now = Shown(id: id, title: timer["title"] as? String ?? item?["title"] as? String ?? "Timing", elapsed: elapsed)
        if let item {
            now.before = (item["done_min"] as? NSNumber)?.intValue ?? 0
            now.length = estimate(item, running: Int(elapsed / 60))
        } else if let was, was.id == id {
            now.before = was.before
            now.length = was.length
        }
        now.more = (status["alongside"] as? [Any])?.count ?? 0
        return .show(now)
    }

    /// What Pause and Done ask of the server: for the timer the menu names, not whichever was started last (23 Dec, the
    /// audit: one started on your phone moments before was stopped and marked done instead).
    nonisolated static func stopping(_ shown: Shown?, done: Bool) -> [String: Any] {
        var body: [String: Any] = done ? ["done": true] : [:]
        if let id = shown?.id { body["id"] = id }
        return body
    }

    /// Its estimate in minutes, done and left (the item's, as the phone reads it); none for open-ended work. A length of
    /// Friday's is as long as it looks `running` minutes in, as the server said (`left_after`), so past its guess the
    /// ring isn't over beside a plan with more of it ahead (24 Dec, change 7; web/src/lib/whatsLeft.ts).
    nonisolated static func estimate(_ item: [String: Any]?, running: Int = 0) -> Int? {
        guard let item, item["amount"] as? String != "open" else { return nil }
        let done = (item["done_min"] as? NSNumber)?.intValue ?? 0
        if running > 0, item["length_by"] as? String == "friday",
           let after = (item["left_after"] as? [NSNumber])?.map(\.doubleValue), !after.isEmpty {
            let at = min(Double(running) / 15, Double(after.count - 1)), from = Int(at)
            let left = after[from] + (after[min(from + 1, after.count - 1)] - after[from]) * (at - Double(from))
            return done + running + Int((left / 15 + 0.5).rounded(.down)) * 15
        }
        let total = done + ((item["remaining_min"] as? NSNumber)?.intValue ?? 0)
        return total > 0 ? total : nil
    }

    /// How far along: what was done before and this sitting, over the estimate; past 1, over it.
    nonisolated static func fraction(before: Int, seconds: Double, length: Int?) -> Double? {
        guard let length, length > 0 else { return nil }
        return (Double(before) * 60 + max(0, seconds)) / Double(length * 60)
    }

    /// The ring, as the menu bar draws: the way along in its text color, the extra past the estimate in red. Drawn as
    /// it's shown, so a light or dark menu bar has its own; not a template, so the red stays red.
    nonisolated static func ring(_ fraction: Double) -> NSImage {
        NSImage(size: NSSize(width: 14, height: 14), flipped: false) { rect in
            let width: CGFloat = 2
            let center = NSPoint(x: rect.midX, y: rect.midY), radius = (rect.width - width) / 2
            func arc(_ part: Double, _ color: NSColor) {
                guard part > 0 else { return }
                let path = NSBezierPath()
                path.appendArc(withCenter: center, radius: radius, startAngle: 90, endAngle: 90 - 360 * CGFloat(min(part, 1)),
                               clockwise: true)
                path.lineWidth = width
                path.lineCapStyle = .round
                color.setStroke()
                path.stroke()
            }
            let track = NSBezierPath(ovalIn: rect.insetBy(dx: width / 2, dy: width / 2))
            track.lineWidth = width
            NSColor.labelColor.withAlphaComponent(0.25).setStroke()
            track.stroke()
            arc(fraction, .labelColor)
            arc(fraction - 1, .systemRed)
            return true
        }
    }

    /// "Essay 1:02", beside the ring; "Essay 1:02 +1" with another timed beside it, as the page's pill says it.
    nonisolated static func words(title: String, seconds: Double, more: Int = 0) -> String {
        String(label(title: title, seconds: seconds, more: more).dropFirst(2))
    }

    /// "● Essay 1:02:03", the title cut to keep the menu bar tidy.
    nonisolated static func label(title: String, seconds: Double, more: Int = 0) -> String {
        let s = max(0, Int(seconds))
        let clock = s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60)
                              : String(format: "%d:%02d", s / 60, s % 60)
        let short = title.count > 24 ? String(title.prefix(23)) + "…" : title
        return "● \(short) \(clock)" + (more > 0 ? " +\(more)" : "")
    }

    private func hide() {
        tick?.invalidate()
        tick = nil
        if let item { NSStatusBar.system.removeStatusItem(item) }
        item = nil
        shown = nil
    }

    @objc private func pause() { stop(done: false) }
    @objc private func done() { stop(done: true) }
    private func stop(done: Bool) {
        let body = MenuBarTimer.stopping(shown, done: done)
        Task { await Server.post("stop", body); await refresh() }
    }
    @objc private func open() { openFriday() }
}
