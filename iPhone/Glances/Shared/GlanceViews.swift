import SwiftUI

/// What each glance looks like (20 Dec, approved: UI/goals-4-2/index.html, "one ring, wherever you glance"): the live
/// timer's one line, the Dynamic Island's parts, the Home Screen's small and medium widgets and the Lock Screen's two.
/// Shared by the widgets and the app (its preview of them, for its screen tests). Each wears Friday's Appearance.

/// The ring: the task's paint toward its estimate, the extra past it in red, over a faint track of the same paint.
struct GlanceRing: View {
    let fraction: Double?  // nil: no estimate, the track alone
    let color: Color
    var width: CGFloat = 4

    var body: some View {
        ZStack {
            Circle().stroke(color.opacity(0.22), lineWidth: width)
            if let fraction {
                Circle().trim(from: 0, to: min(1, max(0.03, fraction)))
                    .stroke(color, style: StrokeStyle(lineWidth: width, lineCap: .round)).rotationEffect(.degrees(-90))
                if fraction > 1 {
                    Circle().trim(from: 0, to: min(1, fraction - 1))
                        .stroke(Look.now, style: StrokeStyle(lineWidth: width, lineCap: .round)).rotationEffect(.degrees(-90))
                }
            }
        }
        .padding(width / 2)
    }
}

/// The ring that fills on its own while the screen shows it (the system draws it advancing, without the app), and
/// ours past the estimate, the extra in red.
struct LiveRing: View {
    let from: Date?
    let to: Date?
    let color: Color
    var width: CGFloat = 4
    var past = false
    var at: Date? = nil  // the moment it's drawn for, a widget's entry; else now
    /// Drawn in the app (its preview of the glances): the system's advancing ring is a spinner there, so ours, as of now.
    @Environment(\.glanceInApp) private var inApp

    var body: some View {
        let moment = at ?? Date()
        if !inApp, let from, let to, Glance.ring(from: from, to: to, at: moment, past: past) == .running {
            ProgressView(timerInterval: from...to, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                .progressViewStyle(.circular)
                .tint(color)
        } else {
            GlanceRing(fraction: Glance.share(from: from, to: to, at: moment), color: color, width: width)
        }
    }
}

extension EnvironmentValues {
    @Entry var glanceInApp = false
}

/// Friday's theme on a glance: dark, light, or as the phone is (20 Dec, the user: "correspond with the color settings
/// chosen in friday"); its accent and heading face are worn with it (Look.wear).
struct Themed<Content: View>: View {
    let look: Snapshot.LookOut
    @ViewBuilder let content: Content
    @Environment(\.colorScheme) private var device

    var body: some View {
        let _ = Look.wear(look)
        content.environment(\.colorScheme, GlanceTheme.scheme(look) ?? device)
    }
}

enum GlanceTheme {
    static func scheme(_ look: Snapshot.LookOut) -> ColorScheme? { Ink.dark(look.theme).map { $0 ? .dark : .light } }
    /// The leaf a glance sits on, in Friday's theme: the phone's own when Friday says "Match system".
    static func leaf(_ look: Snapshot.LookOut) -> Color {
        switch Ink.dark(look.theme) {
        case true?: return Color(red: 0x1a / 255, green: 0x1d / 255, blue: 0x20 / 255)
        case false?: return Color(red: 0xfb / 255, green: 0xfb / 255, blue: 0xf8 / 255)
        case nil: return Look.leaf
        }
    }
}

// MARK: - the live timer

/// The count, which runs by itself, on one line and whole: past an hour it's wider, and shrinks to its room (23 Dec, the
/// audit: the Dynamic Island cut "1:23:45" off).
struct TimerCount: View {
    let from: Date
    var font = Font.system(size: 24, weight: .medium, design: .monospaced)
    var width: CGFloat = 108
    let color: Color

