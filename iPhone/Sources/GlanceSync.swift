import ActivityKit
import SwiftUI
import UIKit
import WidgetKit

/// Keeps the glances outside Friday's window as the app shows things (20 Dec, approved: UI/goals-4-2/index.html):
/// the widgets' timeline left for them in the app group, and the Lock Screen's live timer started (only while Friday
/// is open: iOS's rule), changed, or ended (LiveTimerStep). Called as what's shown changes, and after iCloud's push.
@MainActor
enum GlanceSync {
    private static var leaving: Task<Void, Never>?

    /// Gives the widgets' own part, for what must wait for it: their week is worked out off the screen's thread (it takes
    /// longer than a frame, and a tap that changed something waited for it), each after the one before, so the newest is
    /// what's left. Not while a sample week has the clock (23 Dec, the audit: your first plan, there meanwhile, was in the
    /// widgets as of a Thursday in November): as it closes, they're given what's shown (FridayPhoneApp). iOS draws them
    /// again only when that differs from what they were left (GlanceFeed.redraws).
    @discardableResult
    static func update(_ shown: Snapshot?) -> Task<Void, Never>? {
        guard let shown, !Clock.borrowed else { return nil }
        let now = Clock.now()
        let shift = Clock.shift * 60  // a test's clock, ahead of the real one: iOS draws counts and rings in real time
        let widgets = Task.detached(priority: .userInitiated) { [before = leaving] in
            await before?.value
            let feed = GlanceFeed.make(shown, from: now).real(shift), last = GlanceStore.load()
            GlanceStore.save(feed)  // each time: a widget reads on from the newest by itself, a day at a time
            if feed.redraws(last, at: now.addingTimeInterval(-shift)) { WidgetCenter.shared.reloadAllTimelines() }
        }
        leaving = widgets
        let running = Activity<TimerAttributes>.activities
        let open = UIApplication.shared.applicationState == .active && ActivityAuthorizationInfo().areActivitiesEnabled
        let wanted = TimerState.of(shown, at: now)?.real(shift)
        switch LiveTimerStep.of(running: running.first?.content.state, wanted: wanted, open: open) {
        case .none:
            break
        case .start(let state):
            _ = try? Activity.request(attributes: TimerAttributes(), content: content(state), pushType: nil)
        case .update(let state):
            Task { for activity in running { await activity.update(content(state)) } }
        case .end:
            Task { for activity in running { await activity.end(nil, dismissalPolicy: .immediate) } }
        }
        return widgets
    }

    /// Nothing left of what was shown, in the widgets, on the Lock Screen or to ring: another iCloud account's (24 Dec).
    static func clear() async {
        let widgets = Task.detached { [before = leaving] in
            await before?.value
            GlanceStore.save(GlanceFeed())
            WidgetCenter.shared.reloadAllTimelines()
        }
        leaving = widgets
        for activity in Activity<TimerAttributes>.activities { await activity.end(nil, dismissalPolicy: .immediate) }
        await TellingCenter.tell(Telling.Said(inbox: false, clock: nil, events: [], waiting: []))
        await widgets.value
    }

    /// Stale when its estimate runs out: the live timer draws the extra in red from then, without the app.
    private static func content(_ state: TimerState) -> ActivityContent<TimerState> {
        ActivityContent(state: state, staleDate: state.ringTo)
    }
}

/// Every glance, drawn in the app for its screen tests and the App Store's pictures (FRIDAY_GLANCES): the live timer's
/// line on a Lock Screen, the Dynamic Island's parts, the Home Screen's widgets and the Lock Screen's two, from what's
/// shown now, in Friday's Appearance.
struct GlancePreview: View {
    let s: Snapshot

