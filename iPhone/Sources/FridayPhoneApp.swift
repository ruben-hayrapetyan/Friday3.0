import CloudKit
import Combine
import SwiftUI
import UserNotifications

/// Friday on your iPhone (C94, C142–C145): what Friday on your Mac plans, and the few changes made on the go: add a
/// to-do or an event, the timer, done, skip, the Inbox's answers; and, behind the eye, its projects, rules, insights and
/// settings (Pages.swift). Planning stays on the Mac.
///
/// It reads the zone your Mac shares through your iCloud (CloudZone.swift), woken by iCloud's silent push when the Mac
/// saves something, and every 20 seconds while open in case a push is late. Tests name the stand-in for iCloud
/// instead (FRIDAY_STANDIN=http://127.0.0.1:8790/; empty: no zone at all, as before any Mac), or a zone of their own in
/// your iCloud (FRIDAY_ZONE).
@main
struct FridayPhoneApp: App {
    @UIApplicationDelegateAdaptor(Pushes.self) private var pushes
    @StateObject private var phone: Phone
    @StateObject private var place = Place()
    @StateObject private var showing = ShowStore()
    @StateObject private var lists = ListStore()
    @StateObject private var ways = WaysFinder()  // other ways being found, on with their sheet closed
    @StateObject private var samples = SampleSwitch()  // the sample week, when it's open
    private let linked: Bool
    private let every: Double
    @Environment(\.scenePhase) private var scenePhase

    /// The views you last chose: the calendar's (Day, 2 days, Month, List), its Show, To-do's.
    static let keptViews = ["friday.calendarView", ShowStore.key, ListStore.key]

    init() {
        let given = ProcessInfo.processInfo.environment
        if given["FRIDAY_FRESH_VIEWS"] != nil {  // the screen tests: each from the views a new phone has, whatever the
            // test before left (12 Dec: one left Month when its tap back to Day was lost, and every test after failed)
            for key in Self.keptViews { UserDefaults.standard.removeObject(forKey: key) }
        }
        let store: RecordStore
        let cloud: CloudStore?
        let keep: FileKeep?  // what's kept between launches, for this zone alone
        let pages: PagesFile?  // and what its pages were last told
        if let standIn = given["FRIDAY_STANDIN"] {
            store = URL(string: standIn).map(StandInStore.init(base:)) ?? NoZone()
            cloud = nil
            every = 2
            keep = standIn.isEmpty ? nil : FileKeep.named("standin-\(standIn)")
            pages = standIn.isEmpty ? nil : PagesFile.named("standin-\(standIn)")
        } else {
            let name = given["FRIDAY_ZONE"] ?? CloudStore.zoneName
            store = CloudStore(zoneName: name)
            cloud = store as? CloudStore
            every = Double(given["FRIDAY_POLL_SECONDS"] ?? "") ?? 20
            keep = FileKeep.named("icloud-\(name)")
            pages = PagesFile.named("icloud-\(name)")
        }
        if given["FRIDAY_FRESH_VIEWS"] != nil {  // the screen tests: nothing kept from a run before
            for url in [keep?.url, pages?.url].compactMap({ $0 }) { try? FileManager.default.removeItem(at: url) }
        }
        linked = !(store is NoZone)
        let phone = Phone(store: store, keep: keep, pages: pages)
        _phone = StateObject(wrappedValue: phone)
        if let cloud { phone.linkUp = { [weak phone] in await Self.linkUp(cloud, phone) } }
        Self.outside(phone)
        Look.registerFaces()  // the Mac's heading faces, before any heading draws
        Look.titles()
    }

    private static var hearing: [AnyCancellable] = []

    /// What Friday does outside its window (20 Dec): Pause and Done on the live timer are the Now bar's; iCloud's push
    /// reads the zone, waited for before iOS is told it's done; and the glances and notifications follow what's shown.
    /// Set as the app starts, not as a window opens: iOS starts it with none for a push or for Pause (23 Dec, the last
    /// audit: they did nothing until Friday was next opened).
    private static func outside(_ phone: Phone) {
        GlanceActions.stop = { itemId, done in
            await phone.stop(itemId, done: done)
            await GlanceSync.update(phone.shown)?.value  // the widgets too, before iOS puts Friday back to sleep
        }
        Pushes.whenPushed = {
            await phone.refresh()
            await GlanceSync.update(phone.shown)?.value
            if let said = phone.telling { await TellingCenter.tell(said) }  // as the Mac's
        }
        hearing = [NotificationCenter.default.publisher(for: .CKAccountChanged).sink { [weak phone] _ in
            Task { await phone?.link() }  // signed out, or in as someone else (24 Dec, the audit)
        }, phone.onShown { [weak phone] shown in
            GlanceSync.update(shown)
            // Friday's own events at their alerts, the Inbox's new things once (21 Dec): the linked Mac's, never the
            // sample week's
            if let said = phone?.telling { Task { await TellingCenter.tell(said) } }
        }]
        UNUserNotificationCenter.current().delegate = TellingInFront.shared
    }

