import AppKit
import Foundation

/// Friday on your iPhone, the Mac's side running in the app (C145, step 3): once Friday's server is up, the link
/// (PhoneLink.swift) makes a round through your iCloud (CloudZone.swift) every 15 seconds and whenever iCloud's
/// silent push says the phone changed something, and says how it's going for Settings → Phone (LinkReporter): linked,
/// or why not. Until it can link (no iCloud profile in this build, or iCloud not ready on this Mac) it asks again each
/// round, so signing in to iCloud links it without starting Friday again. Friday Test links until the release; your
/// own Friday then, and until then it says nothing (no iPhone line on its Settings).
@MainActor
final class PhoneLinkService {
    static let shared = PhoneLinkService()
    static let every: TimeInterval = 15
    static let noProfile = "This build of Friday Test has no iCloud profile. Run Mac/provision.sh, then build it again."
    private var link: PhoneLink?
    private var reporter: LinkReporter?
    private var timer: Timer?
    private var going = false

    /// What this build does about your iPhone: yours says nothing until the release; Friday Test without its iCloud
    /// profile says why it can't link; with it, it may.
    enum Build: Equatable {
        case silent
        case unlinked(String)
        case may
    }

    nonisolated static func build(isTest: Bool, hasProfile: Bool) -> Build {
        guard isTest else { return .silent }
        return hasProfile ? .may : .unlinked(noProfile)
    }

    /// This Mac in the zone ("snapshot/<mac>"): an id of its own, kept, since names can be anything ("Ruben's MacBook").
    nonisolated static func macID(_ defaults: UserDefaults = .standard) -> String {
        if let kept = defaults.string(forKey: "phoneLinkMac") { return kept }
        let made = "mac-" + UUID().uuidString.prefix(8).lowercased()
        defaults.set(made, forKey: "phoneLinkMac")
        return made
    }

    private var thisBuild: Build {
        PhoneLinkService.build(isTest: TestUser.isTest,
                               hasProfile: Bundle.main.url(forResource: "embedded", withExtension: "provisionprofile") != nil)
    }

    func start() async {
        guard timer == nil, thisBuild != .silent else { return }
        reporter = LinkReporter(api: LocalFriday(base: Server.base))
        timer = Timer.scheduledTimer(withTimeInterval: PhoneLinkService.every, repeats: true) { _ in
            Task { @MainActor in await PhoneLinkService.shared.round() }
        }
        await round()
    }

    /// One round, never two at once: linked first if it isn't yet, then the round, then how it went.
    func round() async {
        guard let reporter, !going else { return }
        going = true
        defer { going = false }
        if link == nil {
            if case .unlinked(let why) = thisBuild {
                await reporter.say(.unlinked(why))
                return
            }
            if let why = await CloudStore.unavailable() {
                await reporter.say(.unlinked(why))
                return
            }
            let store = CloudStore()
            try? await store.subscribe()  // iCloud's push when the phone changes something
            NSApplication.shared.registerForRemoteNotifications()
            link = PhoneLink(store: store, api: LocalFriday(base: Server.base), mac: PhoneLinkService.macID())
        }
        guard let link else { return }
        await link.round()
        await reporter.say(link.report)
    }
}