    var body: some View {
        let now = Clock.now()
        let shift = Clock.shift * 60  // the sample's Thursday: its moments in real time, as iOS counts
        let glance = Glance.of(s, at: now).real(shift)
        let look = s.look ?? .standard
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                if let state = TimerState.of(s, at: now)?.real(shift) {
                    caption("Lock Screen")
                    Themed(look: look) {
                        TimerLine(state: state).background(GlanceTheme.leaf(look), in: RoundedRectangle(cornerRadius: 22))
                    }
                    .padding(14).background(Color(red: 0.17, green: 0.21, blue: 0.19), in: RoundedRectangle(cornerRadius: 30))
                    .accessibilityIdentifier("glance.lock")
                    caption("Dynamic Island, expanded")
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            LiveRing(from: state.ringFrom, to: state.ringTo, color: Paint.color(state.shade), width: 3.5)
                                .frame(width: 26, height: 26)
                            Text(state.title).font(Look.head(.headline)).lineLimit(1)
                            Spacer()
                            TimerCount(from: state.sittingFrom, color: Paint.color(state.shade))
                        }
                        TimerMore(state: state)
                    }
                    .padding(18).background(.black, in: RoundedRectangle(cornerRadius: 40)).environment(\.colorScheme, .dark)
                    .accessibilityIdentifier("glance.island")
                }
                caption("Home Screen")
                Themed(look: look) {
                    HStack(spacing: 16) {
                        GlanceEntryView(glance: glance, at: Date(), size: .small).padding(15).frame(width: 170, height: 170)
                            .background(GlanceTheme.leaf(look), in: RoundedRectangle(cornerRadius: 24))
                        Spacer(minLength: 0)
                    }
                    GlanceEntryView(glance: glance, at: Date(), size: .medium).padding(15).frame(height: 170)
                        .background(GlanceTheme.leaf(look), in: RoundedRectangle(cornerRadius: 24))
                }
                .accessibilityIdentifier("glance.home")
                caption("Lock Screen widgets")
                HStack(spacing: 12) {
                    GlanceEntryView(glance: glance, at: Date(), size: .round).frame(width: 56, height: 56)
                        .background(.white.opacity(0.14), in: Circle())
                    GlanceEntryView(glance: glance, at: Date(), size: .line).padding(10)
                        .background(.white.opacity(0.14), in: RoundedRectangle(cornerRadius: 14))
                }
                .foregroundStyle(.white).padding(14)
                .background(Color(red: 0.17, green: 0.21, blue: 0.19), in: RoundedRectangle(cornerRadius: 30))
                .environment(\.colorScheme, .dark)
                .accessibilityIdentifier("glance.accessories")
            }
            .padding(18)
        }
        .background(Look.desk)
        .environment(\.glanceInApp, true)
    }

    private func caption(_ words: String) -> some View {
        Text(words).font(.system(.caption, design: .monospaced)).textCase(.uppercase).foregroundStyle(.secondary)
    }
}

/// A glance's moments in real time (20 Dec): iOS draws a live count and ring against its own clock, so when Friday's
/// clock runs ahead of it (a test's FRIDAY_SHIFT_MINUTES, the sample week's Thursday) each moment moves back by as much.
/// On your phone the shift is 0 and nothing moves.
extension Glance {
    func real(_ shift: TimeInterval) -> Glance {
        guard shift != 0 else { return self }
        var g = self
        g.sittingFrom = g.sittingFrom?.addingTimeInterval(-shift)
        g.ringFrom = g.ringFrom?.addingTimeInterval(-shift)
        g.ringTo = g.ringTo?.addingTimeInterval(-shift)
        g.atDate = g.atDate?.addingTimeInterval(-shift)
        return g
    }
}

extension TimerState {
    func real(_ shift: TimeInterval) -> TimerState {
        guard shift != 0 else { return self }
        var t = self
        t.sittingFrom = t.sittingFrom.addingTimeInterval(-shift)
        t.ringFrom = t.ringFrom?.addingTimeInterval(-shift)
        t.ringTo = t.ringTo?.addingTimeInterval(-shift)
        return t
    }
}

extension GlanceFeed {
    func real(_ shift: TimeInterval) -> GlanceFeed {
        guard shift != 0 else { return self }
        var f = self
        f.entries = entries.map { Entry(date: $0.date.addingTimeInterval(-shift), glance: $0.glance.real(shift)) }
        return f
    }
}
