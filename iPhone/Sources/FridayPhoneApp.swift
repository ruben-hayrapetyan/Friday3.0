import SwiftUI

/// Friday on your iPhone (C94, C142–C145): what Friday on your Mac plans, and the few changes made on the go: add a
/// to-do or an event, the timer, done, skip, the Inbox's answers. Planning, rules and settings stay on the Mac.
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
    @StateObject private var samples = SampleSwitch()  // the sample week, when it's open
    private let linked: Bool
    private let cloud: CloudStore?
    private let every: Double

    /// The views you last chose: the calendar's (Day, 2 days, Month, List), its Show, To-do's.
    static let keptViews = ["friday.calendarView", ShowStore.key, ListStore.key]

    init() {
        let given = ProcessInfo.processInfo.environment
        if given["FRIDAY_FRESH_VIEWS"] != nil {  // the screen tests: each from the views a new phone has, whatever the
            // test before left (12 Dec: one left Month when its tap back to Day was lost, and every test after failed)
            for key in Self.keptViews { UserDefaults.standard.removeObject(forKey: key) }
        }
        let store: RecordStore
        if let standIn = given["FRIDAY_STANDIN"] {
            store = URL(string: standIn).map(StandInStore.init(base:)) ?? NoZone()
            cloud = nil
            every = 2
        } else {
            let zone = CloudStore(zoneName: given["FRIDAY_ZONE"] ?? CloudStore.zoneName)
            store = zone
            cloud = zone
            every = Double(given["FRIDAY_POLL_SECONDS"] ?? "") ?? 20
        }
        linked = !(store is NoZone)
        _phone = StateObject(wrappedValue: Phone(store: store))
        Look.titles()
    }

    var body: some Scene {
        WindowGroup {
            RootView(linked: linked || samples.phone != nil)
                .environmentObject(samples.phone ?? phone)
                .environmentObject(samples)
                .environmentObject(place)
                .environmentObject(showing)
                .environmentObject(lists)
                .tint(Look.accent)  // Friday's navy ink for what you tap: red is kept for now and overdue
                .task { await phone.follow(every: every) }
                .task(id: samples.phone.map(ObjectIdentifier.init)) {  // the sample answers at once
                    if let sample = samples.phone { await sample.follow(every: 0.3) }
                }
                .task {  // FRIDAY_SAMPLE: opened at once (its screen tests; "quiet": the App Store's screenshots)
                    guard let asked = ProcessInfo.processInfo.environment["FRIDAY_SAMPLE"] else { return }
                    samples.quiet = asked == "quiet"
                    samples.open()
                }
                .task {
                    guard let cloud else { return }
                    phone.iCloud = await CloudStore.unavailable()
                    guard phone.iCloud == nil else { return }
                    try? await cloud.subscribe()  // iCloud wakes the phone when the Mac saves something
                    UIApplication.shared.registerForRemoteNotifications()
                }
                .onReceive(NotificationCenter.default.publisher(for: Pushes.changed)) { _ in
                    Task { await phone.refresh() }
                }
        }
    }
}

/// iCloud's silent push: something changed in the zone; the phone reads it at once.
final class Pushes: NSObject, UIApplicationDelegate {
    static let changed = Notification.Name("FridayZoneChanged")

    func application(_ application: UIApplication, didReceiveRemoteNotification userInfo: [AnyHashable: Any],
                     fetchCompletionHandler done: @escaping (UIBackgroundFetchResult) -> Void) {
        NotificationCenter.default.post(name: Pushes.changed, object: nil)
        done(.newData)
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
