import Foundation

/// Where the app leaves the widgets' timeline (GlanceFeed), in the app group the app and its widgets share (20 Dec).
enum GlanceStore {
    static let group = "group.com.rubenhayrapetyan.friday"
    static var url: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)?.appendingPathComponent("glances.json")
    }

    static func save(_ feed: GlanceFeed) {
        guard let url, let data = try? JSONEncoder().encode(feed) else { return }
        try? data.write(to: url, options: .atomic)
    }

    static func load() -> GlanceFeed? {
        guard let url, let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(GlanceFeed.self, from: data)
    }
}