    /// iCloud asked whether it's there (signed in, not restricted); there, the phone asks to be woken when the Mac
    /// saves something. Asked again each time the app comes to the front (13 Dec, the review: signed in later, the
    /// phone said "Sign in to iCloud" until it was started again, and was never woken), and until it agrees (Phone.link).
    /// Signed in as someone else, nothing of the last account's stays.
    private static func linkUp(_ cloud: CloudStore, _ phone: Phone?) async -> Bool {
        let words = await CloudStore.unavailable()
        guard let phone else { return false }
        if phone.iCloud != words { phone.iCloud = words }
        guard words == nil else { return false }
        if phone.signedIn(as: await cloud.account()) {
            await GlanceSync.clear()
            Task { await phone.refresh() }
        }
        UIApplication.shared.registerForRemoteNotifications()
        do { try await cloud.subscribe() } catch { return false }  // iCloud wakes the phone when the Mac saves something
        return true
    }

    /// The screen tests' (FRIDAY_SAMPLE_WHILE_HELD): what happens under a finger that holds a block or its edge, as that
    /// hold begins: "plan 1", a new plan from the Mac at the first; "day 2", another day shown at the second.
    private func whileHeld() {
        let asked = (ProcessInfo.processInfo.environment["FRIDAY_SAMPLE_WHILE_HELD"] ?? "").split(separator: " ")
        guard asked.count == 2, let nth = Int(asked[1]) else { return }
        place.whenHeld = { n in
            guard n == nth else { return }
            Task {
                if asked[0] == "day" {
                    place.day = Words.adding(1, to: String(samples.store?.made.prefix(10) ?? ""))
                } else {
                    samples.store?.replan()
                    await samples.phone?.refresh()
                }
            }
        }
    }

    var body: some Scene {
        WindowGroup {
            RootView(linked: linked || samples.phone != nil)
                .environmentObject(samples.phone ?? phone)
                .environmentObject(samples)
                .environmentObject(place)
                .environmentObject(showing)
                .environmentObject(lists)
                .environmentObject(ways)
                .task { await phone.follow(every: every) }
                .onChange(of: samples.phone.map(ObjectIdentifier.init)) {  // into or out of the sample: today, nothing open
                    // (13 Dec, the review: left, the calendar stayed on the sample's Thursday in November)
                    place.day = nil
                    place.adding = nil
                    place.uncover()
                    GlanceSync.update(phone.shown)  // left: the widgets hear what came meanwhile
                }
                .task(id: samples.phone.map(ObjectIdentifier.init)) {  // the sample answers at once
                    if let sample = samples.phone { await sample.follow(every: 0.3) }
                }
                .task {  // FRIDAY_SAMPLE: opened at once (its screen tests; "quiet": the App Store's screenshots)
                    guard let asked = ProcessInfo.processInfo.environment["FRIDAY_SAMPLE"] else { return }
                    samples.quiet = asked == "quiet"
                    samples.open()
                    whileHeld()
                }
                .task { await phone.link() }
                .task {  // what was kept from the last launch, before anything changes (`outside` hears the rest)
                    GlanceSync.update(phone.shown)
                    if let said = phone.telling { await TellingCenter.tell(said) }
                }
                .onReceive(NotificationCenter.default.publisher(for: Pushes.changed)) { _ in
                    Task { await phone.refresh() }
                }
                .onChange(of: scenePhase) { _, phase in  // back in front: read at once, and iCloud asked again
                    guard phase == .active else { return }
                    let shown = (samples.phone ?? phone).shown  // a day chosen before, gone by since: today (Day.still)
                    place.turned(to: Words.calendarDay(Words.localNow(shown?.timezone ?? TimeZone.current.identifier, at: Clock.now())))
                    Task {
                        await phone.refresh()
                        // the live timer of what the Mac began while Friday was away: iOS lets it start only in front, and
                        // a push may have read it already
                        GlanceSync.update(phone.shown)
                        await phone.link()
                    }
                }
        }
    }
}

/// iCloud's silent push: something changed in the zone; the phone reads it at once.
final class Pushes: NSObject, UIApplicationDelegate {
    static let changed = Notification.Name("FridayZoneChanged")

    /// What a push does once the app is up: read the zone and keep the glances (20 Dec), waited for before iOS is told
    /// it's done, so the live timer changes with the Mac while the phone is locked.
    @MainActor static var whenPushed: (() async -> Void)?

    func application(_ application: UIApplication, didReceiveRemoteNotification userInfo: [AnyHashable: Any],
                     fetchCompletionHandler done: @escaping (UIBackgroundFetchResult) -> Void) {
        Task { @MainActor in
            if let read = Pushes.whenPushed {
                await read()
            } else {
                NotificationCenter.default.post(name: Pushes.changed, object: nil)
            }
            done(.newData)
        }
    }
}

/// No zone at all (a screen test of a phone with no Mac): the phone says how to get Friday on a Mac.
final class NoZone: RecordStore {
    func save(_ record: LinkRecord) async throws {}
    func delete(_ name: String) async throws {}
    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        ([], [], token)
    }
}
