import SwiftUI

/// Friday's own on the phone: what's on now, docked over the tabs as a player docks what's playing (Music's mini
/// player). A ring fills as the block's time goes by; Start, Pause and Done are a thumb away; tap it and it opens, as
/// the player does (NowSheet). Two or three timed at once split it into equal halves or thirds, in the order they were
/// started, each its ring, name and time (16 Dec: "for both to look equally as important"); any of them opens the
/// sheet, where each has its Pause and Done. Its words are the Mac's Now bar's (web/src/now/Dock.tsx).
struct NowBar: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    let s: Snapshot

    var body: some View {
        TimelineView(.periodic(from: .now, by: 15)) { context in
            let now = Words.localNow(s.timezone, at: Clock.now(context.date))
            let today = Words.calendarDay(now)
            let state = Day.now(s, at: now)
            let timed = s.timed(at: Clock.now(context.date))
            if timed.count > 1 {
                split(timed)
            } else if Day.breakRow(s, state, today: today), let day = s.breakDays?.first(where: { $0.date == today }) {
                onBreak(day, today: today)  // a break day, nothing timed: its list, as the Mac's Now bar (17 Dec)
            } else {
                one(state, now: now, today: today, ran: timed.first?.ranMin)
            }
        }
        // iOS keeps the bar's height as text grows: past this size its two lines were cut through (24 Dec). What it
        // opens has the same words at any size.
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background { panel }
    }

    /// Settings → Appearance → Floating panels: iOS's glass, or painted over it, plain or with a thin line round it.
    @ViewBuilder private var panel: some View {
        if Look.worn.panel != .glass {
            Capsule().fill(Look.card).overlay { if Look.worn.panel == .outline { Capsule().strokeBorder(Look.line, lineWidth: 1) } }
        }
    }

    /// A break day with nothing timed (the Mac's BreakTap): its name, what's left on today's list, and the list.
    private func onBreak(_ day: Snapshot.BreakDay, today: String) -> some View {
        HStack(spacing: 10) {
            Image(systemName: "calendar.badge.minus").foregroundStyle(Look.breakInk)
            Text("\(day.vacation?.name ?? "Break") · \(Lists.breakToday(day))")
                .font(.subheadline).lineLimit(2)
                .accessibilityIdentifier("now.break")
            Spacer(minLength: 0)
            if !day.items.isEmpty {
                Button("Today's list") { place.breakOpen = .init(id: today) }
                    .buttonStyle(.bordered).tapFeedback()
                    .font(.footnote.weight(.semibold))
            }
        }
        .padding(.horizontal, 14)
        .frame(maxHeight: .infinity)
    }

    /// Several timed: a part each, alike, with a hairline between.
    private func split(_ timed: [Timed]) -> some View {
        HStack(spacing: 0) {
            ForEach(Array(timed.enumerated()), id: \.element.itemId) { index, t in
                if index > 0 { Rectangle().fill(Look.ink.opacity(0.14)).frame(width: 1, height: 28) }
                Button {
                    place.nowOpen = true
                } label: {
                    HStack(spacing: timed.count > 2 ? 7 : 9) {
                        let share = t.part
                        ZStack {
                            Circle().stroke(Look.accent.opacity(0.22), lineWidth: 3)
                            Group {
                                Circle().trim(from: 0, to: share).stroke(Look.accent, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                                    .rotationEffect(.degrees(-90))
                                Circle().fill(Look.accent).frame(width: 5, height: 5)
                            }
                            .lit(.ring, Look.accent)
                        }
                        .frame(width: timed.count > 2 ? 20 : 24, height: timed.count > 2 ? 20 : 24)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(t.title).font((timed.count > 2 ? Font.caption : .footnote).weight(.semibold)).lineLimit(1)
                            Text(Words.dur(t.ranMin)).font(Look.printed(.caption2)).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, timed.count > 2 ? 8 : 12)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .contentShape(Rectangle())
                }
                .buttonStyle(Pressable())
                .accessibilityLabel("Timing: \(t.title)")
                .accessibilityValue(Words.dur(t.ranMin) + (t.lengthMin == nil ? "" : " · \(t.progressWords)"))
                .accessibilityHint("Opens what you're timing")
                .accessibilityIdentifier("now.part")
            }
        }
        .padding(.horizontal, 4)
        .frame(maxHeight: .infinity)
    }

    private func one(_ state: Day.Now, now: String, today: String, ran: Int?) -> some View {
        HStack(spacing: 12) {
            Button {
                place.nowOpen = true
            } label: {
                HStack(spacing: 12) {
                    ring(state, now: now, ran: ran)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(title(state, today: today))
                            .font(.subheadline.weight(.semibold)).lineLimit(1)
                            .accessibilityIdentifier("now.title")
                        Text(detail(state, now: now, today: today, ran: ran))
                            .font(Look.printed(.caption)).foregroundStyle(.secondary).lineLimit(1)
                            .accessibilityIdentifier("now.detail")
                    }
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(Pressable())
            .accessibilityLabel("Now: \(title(state, today: today))")  // what's on, said (it was "What's on now")
            .accessibilityValue(detail(state, now: now, today: today, ran: ran))
            .accessibilityHint("Opens it: the timer, and how much is done")
            HStack(spacing: 0) { controls(state) }
        }
        .padding(.leading, 14).padding(.trailing, 4)  // less at this end: a button's room reaches past its icon
        .frame(maxHeight: .infinity)
    }

    /// The ring's paint and how far round it is: for work, how much is done, in ink; in an event, how much of it has
    /// gone, in gray (the Mac's Now bar's line, Day.line); nothing on, Friday's ring, as far round the week as it's come.
    static func ringStyle(_ state: Day.Now, line: Day.Line) -> (Color, Double) {
        switch state {
        case .timing, .on: return (line.muted ? Color.secondary : Look.accent, line.share)
        case .free:
            let week = FridayCountdown(at: Clock.now(), calendar: .current)
            return (week.isFriday ? Look.mark : Look.accent, week.ringLevel)
        }
    }

    @ViewBuilder
    private func ring(_ state: Day.Now, now: String, ran: Int?) -> some View {
        let line = Day.line(s, state, at: now, ran: ran)
        let (paint, filled) = Self.ringStyle(state, line: line)
        ZStack {
            Circle().stroke(paint.opacity(0.22), lineWidth: 3.5)
            let arc = Circle().trim(from: 0, to: filled).stroke(paint, style: StrokeStyle(lineWidth: 3.5, lineCap: .round))
                .rotationEffect(.degrees(-90))
            if case .timing = state {
                arc.lit(.ring, paint)
                Circle().fill(paint).frame(width: 7, height: 7).lit(.ring, paint)
            } else {
                arc
            }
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
        case .timing(let itemId, _, _, _):  // the one shown, by its id (23 Dec, the audit: the Mac's may be another by now)
            Button { Task { await phone.stop(itemId, done: false) } } label: { icon("pause.fill") }
                .accessibilityLabel("Pause the timer")
            Button { Task { await phone.stop(itemId, done: true) } } label: { icon("checkmark") }
                .accessibilityLabel("Stop the timer and mark it done")
        case .on(let block) where block.isWork:
            Button { Task { await phone.start(block.itemId, block.title) } } label: { icon("play.fill") }
                .accessibilityLabel("Start the timer")
            Button { Task { await phone.done(block.itemId) } } label: { icon("checkmark") }
                .accessibilityLabel("Mark it done")
        default:
            EmptyView()
        }
    }

    /// A button's icon, with a thumb's room (24 Dec, the audit: only the icon answered, 12 points from the next).
    private func icon(_ name: String) -> some View {
        Image(systemName: name).frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
    }

    private func title(_ state: Day.Now, today: String) -> String {
        switch state {
        case .timing(_, let title, _, _): return title
        case .on(let block): return block.title
        case .free(let next): return next.map { "Free until \(s.words.startWhen($0.start, today: today))" } ?? "Free for the rest of today"
        }
    }

    private func detail(_ state: Day.Now, now: String, today: String, ran: Int?) -> String {
        switch state {
        case .timing(_, _, let since, _):
            let minutes = ran ?? since.flatMap { Words.minutes(from: $0, to: now) } ?? 0
            return "Timing · \(Words.dur(max(0, minutes)))"
        case .on(let block): return "Now · until \(s.words.when(block.end, today: today))"
        case .free(let next): return next.map { "Next: \($0.title)" } ?? "Nothing needs this time. It's yours."
        }
    }
}
