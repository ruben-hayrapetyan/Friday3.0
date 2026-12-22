import Foundation

/// Where Friday on this Mac leaves the phone's snapshot for its widgets (21 Dec): Friday's own app group,
/// "<team>.<Friday's bundle id>" (Friday and Friday Test each their own), said in its Info.plist and the widgets' when
/// they're signed (Mac/sign.sh). None in a build signed without it: then there are no widgets to keep.
enum GlanceGroup {
    static let file = "snapshot"  // packed as the phone gets it (LinkZone)

    static func name(_ bundle: Bundle = .main) -> String? {
        bundle.object(forInfoDictionaryKey: "FridayGlanceGroup") as? String
    }

    static func url(_ group: String? = name()) -> URL? {
        group.flatMap { FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: $0) }?
            .appendingPathComponent(file)
    }
}
