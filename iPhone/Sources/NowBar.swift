import SwiftUI

/// Friday's own on the phone: what's on now, docked over the tabs as a player docks what's playing (Music's mini
/// player). A ring fills as the block's time goes by; Start, Pause and Done are a thumb away; tap it and the calendar
/// shows now. Its words are the Mac's Now bar's (web/src/now/Dock.tsx).
struct NowBar: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    let s: Snapshot

    var body: some View {
        TimelineView(.periodic(from: .now, by: 15)) { context in
            let now = Words.localNow(s.timezone, at: Clock.now(context.date))
            let today = s.words.planningDay(now)
            let state = Day.now(s, at: now)
            HStack(spacing: 12) {
                Button {
                    place.tab = .calendar
                    place.day = today
                } label: {
                    HStack(spacing: 12) {
                        ring(state, now: now)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(title(state, today: today))
                                .font(.subheadline.weight(.semibold)).lineLimit(1)
                                .accessibilityIdentifier("now.title")
                            Text(detail(state, now: now, today: today))
                                .font(Look.printed(.caption)).foregroundStyle(.secondary).lineLimit(1)
                                .accessibilityIdentifier("now.detail")
                        }
                        Spacer(minLength: 0)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Show now on the calendar")
                controls(state)
            }
            .padding(.horizontal, 14)
            .frame(maxHeight: .infinity)
            .contextMenu {  // what the ring says; what's timed alongside, each with the Mac's Done and Stop (Dock.tsx)
                let said = line(state, now: now).words
                if !said.isEmpty { Text(said) }
                ForEach(s.alongside ?? [], id: \.itemId) { t in
                    let title = t.title ?? "it"
                    Section("Also timing \(title)") {
                        Button("Done: stop it and mark \(title) done", systemImage: "checkmark") {
                            Task { await phone.stop(t.itemId, done: true) }
                        }
                        Button("Stop timing \(title)", systemImage: "stop.fill") { Task { await phone.stop(t.itemId, done: false) } }
                    }
                }
            }
        }
    }

    /// What the ring fills with, as the Mac's Now bar's line (Day.taskLine, Day.eventLine): for work, how much of it is
    /// done, with what the timer has run; in an event, how much of it has gone.
    private func line(_ state: Day.Now, now: String) -> Day.Line {
        switch state {
        case .timing(let itemId, _, let since, _):
            return Day.taskLine(s.todos.first { $0.id == itemId }, runningMin: since.flatMap { Words.minutes(from: $0, to: now) } ?? 0)
        case .on(let block):
            return block.isFixed ? Day.eventLine(block, at: now) : Day.taskLine(s.todos.first { $0.id == block.itemId })
        case .free:
            return Day.Line(share: 0, words: "")
        }
    }

    @ViewBuilder
    private func ring(_ state: Day.Now, now: String) -> some View {
        let line = line(state, now: now)
        let (paint, filled): (Color, Double) = {
            switch state {
            case .timing, .on: return (line.muted ? Color.secondary : Look.accent, line.share)  // the Mac's: ink, an event's gray
            case .free:  // nothing on: Friday's ring, as far round the week as it's come
                let week = FridayCountdown(at: Clock.now(), calendar: .current)
                return (week.isFriday ? Look.mark : Look.accent, week.ringLevel)
            }
        }()
        ZStack {
            Circle().stroke(paint.opacity(0.22), lineWidth: 3.5)
            Circle().trim(from: 0, to: filled).stroke(paint, style: StrokeStyle(lineWidth: 3.5, lineCap: .round))
                .rotationEffect(.degrees(-90))
            if case .timing = state { Circle().fill(paint).frame(width: 7, height: 7) }
        }
        .frame(width: 26, height: 26)
        .accessibilityElement()
        .accessibilityLabel(line.words)
        .accessibilityHidden(line.words.isEmpty)
        .accessibilityIdentifier("now.ring")
    }

    @ViewBuilder
    private func controls(_ state: Day.Now) -> some View {
        switch state {
        case .timing:
            Button { Task { await phone.stop(done: false) } } label: { Image(systemName: "pause.fill") }
                .accessibilityLabel("Pause the timer")
            Button { Task { await phone.stop(done: true) } } label: { Image(systemName: "checkmark") }
                .accessibilityLabel("Stop the timer and mark it done")
        case .on(let block) where block.isWork:
            Button { Task { await phone.start(block.itemId, block.title) } } label: { Image(systemName: "play.fill") }
                .accessibilityLabel("Start the timer")
            Button { Task { await phone.done(block.itemId) } } label: { Image(systemName: "checkmark") }
                .accessibilityLabel("Mark it done")
        default:
            EmptyView()
        }
    }

    private func title(_ state: Day.Now, today: String) -> String {
        switch state {
        case .timing(_, let title, _, _): return title
        case .on(let block): return block.title
        case .free(let next): return next.map { "Free until \(s.words.when($0.start, today: today))" } ?? "Free for the rest of today"
        }
    }

    private func detail(_ state: Day.Now, now: String, today: String) -> String {
        switch state {
        case .timing(_, _, let since, _):
            let minutes = since.flatMap { Words.minutes(from: $0, to: now) } ?? 0
            let also = s.alongside?.count ?? 0  // as the Mac's Dock: "+1" for each timed alongside
            return "Timing · \(Words.dur(max(0, minutes)))" + (also > 0 ? " · +\(also)" : "")
        case .on(let block): return "Now · until \(s.words.when(block.end, today: today))"
        case .free(let next): return next.map { "Next: \($0.title)" } ?? "Nothing needs this time. It's yours."
        }
    }
}
