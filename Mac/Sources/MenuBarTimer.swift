import AppKit

/// The running timer in the menu bar: what you're timing and for how long, with Pause and Done, so
/// it's in sight with Friday's window away. Hidden while nothing is timed. Its ring (21 Dec, approved:
/// UI/goals-4-2/index.html) is how far along your estimate you are, the extra past it in red, as the phone's.
@MainActor
final class MenuBarTimer: NSObject {
    private var item: NSStatusItem?
    private var poll: Timer?
    private var tick: Timer?
    private var title = ""
    private var since: Date?
    private var before = 0  // minutes done before this sitting
    private var length: Int?  // its estimate, done and left; none for open-ended work

    func start() {
        poll = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { _ in
            Task { @MainActor in await self.refresh() }
        }
        Task { await refresh() }
    }

    private func refresh() async {
        guard UserDefaults.standard.object(forKey: "menuBarTimer") as? Bool ?? true,
              let status = await Server.status(),
              let timer = status["timer"] as? [String: Any],
              let elapsed = (timer["elapsed_s"] as? NSNumber)?.doubleValue else {
            hide()
            return
        }
        let item = (timer["item_id"] as? Int).map { "api/q/item?id=\($0)" }
        let found = item == nil ? nil : await Server.get(item!) as? [String: Any]
        let it = found?["item"] as? [String: Any]
        title = (it?["title"] as? String) ?? "Timing"
        before = (it?["done_min"] as? NSNumber)?.intValue ?? 0
        length = MenuBarTimer.estimate(it)
        since = Date().addingTimeInterval(-elapsed)
        show()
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
        guard let since, let button = item?.button else { return }
        let seconds = Date().timeIntervalSince(since)
        if let fraction = MenuBarTimer.fraction(before: before, seconds: seconds, length: length) {
            button.image = MenuBarTimer.ring(fraction)
            button.imagePosition = .imageLeading
            button.title = " " + MenuBarTimer.words(title: title, seconds: seconds)
        } else {
            button.image = nil
            button.title = MenuBarTimer.label(title: title, seconds: seconds)
        }
    }

    /// Its estimate in minutes, done and left (the item's, as the phone reads it); none for open-ended work.
    nonisolated static func estimate(_ item: [String: Any]?) -> Int? {
        guard let item, item["amount"] as? String != "open" else { return nil }
        let total = ((item["done_min"] as? NSNumber)?.intValue ?? 0) + ((item["remaining_min"] as? NSNumber)?.intValue ?? 0)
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

    /// "Essay 1:02", beside the ring.
    nonisolated static func words(title: String, seconds: Double) -> String {
        String(label(title: title, seconds: seconds).dropFirst(2))
    }

    /// "● Essay 1:02:03", the title cut to keep the menu bar tidy.
    nonisolated static func label(title: String, seconds: Double) -> String {
        let s = max(0, Int(seconds))
        let clock = s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60)
                              : String(format: "%d:%02d", s / 60, s % 60)
        let short = title.count > 24 ? String(title.prefix(23)) + "…" : title
        return "● \(short) \(clock)"
    }

    private func hide() {
        tick?.invalidate()
        tick = nil
        if let item { NSStatusBar.system.removeStatusItem(item) }
        item = nil
    }

    @objc private func pause() { Task { await Server.post("stop"); await refresh() } }
    @objc private func done() { Task { await Server.post("stop", ["done": true]); await refresh() } }
    @objc private func open() { NSApp.activate(); NSApp.windows.first { $0.canBecomeMain }?.makeKeyAndOrderFront(nil) }
}
