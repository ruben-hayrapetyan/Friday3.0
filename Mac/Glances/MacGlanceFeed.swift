import Foundation

/// What the Mac's widgets show (21 Dec, approved: UI/goals-4-2/index.html, "the same widgets on the Mac"): the
/// iPhone's own timeline (GlanceFeed), made from the snapshot Friday on this Mac leaves in their app group
/// (Mac/Sources/GlanceWriter.swift), as the phone's app makes it from the snapshot iCloud brings.
enum MacGlanceFeed {
    /// The timeline from `now`: what's showing now (the last moment before it, from now), then each moment after.
    static func entries(_ s: Snapshot, from now: Date) -> [(date: Date, glance: Glance)] {
        let feed = GlanceFeed.make(s, from: now)
        let before = feed.entries.last { $0.date <= now }
        let after = feed.entries.filter { $0.date > now }
        return (before.map { [(date: now, glance: $0.glance)] } ?? []) + after.map { (date: $0.date, glance: $0.glance) }
    }

    /// The snapshot left there; nil before Friday has left one.
    static func snapshot(at url: URL?) -> Snapshot? {
        guard let url, let packed = try? String(contentsOf: url, encoding: .utf8) else { return nil }
        return Snapshot.read(packed)
    }
}
