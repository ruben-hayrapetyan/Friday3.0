import AppKit
import Foundation

/// Friday on your iPhone, the Mac's side running in the app (C145, step 3): once Friday's server is up, the link
/// (PhoneLink.swift) makes a round through your iCloud (CloudZone.swift) every 15 seconds and whenever iCloud's
/// silent push says the phone changed something, and says how it's going for Settings → Phone (LinkReporter): linked,
/// or why not. Until it can link (no iCloud profile in this build, or iCloud not ready on this Mac) it asks again each
/// round, so signing in to iCloud links it without starting Friday again. A build with its iCloud profile links: your
/// Friday as deploy.sh installs it on this Mac (11 Dec, the user: "i want to try with my phone on my fridya"), Friday
/// Test always, in a zone of its own so the two never both answer your phone. A download has no profile until the
/// release, and says nothing (no iPhone line on its Settings).
@MainActor
final class PhoneLinkService {
    static let shared = PhoneLinkService()
    static let every: TimeInterval = 15
    static let noProfile = "This build of Friday Test has no iCloud profile. Run Mac/provision.sh, then build it again."
    static let testZone = "FridayTestLink"  // Friday Test's own: your iPhone reads your Friday's (CloudStore.zoneName)
    private var link: PhoneLink?
    private var reporter: LinkReporter?
    private var timer: Timer?
    private var going = false
    private var cloud: CloudStore?
    private var subscribed = false

    /// What this build does about your iPhone: with its iCloud profile it may link; without, Friday Test says why it
    /// can't and your Friday says nothing (a download, until the release).
    enum Build: Equatable {
        case silent
        case unlinked(String)
        case may
    }

    nonisolated static func build(isTest: Bool, hasProfile: Bool) -> Build {
        if hasProfile { return .may }
        return isTest ? .unlinked(noProfile) : .silent
    }

    /// The zone this Friday shares with your iPhone: Friday Test's own, so a change made on the phone is made once.
    nonisolated static func zone(isTest: Bool) -> String { isTest ? testZone : CloudStore.zoneName }

    /// This Mac in the zone ("snapshot/<mac>"): an id of its own, kept, since names can be anything ("Ruben's MacBook").
    nonisolated static func macID(_ defaults: UserDefaults = .standard) -> String {
        if let kept = defaults.string(forKey: "phoneLinkMac") { return kept }
        let made = "mac-" + UUID().uuidString.prefix(8).lowercased()
        defaults.set(made, forKey: "phoneLinkMac")
        return made
    }

    /// Whether the app carries its profile: Contents/embedded.provisionprofile, beside Info.plist (not a resource:
    /// Bundle.url(forResource:) looks only in Contents/Resources, and missed it, 11 Dec).
    nonisolated static func hasProfile(_ bundle: Bundle = .main) -> Bool {
        FileManager.default.fileExists(atPath: bundle.bundleURL.appendingPathComponent("Contents/embedded.provisionprofile").path)
    }

    private var thisBuild: Build {
        PhoneLinkService.build(isTest: TestUser.isTest, hasProfile: PhoneLinkService.hasProfile())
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
            let store = CloudStore(zoneName: PhoneLinkService.zone(isTest: TestUser.isTest))
            cloud = store
            link = PhoneLink(store: store, api: LocalFriday(base: Server.base), mac: PhoneLinkService.macID())
            link?.made = { snapshot in Task { @MainActor in GlanceWriter.shared.take(snapshot) } }  // asked once, both
        }
        guard let link else { return }
        await link.round()
        if link.phoneHere, !subscribed, let cloud {  // a phone's here: iCloud's push when it changes something
            subscribed = (try? await cloud.subscribe()) != nil  // (subscribing makes the zone: only once it's there)
            if subscribed { NSApplication.shared.registerForRemoteNotifications() }
        }
        if let said = link.report { await reporter.say(said) }  // no phone yet: nothing in Settings → Phone
    }
}
