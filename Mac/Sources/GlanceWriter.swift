import Foundation
import WidgetKit

/// The Mac's widgets kept current (21 Dec, approved: UI/goals-4-2/index.html, "the same widgets on the Mac"): the
/// phone's snapshot, packed as the phone gets it, left in the app group the widgets read (Mac/Glances), and WidgetKit
/// asked to draw them again when it changed. A linked iPhone's link hands over the one it asks for each round;
/// without one, this asks each minute.
@MainActor
final class GlanceWriter {
    static let shared = GlanceWriter()
    private var poll: Timer?
    private var written: Data?  // the last one left, as the widgets draw it (`drawn`)
    private var handed: Date?  // when the phone link last handed one over

    func start() {
        guard GlanceGroup.url() != nil else { return }  // signed without its group: no widgets to keep
        poll = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in
            Task { @MainActor in await self.check() }
        }
        Task { await check() }
    }

    /// One the phone link just asked for.
    func take(_ snapshot: [String: Any]) {
        handed = Date()
        write(snapshot)
    }

    private func check() async {
        guard GlanceWriter.due(handed: handed, now: Date()),
              let snapshot = await Server.get("api/q/phone_snapshot") as? [String: Any] else { return }
        write(snapshot)
    }

    /// Whether to ask for one itself: none handed over in the last minute and a half (the link's rounds are 15 s).
    nonisolated static func due(handed: Date?, now: Date) -> Bool {
        handed.map { now.timeIntervalSince($0) >= 90 } ?? true
    }

    /// What to leave for the widgets: nil when they'd draw the same from it as from the one left last, so they aren't
    /// redrawn.
    nonisolated static func packed(_ snapshot: [String: Any], after written: Data?) -> (steady: Data?, body: String)? {
        let steady = drawn(snapshot)
        guard steady != written || steady == nil,
              let whole = try? JSONSerialization.data(withJSONObject: snapshot, options: [.sortedKeys]),
              let body = LinkZone.packed(whole) else { return nil }
        return (steady, body)
    }

    /// The snapshot without what only ticks: the widgets work out what's on now from the plan and the clock, and a
    /// timer's count from when it started. macOS allows so many redraws a day, and one each minute of a timer, or of
    /// free time before the next thing, could leave none for a real change (23 Dec, the audit).
    nonisolated static func drawn(_ snapshot: [String: Any]) -> Data? {
        func still(_ timer: Any) -> Any {
            guard var timer = timer as? [String: Any], timer["started"] is String else { return timer }
            timer["minutes"] = nil
            timer["elapsed_s"] = nil
            return timer
        }
        var drawn = snapshot
        drawn["now"] = nil
        drawn["timer"] = snapshot["timer"].map(still)
        drawn["alongside"] = (snapshot["alongside"] as? [Any])?.map(still)
        return PhoneLink.steady(drawn)
    }

    private func write(_ snapshot: [String: Any]) {
        guard let url = GlanceGroup.url(), let (steady, body) = GlanceWriter.packed(snapshot, after: written) else { return }
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        guard (try? body.write(to: url, atomically: true, encoding: .utf8)) != nil else { return }
        written = steady
        WidgetCenter.shared.reloadAllTimelines()
    }
}
