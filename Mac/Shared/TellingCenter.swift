import Foundation
import UserNotifications

/// Friday's notifications handed to the system (21 Dec, approved: UI/goals-4-2/notifications.html), the same on the Mac
/// and the iPhone: Friday's own events waiting at their alerts, kept as `notifications` says them, and the Inbox's new
/// things told at once, each once (Telling). Quieted only in the device's own Settings → Notifications → Friday.
@MainActor
enum TellingCenter {
    static let seenKey = "inbox.told"  // what the Inbox had when last looked at

    static func tell(_ said: Telling.Said, defaults: UserDefaults = .standard) async {
        let center = UNUserNotificationCenter.current()
        if await center.notificationSettings().authorizationStatus == .notDetermined {
            guard said.inbox || !said.events.isEmpty else { return }  // asked the first time there's something to tell
            _ = try? await center.requestAuthorization(options: [.alert, .sound])
        }
        let waiting = await center.pendingNotificationRequests().map(\.identifier)
        let clock = said.clock ?? "12h"
        let (remove, add) = Telling.reschedule(said.events, clock: clock, waiting: waiting)
        center.removePendingNotificationRequests(withIdentifiers: remove)
        for e in add {
            guard let at = Telling.moment(e), at > Date() else { continue }
            let banner = Telling.banner(e, clock: clock)
            let parts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: at)
            try? await center.add(UNNotificationRequest(identifier: Telling.id(e, clock: clock), content: content(banner),
                                                        trigger: UNCalendarNotificationTrigger(dateMatching: parts, repeats: false)))
        }
        let (tell, seen) = Telling.inbox(said, seen: (defaults.array(forKey: seenKey) as? [String]).map(Set.init))
        defaults.set(Array(seen).sorted(), forKey: seenKey)
        if let banner = Telling.banner(tell) {
            try? await center.add(UNNotificationRequest(identifier: "friday.inbox.\(UUID().uuidString)", content: content(banner),
                                                        trigger: nil))
        }
    }

    private static func content(_ banner: (title: String, body: String)) -> UNMutableNotificationContent {
        let content = UNMutableNotificationContent()
        content.title = banner.title
        content.body = banner.body
        content.sound = .default
        return content
    }
}

/// Shown in front too, as Calendar's alerts are: an alert at its moment whether Friday's window is open or not.
final class TellingInFront: NSObject, UNUserNotificationCenterDelegate {
    static let shared = TellingInFront()

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner, .sound, .list])
    }
}
