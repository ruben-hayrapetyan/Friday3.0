import AppKit
import Foundation
import IOKit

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
    private let rounds = Rounds()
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
    /// Kept with which Mac it's for: Migration Assistant copies Friday's settings to a new Mac, and both answered to one
    /// name (23 Dec, the audit). One kept by an older Friday, which didn't say, is this Mac's.
    nonisolated static func macID(_ defaults: UserDefaults = .standard, hardware: String? = PhoneLinkService.hardware()) -> String {
        let of = defaults.string(forKey: "phoneLinkMacOf")
        if let hardware, hardware != of { defaults.set(hardware, forKey: "phoneLinkMacOf") }
        let kept = defaults.string(forKey: "phoneLinkMac")
        if let kept, of == nil || hardware == nil || of == hardware { return kept }
        if let kept {  // the Mac this one was set up from: what waits for it may be this one's to make (PhoneLink.replaces)
            defaults.set(kept, forKey: "phoneLinkMacWas")
            defaults.set(Date(), forKey: "phoneLinkMacWasUntil")
        }
        let made = "mac-" + UUID().uuidString.prefix(8).lowercased()
        defaults.set(made, forKey: "phoneLinkMac")
        return made
    }

    /// The Mac Friday's settings were copied from to this one, by its name in the zone, and when this one noticed.
    nonisolated static func movedFrom(_ defaults: UserDefaults = .standard) -> (mac: String, at: Date)? {
        guard let mac = defaults.string(forKey: "phoneLinkMacWas"), let at = defaults.object(forKey: "phoneLinkMacWasUntil") as? Date
        else { return nil }
        return (mac, at)
    }

    /// Which Mac this is, as its hardware says: the same through a restart, another on another Mac. Stays on this Mac.
    nonisolated static func hardware() -> String? {
        let mac = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("IOPlatformExpertDevice"))
        guard mac != 0 else { return nil }
        defer { IOObjectRelease(mac) }
        return IORegistryEntryCreateCFProperty(mac, kIOPlatformUUIDKey as CFString, kCFAllocatorDefault, 0)?
            .takeRetainedValue() as? String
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
            Task { @MainActor in
                guard !PhoneLinkService.shared.rounds.going else { return }  // a long round: this tick's is that one
                await PhoneLinkService.shared.round()
            }
        }
        await round()
    }

    /// A round, never two at once (Rounds): asked by iCloud's push while one runs, one more after it (23 Dec, the audit:
    /// a Pause just after a Start waited for the next tick, and the Mac's Now bar timed on).
    func round() async { await rounds.run { await self.go() } }

    /// Linked first if it isn't yet, then the round, then how it went.
    private func go() async {
        guard let reporter else { return }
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
            let mac = PhoneLinkService.macID()
            link = PhoneLink(store: store, api: LocalFriday(base: Server.base), mac: mac, was: PhoneLinkService.movedFrom())
            link?.made = { snapshot in Task { @MainActor in GlanceWriter.shared.take(snapshot) } }  // asked once, both
        }
        guard let link else { return }
        await link.round()
        if !link.phoneHere { subscribed = false }  // the zone gone, its subscription with it
        if link.phoneHere, !subscribed, let cloud {  // a phone's here: iCloud's push when it changes something
            subscribed = (try? await cloud.subscribe()) != nil  // (subscribing makes the zone: only once it's there)
            if subscribed { NSApplication.shared.registerForRemoteNotifications() }
        }
        if let said = link.report { await reporter.say(said) }  // no phone yet: nothing in Settings → Phone
    }
}
