import SwiftUI
import WidgetKit

/// Friday's widgets on the Mac (21 Dec, approved: UI/goals-4-2/index.html): small and medium, on the desktop or in
/// Notification Center, the iPhone's own (GlanceViews), from what Friday on this Mac leaves in their app group; each
/// wears Friday's Appearance. A tap opens Friday's plan.
@main
struct FridayMacGlances: WidgetBundle {
    init() { Look.registerFaces() }  // the Mac's heading faces

    var body: some Widget { MacNowWidget() }
}

struct MacGlanceEntry: TimelineEntry {
    let date: Date
    let glance: Glance
    let look: Snapshot.LookOut
}

struct MacGlanceProvider: TimelineProvider {
    func placeholder(in context: Context) -> MacGlanceEntry {
        MacGlanceEntry(date: Date(), glance: Glance(kind: .next, title: "Your next block", preset: "Task"), look: .standard)
    }

    func getSnapshot(in context: Context, completion: @escaping (MacGlanceEntry) -> Void) {
        completion(entries(from: Date()).first ?? placeholder(in: context))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<MacGlanceEntry>) -> Void) {
        let now = Date()
        let all = entries(from: now)
        // asked again after its last moment, or in an hour (Friday reloads them as it changes)
        completion(Timeline(entries: all.isEmpty ? [placeholder(in: context)] : all,
                            policy: .after(all.last?.date ?? now.addingTimeInterval(3600))))
    }

    private func entries(from now: Date) -> [MacGlanceEntry] {
        guard let s = MacGlanceFeed.snapshot(at: GlanceGroup.url()) else { return [] }
        return MacGlanceFeed.entries(s, from: now).map { MacGlanceEntry(date: $0.date, glance: $0.glance, look: s.look ?? .standard) }
    }
}

struct MacNowWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "FridayNow", provider: MacGlanceProvider()) { entry in
            MacNowWidgetView(entry: entry)
        }
        .configurationDisplayName("Now and next")
        .description("What's on now and its time, or what's next and when.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

struct MacNowWidgetView: View {
    let entry: MacGlanceEntry
    @Environment(\.widgetFamily) private var family

    var body: some View {
        Themed(look: entry.look) {
            GlanceEntryView(glance: entry.glance, size: family == .systemMedium ? .medium : .small)
                .containerBackground(for: .widget) { GlanceTheme.leaf(entry.look) }
        }
        .widgetURL(URL(string: "\(scheme)://open?page=plan"))
    }

    private var scheme: String { Bundle.main.object(forInfoDictionaryKey: "FridayLinkScheme") as? String ?? "friday" }
}
