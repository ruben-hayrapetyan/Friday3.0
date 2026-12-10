import SwiftUI

/// Friday on your iPhone (C94, C142–C145): what Friday on your Mac plans, and the few changes made on the go: add a
/// to-do, the timer, done, skip, the Inbox's answers. Planning, rules and settings stay on the Mac.
///
/// It reads the zone your Mac shares through iCloud (LinkZone.swift). Until iCloud is set up (step 3), the stand-in
/// for it (tests/phone/standin.py) is named at launch: FRIDAY_STANDIN=http://127.0.0.1:8790/.
@main
struct FridayPhoneApp: App {
    @StateObject private var phone: Phone
    @StateObject private var place = Place()
    @StateObject private var showing = ShowStore()
    private let linked: Bool

    init() {
        let standIn = ProcessInfo.processInfo.environment["FRIDAY_STANDIN"].flatMap(URL.init(string:))
        _phone = StateObject(wrappedValue: Phone(store: standIn.map(StandInStore.init(base:)) ?? NoZone()))
        linked = standIn != nil
        Look.titles()
    }

    var body: some Scene {
        WindowGroup {
            RootView(linked: linked)
                .environmentObject(phone)
                .environmentObject(place)
                .environmentObject(showing)
                .tint(Look.accent)  // Friday's navy ink for what you tap: red is kept for now and overdue
                .task { await phone.follow() }
        }
    }
}

/// No zone to read yet (no iCloud until step 3): the phone says how to get Friday on a Mac.
final class NoZone: RecordStore {
    func save(_ record: LinkRecord) async throws {}
    func delete(_ name: String) async throws {}
    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        ([], [], token)
    }
}
