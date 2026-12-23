import Foundation

/// What the Mac's widgets show (21 Dec, approved: UI/goals-4-2/index.html, "the same widgets on the Mac"): the
/// iPhone's own timeline (GlanceFeed), made from the snapshot Friday on this Mac leaves in their app group
/// (Mac/Sources/GlanceWriter.swift), as the phone's app makes it from the snapshot iCloud brings.
enum MacGlanceFeed {
    /// The timeline from `now`, and when to ask again (GlanceFeed.timeline).
    static func timeline(_ s: Snapshot, from now: Date) -> (entries: [GlanceFeed.Entry], again: Date) {
        GlanceFeed.make(s, from: now).timeline(from: now)
    }

    /// The snapshot left there; nil before Friday has left one.
    static func snapshot(at url: URL?) -> Snapshot? {
        guard let url, let packed = try? String(contentsOf: url, encoding: .utf8) else { return nil }
        return Snapshot.read(packed)
    }
}
