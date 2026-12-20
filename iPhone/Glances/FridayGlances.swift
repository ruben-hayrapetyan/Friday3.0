import ActivityKit
import SwiftUI
import WidgetKit

/// Friday's glances outside its window (20 Dec, approved: UI/goals-4-2/index.html): the widgets ("Now and next", if
/// you add them) and the Lock Screen's live timer with its Dynamic Island. What they show the app works out
/// (Glance.swift) and leaves here (GlanceStore); each wears Friday's Appearance.
@main
struct FridayGlances: WidgetBundle {
    init() { Look.registerFaces() }  // the Mac's heading faces, as the app's

    var body: some Widget {
        NowWidget()
        LiveTimerWidget()
    }
}

// MARK: - the widgets

struct GlanceEntry: TimelineEntry {
    let date: Date
    let glance: Glance
    let look: Snapshot.LookOut
}

struct GlanceProvider: TimelineProvider {
    func placeholder(in context: Context) -> GlanceEntry {
        GlanceEntry(date: Date(), glance: Glance(kind: .next, title: "Your next block", preset: "Task"), look: .standard)
    }

    func getSnapshot(in context: Context, completion: @escaping (GlanceEntry) -> Void) {
        completion(entries(from: Date()).first ?? placeholder(in: context))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<GlanceEntry>) -> Void) {
        let now = Date()
        let all = entries(from: now)
        let shown = all.isEmpty ? [placeholder(in: context)] : all
        // asked again after its last moment, or in an hour when the app left none (it reloads them as it changes)
        completion(Timeline(entries: shown, policy: .after(all.last?.date ?? now.addingTimeInterval(3600))))
    }

    /// The app's timeline from `now`: what's showing now (the last moment before it), then each moment after.
    private func entries(from now: Date) -> [GlanceEntry] {
        guard let feed = GlanceStore.load() else { return [] }
        let before = feed.entries.last { $0.date <= now }
        let after = feed.entries.filter { $0.date > now }
        let current = before.map { [GlanceEntry(date: now, glance: $0.glance, look: feed.look)] } ?? []
        return current + after.map { GlanceEntry(date: $0.date, glance: $0.glance, look: feed.look) }
    }
}

struct NowWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "FridayNow", provider: GlanceProvider()) { entry in
            NowWidgetView(entry: entry)
        }
        .configurationDisplayName("Now and next")
        .description("What's on now and its time, or what's next and when.")
        .supportedFamilies([.systemSmall, .systemMedium, .accessoryCircular, .accessoryRectangular])
    }
}

struct NowWidgetView: View {
    let entry: GlanceEntry
    @Environment(\.widgetFamily) private var family

    var body: some View {
        Themed(look: entry.look) {
            GlanceEntryView(glance: entry.glance, size: size)
                .containerBackground(for: .widget) { GlanceTheme.leaf(entry.look) }
        }
        .widgetURL(url)
    }

    private var size: GlanceEntryView.Size {
        switch family {
        case .systemMedium: return .medium
        case .accessoryCircular: return .round
        case .accessoryRectangular: return .line
        default: return .small
        }
    }

    /// A tap opens Friday at it: what's timed or on, the Now sheet; what's next, its day.
    private var url: URL? {
        switch entry.glance.kind {
        case .timing, .on: return URL(string: "friday://now")
        case .next: return entry.glance.at.map { URL(string: "friday://day/\(Words.calendarDay($0))") } ?? nil
        case .breakDay, .nothing: return URL(string: "friday://today")
        }
    }
}

// MARK: - the live timer

struct LiveTimerWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: TimerAttributes.self) { context in
            Themed(look: context.state.look) {
                TimerLine(state: context.state, past: context.isStale)
            }
            .activityBackgroundTint(GlanceTheme.leaf(context.state.look))
            .activitySystemActionForegroundColor(Look.ink)
            .widgetURL(URL(string: "friday://now"))
        } dynamicIsland: { context in
            let state = context.state
            let color = Paint.color(state.shade)
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    LiveRing(from: state.ringFrom, to: state.ringTo, color: color, width: 3.5, past: context.isStale)
                        .frame(width: 26, height: 26)
                }
                DynamicIslandExpandedRegion(.center) {
                    Text(state.title).font(Look.head(.headline)).lineLimit(1)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(state.sittingFrom, style: .timer)
                        .font(.system(size: 24, weight: .medium, design: .monospaced)).monospacedDigit()
                        .foregroundStyle(context.isStale ? Look.now : color).frame(width: 96, alignment: .trailing)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    TimerMore(state: state)
                }
            } compactLeading: {
                LiveRing(from: state.ringFrom, to: state.ringTo, color: color, width: 3, past: context.isStale)
                    .frame(width: 20, height: 20)
            } compactTrailing: {
                Text(state.sittingFrom, style: .timer).font(.system(.callout, design: .monospaced).weight(.semibold))
                    .monospacedDigit().foregroundStyle(context.isStale ? Look.now : color).frame(width: 58)
            } minimal: {
                LiveRing(from: state.ringFrom, to: state.ringTo, color: color, width: 3, past: context.isStale)
                    .frame(width: 20, height: 20)
            }
            .widgetURL(URL(string: "friday://now"))
        }
    }
}
