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
        }
    }

    @ViewBuilder
    private func ring(_ state: Day.Now, now: String) -> some View {
        let (paint, filled): (Color, Double) = {
            switch state {
            case .timing(_, _, _, let block): return (Look.now, block.map { Day.progress($0, at: now) } ?? 1)
            case .on(let block): return (Paint.of(block), Day.progress(block, at: now))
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
        .accessibilityHidden(true)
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
            return "Timing · \(Words.dur(max(0, minutes)))"
        case .on(let block): return "Now · until \(s.words.when(block.end, today: today))"
        case .free(let next): return next.map { "Next: \($0.title)" } ?? "Nothing needs this time. It's yours."
        }
    }
}