    var body: some View {
        Text(from, style: .timer).font(font).monospacedDigit().foregroundStyle(color)
            .lineLimit(1).minimumScaleFactor(0.7)
            .multilineTextAlignment(.trailing).frame(width: width, alignment: .trailing)
    }
}

/// The Lock Screen's live timer, the minimal one the user chose (20 Dec): one line, the ring, what you're timing, "+1"
/// or "+2" for the rest, and the count, which runs by itself; past the estimate the count is red.
struct TimerLine: View {
    let state: TimerState
    var past = false

    var body: some View {
        HStack(spacing: 12) {
            LiveRing(from: state.ringFrom, to: state.ringTo, color: Paint.color(state.shade), width: 4.5, past: past)
                .frame(width: 30, height: 30)
            Text(state.title).font(Look.head(.headline)).lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
            if state.more > 0 {
                Text("+\(state.more)").font(.system(.caption2, design: .monospaced).weight(.semibold))
                    .foregroundStyle(.secondary).padding(.horizontal, 5).padding(.vertical, 3)
                    .background(.secondary.opacity(0.12), in: RoundedRectangle(cornerRadius: 6))
            }
            TimerCount(from: state.sittingFrom, color: past ? Look.due : Look.ink)
        }
        .padding(.horizontal, 16).padding(.vertical, 14)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Timing \(state.title)")
    }
}

#if os(iOS)  // the live timer's: iOS alone has it (the Mac's widget is the same widgets, 21 Dec)
/// The expanded Dynamic Island's lower part: the estimate and what's next, then Pause and Done.
struct TimerMore: View {
    let state: TimerState

    var body: some View {
        let _ = Look.wear(state.look)  // worked out after the island, in Friday's Appearance all the same
        VStack(alignment: .leading, spacing: 12) {
            Text(words).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            HStack(spacing: 8) {
                Button(intent: PauseTimerIntent(itemId: state.itemId)) { Text("Pause").frame(maxWidth: .infinity) }
                    .buttonStyle(.bordered).tint(.gray)
                Button(intent: DoneTimerIntent(itemId: state.itemId)) { Text("Done").frame(maxWidth: .infinity) }
                    .prominent().tint(Look.accent)
            }
        }
    }

    private var words: String {
        var parts: [String] = []
        if let from = state.ringFrom, let to = state.ringTo { parts.append("about \(Words.dur(Int(to.timeIntervalSince(from) / 60)))") }
        if let next = state.next { parts.append(next) }
        return parts.joined(separator: " · ")
    }
}
#endif

// MARK: - the widgets

/// What a widget shows at one moment of its timeline.
struct GlanceEntryView: View {
    enum Size { case small, medium, round, line }
    let glance: Glance
    let at: Date  // the moment it's drawn for: iOS draws a widget's ahead of time
    let size: Size

    var body: some View {
        switch size {
        case .small: small
        case .medium: medium
        case .round: round
        case .line: line
        }
    }

    private var color: Color { Paint.color(glance.shade) }

    private var label: some View {
        HStack {
            Text(kicker).foregroundStyle(glance.kind == .timing || glance.kind == .on ? Look.due : .secondary)
            Spacer()
            if glance.kind == .timing {
                LiveRing(from: glance.ringFrom, to: glance.ringTo, color: color, width: 3, at: at).frame(width: 20, height: 20)
            } else if let at = glance.at {
                Text(glance.kind == .on ? "until \(glance.words.clockTime(at))" : glance.when(at))
                    .foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
            }
        }
        .font(.system(size: 10.5, weight: .semibold, design: .monospaced)).textCase(.uppercase)
    }

    private var kicker: String {
        switch glance.kind {
        case .timing, .on: return "Now"
        case .next: return "Next"
        case .breakDay: return "Break"
        case .nothing: return "Friday"
        }
    }

    private var what: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(glance.kind == .nothing ? glance.nothingWords : glance.title).font(Look.head(.headline)).lineLimit(2)
                .foregroundStyle(glance.kind == .nothing ? .secondary : .primary)
            if let tag = tag {
                HStack(spacing: 5) {
                    Circle().fill(color).frame(width: 7, height: 7)
                    Text(tag).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
        }
    }

