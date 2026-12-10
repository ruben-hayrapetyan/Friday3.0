import AppKit
import Foundation

/// Friday on your iPhone, the Mac's side running in the app (C145, step 3): once Friday's server is up, the link
/// (PhoneLink.swift) makes a round through your iCloud (CloudZone.swift) every 15 seconds and whenever iCloud's
/// silent push says the phone changed something. Friday Test links until the release; your own Friday then.
/// Without iCloud's entitlements in this build (no profile from Mac/provision.sh) or iCloud on this Mac, it stays
/// unlinked.
@MainActor
final class PhoneLinkService {
    static let shared = PhoneLinkService()
    static let every: TimeInterval = 15
    private var link: PhoneLink?
    private var timer: Timer?
    private var going = false

    /// Whether this Friday links to a phone: Friday Test while it's tested, your own at the release.
    nonisolated static func links(isTest: Bool, hasProfile: Bool) -> Bool { isTest && hasProfile }

    /// This Mac in the zone ("snapshot/<mac>"): an id of its own, kept, since names can be anything ("Ruben's MacBook").
    nonisolated static func macID(_ defaults: UserDefaults = .standard) -> String {
        if let kept = defaults.string(forKey: "phoneLinkMac") { return kept }
        let made = "mac-" + UUID().uuidString.prefix(8).lowercased()
        defaults.set(made, forKey: "phoneLinkMac")
        return made
    }

    func start() async {
        let profile = Bundle.main.url(forResource: "embedded", withExtension: "provisionprofile") != nil
        guard link == nil, PhoneLinkService.links(isTest: TestUser.isTest, hasProfile: profile),
              await CloudStore.unavailable() == nil else { return }
        let store = CloudStore()
        try? await store.subscribe()  // iCloud's push when the phone changes something
        NSApplication.shared.registerForRemoteNotifications()
        link = PhoneLink(store: store, api: LocalFriday(base: Server.base), mac: PhoneLinkService.macID())
        timer = Timer.scheduledTimer(withTimeInterval: PhoneLinkService.every, repeats: true) { _ in
            Task { @MainActor in await PhoneLinkService.shared.round() }
        }
        await round()
    }

    /// One round, never two at once.
    func round() async {
        guard let link, !going else { return }
        going = true
        defer { going = false }
        await link.round()
    }
}
