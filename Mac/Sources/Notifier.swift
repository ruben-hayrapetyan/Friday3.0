import Foundation
import UserNotifications

/// Friday's notifications on this Mac (21 Dec, approved: UI/goals-4-2/notifications.html; they were taken away 27 Oct
/// and are back as you set them): the server's `notifications` read each minute and handed to the system
/// (TellingCenter): Friday's own events at their alerts, the Inbox's new things once.
@MainActor
final class Notifier {
    private var poll: Timer?

    func start() {
        UNUserNotificationCenter.current().delegate = TellingInFront.shared
        poll = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in
            Task { @MainActor in await self.check() }
        }
        Task { await check() }
    }

    private func check() async {
        guard let said = Notifier.said(await Server.get("api/q/notifications")) else { return }
        await TellingCenter.tell(said)
    }

    /// The server's answer, read: nil for none (Friday not answering yet).
    nonisolated static func said(_ json: Any?) -> Telling.Said? {
        guard let json, let data = try? JSONSerialization.data(withJSONObject: json) else { return nil }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try? decoder.decode(Telling.Said.self, from: data)
    }
}