    private var tag: String? {
        if glance.kind == .breakDay || glance.kind == .nothing { return nil }
        if glance.isEvent { return "Event" }
        return [glance.preset, glance.area].compactMap { $0 }.joined(separator: " · ").nilIfEmpty
    }

    @ViewBuilder private var foot: some View {
        switch glance.kind {
        case .timing:
            if let from = glance.sittingFrom {
                Text(from, style: .timer).font(.system(size: 28, weight: .medium, design: .monospaced)).monospacedDigit()
                    .lineLimit(1).minimumScaleFactor(0.6)
            }
        case .next:
            if let at = glance.at, let date = glance.atDate {
                VStack(alignment: .leading, spacing: 2) {
                    Text(glance.when(at)).font(.system(size: 15, weight: .semibold, design: .monospaced))
                        .lineLimit(1).minimumScaleFactor(0.8)
                    Text(date, style: .relative).font(.caption).foregroundStyle(.secondary)
                }
            }
        case .breakDay:
            Text(glance.line ?? "").font(.subheadline)
        case .on, .nothing:
            EmptyView()
        }
    }

    private var small: some View {
        VStack(alignment: .leading, spacing: 8) {
            label
            what
            Spacer(minLength: 0)
            foot
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var medium: some View {
        HStack(alignment: .top, spacing: 16) {
            small
            if glance != .noPlan { then }
        }
    }

    private var then: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Then").font(.system(size: 10.5, weight: .semibold, design: .monospaced)).textCase(.uppercase)
                .foregroundStyle(.secondary)
            ForEach(glance.then, id: \.self) { later in
                HStack(alignment: .firstTextBaseline, spacing: 7) {
                    RoundedRectangle(cornerRadius: 2).fill(Paint.color(later.shade)).frame(width: 3, height: 14)
                    Text(glance.when(later.at)).font(.system(size: 11.5, design: .monospaced))
                        .lineLimit(1).minimumScaleFactor(0.75)
                        .foregroundStyle(.secondary).frame(width: thenWidth, alignment: .leading)
                    Text(later.title).font(.footnote).lineLimit(1)
                }
            }
            if glance.then.isEmpty { Text("Nothing after").font(.footnote).foregroundStyle(.secondary) }
        }
        .frame(maxWidth: .infinity, alignment: .topLeading)
    }

    /// Wider when one of them is on another day ("Mon 9:30am"), so the titles still line up.
    private var thenWidth: CGFloat { glance.then.contains { glance.day($0.at) != nil } ? 64 : 52 }

    @ViewBuilder private var round: some View {
        if glance.kind == .timing {
            LiveRing(from: glance.ringFrom, to: glance.ringTo, color: .primary, width: 4, at: at).padding(4)
        } else if let at = glance.at, glance.kind == .next {
            VStack(spacing: 0) {
                if let day = glance.day(at) { Text(day).font(.system(size: 10, weight: .medium, design: .monospaced)) }
                Text(glance.words.clockTime(at)).font(.system(size: 12, weight: .semibold, design: .monospaced))
            }
            .lineLimit(1).minimumScaleFactor(0.6)
        } else {
            Image(systemName: "calendar")
        }
    }

    @ViewBuilder private var line: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(glance.kind == .nothing ? glance.nothingWords : glance.title).font(.headline).lineLimit(glance == .noPlan ? 2 : 1)
            HStack(spacing: 4) {
                if glance.kind == .timing, let from = glance.sittingFrom {
                    Text(from, style: .timer).monospacedDigit()
                } else if let at = glance.at {
                    Text(glance.kind == .on ? "until \(glance.words.clockTime(at))" : glance.when(at))
                } else if let words = glance.line {
                    Text(words)
                }
                if let then = glance.then.first, glance.kind == .timing || glance.kind == .on {
                    Text("· then \(then.title) \(glance.when(then.at))").lineLimit(1)
                }
            }
            .font(.caption)
        }
    }
}

private extension String {
    var nilIfEmpty: String? { isEmpty ? nil : self }
}
