import SwiftUI

/// What's on now, opened from the Now bar as a player opens from its mini player (11 Dec, the user: "i don't like the
/// 'mark it done' popup"): Friday's ring as a stopwatch's dial with the time running in it, Pause and Done under it as
/// the Clock app's round buttons, and what's timed alongside as the Mac's Dock lists it: a quiet row each, its clock
/// under its title, Done and Stop at the row's end (their long words are what VoiceOver says, as the Mac's are its
/// tooltips). It stays open after each, as a card does.
struct NowSheet: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @Environment(\.dismiss) var dismiss
    let s: Snapshot

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in  // by the app's clock (a test's is shifted)
            let at = Clock.now(context.date)
            let now = Words.localNow(s.timezone, at: at)
            let today = s.words.planningDay(now)
            let state = Day.now(s, at: now)
            let line = Day.line(s, state, at: now)
            ScrollView {
                VStack(spacing: 0) {
                    dial(state, line: line, at: at)
                        .padding(.top, 26)
                    Text(title(state, today: today))
                        .font(Look.head(.title3))
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, 28)
                        .padding(.top, 16)
                        .accessibilityIdentifier("now.sheet.title")
                    let words = said(state, line: line)
                    if !words.isEmpty {
                        Text(words).font(.subheadline).foregroundStyle(.secondary)
                            .multilineTextAlignment(.center).padding(.horizontal, 28).padding(.top, 4)
                    }
                    transport(state)
                        .padding(.top, 22)
                    alongside(at: at)
                        .padding(.top, 26)
                    Button {
                        place.tab = .calendar
                        place.day = today
                        dismiss()
                    } label: {
                        Label("Show on the calendar", systemImage: "calendar")
                            .font(.subheadline.weight(.medium))
                            .padding(.vertical, 10).padding(.horizontal, 16)
                            .contentShape(Rectangle())
                    }
                    .foregroundStyle(Look.accent)
                    .padding(.top, 18)
                    .padding(.bottom, 16)
                }
                .frame(maxWidth: .infinity)
            }
        }
        .presentationDetents([.fraction(0.68), .large])
        .presentationDragIndicator(.visible)
        .presentationBackground(Look.desk)
    }

    /// The ring at a stopwatch's size: filled as the Now bar's, with what it counts in its middle.
    private func dial(_ state: Day.Now, line: Day.Line, at: Date) -> some View {
        let (paint, filled) = NowBar.ringStyle(state, line: line)
        let (big, small) = middle(state, at: at)
        return ZStack {
            Circle().stroke(paint.opacity(0.16), lineWidth: 8)
            Circle().trim(from: 0, to: filled).stroke(paint, style: StrokeStyle(lineWidth: 8, lineCap: .round))
                .rotationEffect(.degrees(-90))
            VStack(spacing: 2) {
                Text(big)
                    .font(.system(size: 30, weight: .medium, design: .monospaced))
                    .monospacedDigit()
                    .minimumScaleFactor(0.7)
                    .lineLimit(1)
                    .foregroundStyle(Look.ink)
                    .accessibilityIdentifier("now.sheet.clock")
                Text(small).font(Look.printed(.caption)).foregroundStyle(.secondary)
            }
            .padding(.horizontal, 18)
        }
        .frame(width: 148, height: 148)
        .accessibilityElement(children: .combine)
    }

    /// The dial's middle: the timer's running time; else until when what's on is on; else until when you're free.
    private func middle(_ state: Day.Now, at: Date) -> (String, String) {
        switch state {
        case .timing(_, _, let since, _):
            let start = since.flatMap { Words.date($0, in: s.timezone) }
            return (Words.hms(start.map { max(0, at.timeIntervalSince($0)) } ?? 0), "Timing")
        case .on(let block):
            return (s.words.clockTime(block.end), "Until")
        case .free(let next):
            return next.map { (s.words.clockTime($0.start), "Free until") } ?? ("Free", "for the rest of today")
        }
    }

    private func title(_ state: Day.Now, today: String) -> String {
        switch state {
        case .timing(_, let title, _, _): return title
        case .on(let block): return block.title
        case .free(let next): return next.map { "Next: \($0.title)" } ?? "Nothing needs this time. It's yours."
        }
    }

    /// The ring's words, as the Mac's Now bar's line says them ("1h 19m of 1h 30m done").
    private func said(_ state: Day.Now, line: Day.Line) -> String {
        if case .free = state { return "" }
        return line.words
    }

    @ViewBuilder
    private func transport(_ state: Day.Now) -> some View {
        switch state {
        case .timing:
            HStack(spacing: 40) {
                RoundAction(icon: "pause.fill", label: "Pause", said: "Pause the timer") {
                    Task { await phone.stop(done: false) }
                }
                RoundAction(icon: "checkmark", label: "Done", said: "Stop the timer and mark it done", filled: true) {
                    Task { await phone.stop(done: true) }
                }
            }
        case .on(let block) where block.isWork:
            HStack(spacing: 40) {
                RoundAction(icon: "play.fill", label: "Start", said: "Start the timer", filled: true) {
                    Task { await phone.start(block.itemId, block.title) }
                }
                RoundAction(icon: "checkmark", label: "Done", said: "Mark it done") {
                    Task { await phone.done(block.itemId) }
                }
            }
        default:
            EmptyView()
        }
    }

    /// Each thing timed alongside, as the Mac's Dock has it: "Also timing", its title, its clock; Done and Stop.
    @ViewBuilder
    private func alongside(at: Date) -> some View {
        let timers = s.alongside ?? []
        if !timers.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                Text("Also timing").font(.footnote.weight(.medium)).foregroundStyle(.secondary).padding(.leading, 6)
                ForEach(timers, id: \.itemId) { t in row(t, at: at) }
            }
            .padding(.horizontal, 16)
        }
    }

    private func row(_ t: Snapshot.Timer, at: Date) -> some View {
        let title = t.title ?? "it"
        let since = t.started.flatMap { Words.date($0, in: s.timezone) }
        return HStack(spacing: 12) {
            Circle().fill(Color.secondary.opacity(0.7)).frame(width: 7, height: 7)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).foregroundStyle(Look.ink).lineLimit(2).fixedSize(horizontal: false, vertical: true)
                Text(since.map { Words.hms(max(0, at.timeIntervalSince($0))) } ?? "")
                    .font(Look.printed(.footnote)).monospacedDigit().foregroundStyle(.secondary)
            }
            Spacer(minLength: 8)
            SmallAction(icon: "checkmark", said: "Done: stop it and mark \(title) done") {
                Task { await phone.stop(t.itemId, done: true) }
            }
            SmallAction(icon: "stop.fill", said: "Stop timing \(title); what you're on goes on") {
                Task { await phone.stop(t.itemId, done: false) }
            }
        }
        .padding(.vertical, 12)
        .padding(.leading, 14)
        .padding(.trailing, 10)
        .background(Look.leaf, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("now.alongside")
    }
}

/// A round button with its word under it, as the Clock app's: ink-filled for the one you came for, tinted otherwise.
struct RoundAction: View {
    let icon: String
    let label: String
    let said: String
    var filled = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(spacing: 7) {
                Image(systemName: icon)
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(filled ? Look.leaf : Look.accent)
                    .frame(width: 64, height: 64)
                    .background(filled ? Look.accent : Look.accent.opacity(0.12), in: Circle())
                Text(label).font(.footnote.weight(.medium)).foregroundStyle(Look.ink)
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(said)
    }
}

/// A small round button at a row's end: its spot fixed whatever the row says.
struct SmallAction: View {
    let icon: String
    let said: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: icon)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(Look.accent)
                .frame(width: 36, height: 36)
                .background(Look.accent.opacity(0.1), in: Circle())
                .frame(width: 44, height: 44)  // a thumb's target
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(said)
    }
}
