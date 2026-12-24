import SwiftUI

/// What's on now, opened from the Now bar as a player opens from its mini player (11 Dec), drawn as a slice of your day
/// (16 Dec, the user's choices on UI/iphone-timer-redesign: "i like the new page and that its more full", "the 1,2,3
/// timers with 32 points looks good"): what you've timed is a block in its task's paint on the Calendar tab's ruler,
/// down to the red now line; the time timed stands on that line (32 points) and what's left hangs under it, dashed to
/// when you'd be done; what's next is named under the slice. Up to three timed at once, as equals: one fills the sheet,
/// two are columns, three are rows, in the order they were started, each with its own Pause, Done and More (Wrong
/// start time?, Forgot to stop?). Pause and Done are wide, at the thumb; the calendar button shows the day; the sheet
/// is as tall as what's in it. It stays open after each change, as a card does.
struct NowSheet: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @Environment(\.dismiss) var dismiss
    let s: Snapshot
    @State private var height: CGFloat = 640
    @State private var fixing: TimeFix.Ask?

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in  // by the app's clock (a test's is shifted)
            let at = Clock.now(context.date)
            let now = Words.localNow(s.timezone, at: at)
            let today = Words.calendarDay(now)
            let timed = s.timed(at: at)
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if timed.isEmpty {
                        notTiming(Day.now(s, at: now), now: now, today: today)
                    } else {
                        timing(timed, now: now, today: today)
                    }
                }
                .padding(.horizontal, 20)
                .padding(.top, 24)
                .padding(.bottom, 20)
                .frame(maxWidth: .infinity, alignment: .leading)
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { height = $0 }
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .presentationDetents([.height(height), .large])
        .presentationDragIndicator(.visible)
        .presentationBackground(Look.desk)
        .sheet(item: $fixing) { ask in TimeFix(ask: ask, s: s).environmentObject(phone) }
    }

    // MARK: - timing one, two or three

    @ViewBuilder
    private func timing(_ timed: [Timed], now: String, today: String) -> some View {
        let layout = TimedLayout(count: timed.count)
        let slice = DaySlice(timed: timed, now: now)
        let next = s.nextAfter(now, besides: Set(timed.map(\.itemId)))
        switch layout {
        case .one:
            let t = timed[0]
            head("Timing", since: "since \(s.words.clockTime(t.started))", share: share(t))
            Text(t.title)
                .font(Look.head(.title))
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 12)
                .accessibilityIdentifier("now.sheet.title")
            kindLine(t.preset, due: t.due, area: t.area, today: today).padding(.top, 4)
            SliceView(slice: slice, now: now, words: s.words, lanes: [lane(t, now: now, big: true)], height: 300)
                .padding(.top, 16)
            then(next, today: today)
            Text(totals(t)).font(.body).padding(.top, 12).padding(.horizontal, 4).accessibilityIdentifier("now.totals")
            wide(WideAction(label: "Pause", icon: "pause.fill", said: "Pause the timer", id: "now.sheet.pause") {
                     await phone.stop(t.itemId, done: false)
                 },
                 WideAction(label: "Done", icon: "checkmark", said: "Stop the timer and mark it done", filled: true, id: "now.sheet.done") {
                     await phone.stop(t.itemId, done: true)
                 })
            HStack(spacing: 22) {
                Button("Wrong start time?") { fixing = TimeFix.Ask(kind: .start, timed: t) }
                Button("Forgot to stop?") { fixing = TimeFix.Ask(kind: .stop, timed: t) }
            }
            .font(.subheadline)
            .foregroundStyle(Look.accent)
            .frame(maxWidth: .infinity)
            .padding(.top, 14)
        case .columns:
            head("Timing two things", since: nil, share: 0, titled: true)
            HStack(alignment: .top, spacing: 10) {
                ForEach(timed, id: \.itemId) { t in column(t, today: today) }
            }
            .fixedSize(horizontal: false, vertical: true)  // both as tall as the taller: equals (a title on two lines)
            .padding(.top, 12)
            SliceView(slice: slice, now: now, words: s.words, lanes: timed.map { lane($0, now: now, big: false) }, height: 236)
                .padding(.top, 12)
            then(next, today: today)
        case .rows:
            head("Timing three things", since: nil, share: 0, titled: true)
            VStack(spacing: 8) {
                ForEach(timed, id: \.itemId) { t in row(t, today: today) }
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(.top, 12)
            SliceView(slice: slice, now: now, words: s.words, lanes: timed.map { lane($0, now: now, big: false, narrow: true) },
                      height: 196)
                .padding(.top, 12)
            then(next, today: today)
        }
    }

    /// A timed sitting as a lane of the slice: the block from its start to now, what's left dashed after it, the time
    /// timed above the now line and what's left (or how far past its length) under it.
    private func lane(_ t: Timed, now: String, big: Bool, narrow: Bool = false) -> SliceView.Lane {
        let left = t.leftMin ?? 0
        var lane = SliceView.Lane(id: t.itemId, paint: paint(t), from: t.started, to: now, big: big)
        lane.name = big ? t.title : nil
        lane.sub = narrow ? nil : "\(s.words.clockTime(t.started))–now"
        lane.ghostTo = left > 0 ? t.ends(now: now) : nil
        lane.up = Words.hms(t.ranSeconds)
        lane.upWord = narrow ? nil : "timed"
        if t.overMin > 0 {  // the time stands on the line where its length ran out; how far past it, under that
            lane.lengthAt = t.lengthAt
            lane.over = "\(Words.dur(t.overMin)) over"
        } else if left > 0 {
            lane.down = Words.dur(left)
            lane.downWord = narrow ? nil : "left"
        }
        return lane
    }

    private func column(_ t: Timed, today: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            kindLine(t.preset, due: t.due, area: t.area, today: today, short: true)
            Text(t.title).font(Look.head(.headline)).lineLimit(2).fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: 44, alignment: .topLeading)
            Text(doneOf(t)).font(Look.printed(.caption)).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
            Spacer(minLength: 0)  // the buttons on one line across the columns
            HStack(spacing: 5) {
                small("pause.fill", said: "Pause the timer on \(t.title)") { await phone.stop(t.itemId, done: false) }
                Button { Task { await phone.stop(t.itemId, done: true) } } label: {
                    Label("Done", systemImage: "checkmark").font(.subheadline.weight(.semibold)).lineLimit(1)
                        .frame(maxWidth: .infinity, minHeight: 40)
                        .foregroundStyle(Look.onAccent)
                        .background(Look.accent, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
                }
                .buttonStyle(Pressable())
                .accessibilityLabel("Done: stop the timer on \(t.title) and mark it done")
                more(t)
            }
            .padding(.top, 6)
        }
        .padding(12)
        .padding(.top, 2)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Look.leaf)
        .overlay(alignment: .top) { Rectangle().fill(paint(t)).frame(height: 4) }
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(t.title)
        .accessibilityIdentifier("now.timer")
    }

    private func row(_ t: Timed, today: String) -> some View {
        HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                kindLine(t.preset, due: t.due, area: t.area, today: today, short: true)
                Text(t.title).font(Look.head(.headline)).lineLimit(1)
                Text(doneOf(t)).font(Look.printed(.caption)).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer(minLength: 4)
            small("pause.fill", said: "Pause the timer on \(t.title)") { await phone.stop(t.itemId, done: false) }
            small("checkmark", said: "Done: stop the timer on \(t.title) and mark it done", filled: true) {
                await phone.stop(t.itemId, done: true)
            }
            more(t)
        }
        .padding(.vertical, 10).padding(.leading, 14).padding(.trailing, 10)
        .frame(maxHeight: .infinity)
        .background(Look.leaf)
        .overlay(alignment: .leading) { Rectangle().fill(paint(t)).frame(width: 4) }
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(t.title)
        .accessibilityIdentifier("now.timer")
    }

    /// One timer's More, as each of the Mac's timer cards has it: when you really started, when you really stopped.
    private func more(_ t: Timed) -> some View {
        Menu {
            Button("Wrong start time?", systemImage: "clock.arrow.circlepath") { fixing = TimeFix.Ask(kind: .start, timed: t) }
            Button("Forgot to stop?", systemImage: "stop.circle") { fixing = TimeFix.Ask(kind: .stop, timed: t) }
        } label: {
            Image(systemName: "ellipsis").font(.system(size: 15, weight: .semibold)).foregroundStyle(Look.accent)
                .frame(width: 34, height: 40)
                .background(Look.accent.opacity(0.13), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
        }
        .accessibilityLabel("More: \(t.title)")
    }

    // MARK: - not timing: a planned block or an event on now, or free time

    @ViewBuilder
    private func notTiming(_ state: Day.Now, now: String, today: String) -> some View {
        switch state {
        case .on(let block):
            let gone = max(0, Words.minutes(from: block.start, to: now) ?? 0)
            let left = max(0, Words.minutes(from: now, to: block.end) ?? 0)
            let line = Day.line(s, state, at: now)
            head("Now", since: s.words.span(block.start, block.end), share: line.share)
            Text(block.title).font(Look.head(.title)).fixedSize(horizontal: false, vertical: true)
                .padding(.top, 12).accessibilityIdentifier("now.sheet.title")
            if let todo = s.todos.first(where: { $0.id == block.itemId }) {
                kindLine(todo.preset, due: todo.due, area: todo.area, today: today).padding(.top, 4)
            }
            let reach = max(15, (Words.minutes(from: block.start, to: block.end) ?? 60) / 8)
            SliceView(slice: DaySlice(from: Words.shifted(block.start, by: -reach), to: Words.shifted(block.end, by: reach)),
                      now: now, words: s.words, lanes: [planned(block, now: now, gone: gone, left: left)], height: 300)
                .padding(.top, 16)
            then(s.nextAfter(now, besides: []), today: today)  // the same task's next too, as the Mac's (24 Dec, the audit)
            if !line.words.isEmpty { Text(line.words).font(.body).padding(.top, 12).padding(.horizontal, 4) }
            if block.isWork {
                wide(WideAction(label: "Start", icon: "play.fill", said: "Start the timer", filled: true) {
                         await phone.start(block.itemId, block.title)
                     },
                     WideAction(label: "Done", icon: "checkmark", said: "Mark it done") { await phone.done(block.itemId) })
            }
        case .timing(let itemId, let title, _, _):  // a timer the snapshot gives no start: what it is, and its two buttons
            head("Timing", since: nil, share: 0)
            Text(title).font(Look.head(.title)).padding(.top, 12).accessibilityIdentifier("now.sheet.title")
            wide(WideAction(label: "Pause", icon: "pause.fill", said: "Pause the timer") { await phone.stop(itemId, done: false) },
                 WideAction(label: "Done", icon: "checkmark", said: "Stop the timer and mark it done", filled: true) {
                     await phone.stop(itemId, done: true)
                 })
        case .free(let next):
            head("Free", since: next.map { "until \(s.words.startWhen($0.start, today: today))" }, share: 0)
            Text(next.map { "Next: \($0.title)" } ?? "Nothing needs this time. It's yours.")
                .font(Look.head(.title)).fixedSize(horizontal: false, vertical: true)
                .padding(.top, 12).accessibilityIdentifier("now.sheet.title")
            if let next, let free = Words.minutes(from: now, to: next.start), free > 0, free <= 180 {
                let end = min(Words.shifted(next.start, by: 30), next.end)
                SliceView(slice: DaySlice(from: Words.shifted(now, by: -max(15, free / 4)), to: Words.shifted(end, by: 4)),
                          now: now, words: s.words, lanes: [upNext(next, until: end, free: free)], height: 260)
                    .padding(.top, 16)
            }
        }
    }

    /// A block on now as a lane: the part gone fainter, how long has gone over the now line and what's left under it.
    private func planned(_ block: Snapshot.Block, now: String, gone: Int, left: Int) -> SliceView.Lane {
        var lane = SliceView.Lane(id: block.itemId, paint: Paint.of(block, in: s), from: block.start, to: block.end, big: true)
        lane.name = block.title
        lane.sub = s.words.span(block.start, block.end)
        lane.faintUntil = now
        lane.up = Words.dur(gone)
        lane.upWord = "gone"
        lane.down = Words.dur(left)
        lane.downWord = "left"
        return lane
    }

    /// What's next, free time dotted down to it, how long you're free under the now line.
    private func upNext(_ next: Snapshot.Block, until end: String, free: Int) -> SliceView.Lane {
        var lane = SliceView.Lane(id: next.itemId, paint: Paint.of(next, in: s), from: next.start, to: end, big: true)
        lane.name = next.title
        lane.sub = s.words.span(next.start, next.end)
        lane.down = Words.dur(free)
        lane.downWord = "free"
        lane.free = true
        return lane
    }

    // MARK: - parts

    /// The sheet's first line: a small ring (how much is done) beside what's on, and the calendar button at its end.
    private func head(_ state: String, since: String?, share: Double, titled: Bool = false) -> some View {
        HStack(spacing: 9) {
            ZStack {
                Circle().stroke(Look.accent.opacity(0.22), lineWidth: 3)
                Circle().trim(from: 0, to: share).stroke(Look.accent, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                if state.hasPrefix("Timing") { Circle().fill(Look.accent).frame(width: 6, height: 6) }
            }
            .frame(width: 22, height: 22)
            .accessibilityHidden(true)
            Text(state).font(.subheadline.weight(.semibold)).foregroundStyle(Look.accent)
                .accessibilityIdentifier(titled ? "now.sheet.title" : "now.sheet.state")
            if let since { Text(since).font(Look.printed(.footnote)).foregroundStyle(.secondary).lineLimit(1) }
            Spacer(minLength: 8)
            Button { showDay() } label: {
                Image(systemName: "calendar").font(.system(size: 16, weight: .medium)).foregroundStyle(Look.accent)
                    .frame(width: 40, height: 40).background(Look.leaf, in: Circle())
            }
            .buttonStyle(Pressable())
            .accessibilityLabel("Show on the calendar")
        }
    }

    /// Its kind in its paint, and when it's due: "Assignment · due Wed 11pm"; short, the day alone ("due Wed").
    private func kindLine(_ preset: String?, due: String?, area: String?, today: String, short: Bool = false) -> some View {
        let when = due.map { "due " + (short ? s.words.dueDay($0, today: today) : s.words.when($0, today: today)) }
        return HStack(spacing: 6) {
            Circle().fill(Paint.color(s.shade(area: area, preset: preset))).frame(width: 8, height: 8)
            Text([preset, when].compactMap { $0 }.joined(separator: " · "))
                .font(short ? .caption : .subheadline).foregroundStyle(.secondary).lineLimit(1)
        }
    }

    @ViewBuilder
    private func then(_ next: Snapshot.Block?, today: String) -> some View {
        if let next {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("then").foregroundStyle(.secondary)
                Text(next.title).foregroundStyle(Look.ink).lineLimit(1)
                Text(s.words.startWhen(next.start, today: today)).font(Look.printed(.subheadline)).foregroundStyle(.secondary)
                    .fixedSize()
            }
            .font(.subheadline)
            .padding(.top, 12).padding(.horizontal, 4)
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("now.then")
        }
    }

    /// "54m of 1h 30m done · 36m left", in the Mac Now bar's words for how much of it is done.
    private func totals(_ t: Timed) -> String {
        guard let length = t.lengthMin else { return "\(Words.dur(t.doneMin)) done · no set length" }
        let base = "\(Words.dur(t.doneMin)) of \(Words.dur(length)) done"
        return t.overMin > 0 ? "\(base) · \(Words.dur(t.overMin)) over" : "\(base) · \(Words.dur(t.leftMin ?? 0)) left"
    }

    private func doneOf(_ t: Timed) -> String {
        t.lengthMin.map { "\(Words.dur(t.doneMin)) of \(Words.dur($0)) done" } ?? "\(Words.dur(t.doneMin)) done"
    }

    private func share(_ t: Timed) -> Double {
        t.lengthMin.map { min(1, Double(t.doneMin) / Double(max(1, $0))) } ?? 0
    }

    private func paint(_ t: Timed) -> Color { Paint.color(s.shade(area: t.area, preset: t.preset)) }

    private func showDay() {
        place.tab = .calendar
        place.day = nil  // today, as the calendar keeps it (Day.keeping)
        dismiss()
    }

    /// Two wide buttons at the thumb, side by side: the one you came for (Done; Start, before you've started) filled.
    private func wide(_ first: WideAction, _ second: WideAction) -> some View {
        HStack(spacing: 12) { first; second }.padding(.top, 16)
    }

    private func small(_ icon: String, said: String, filled: Bool = false, _ action: @escaping () async -> Void) -> some View {
        Button { Task { await action() } } label: {
            Image(systemName: icon).font(.system(size: 15, weight: .semibold))
                .foregroundStyle(filled ? Look.onAccent : Look.accent)
                .frame(width: filled ? 46 : 38, height: 40)
                .background(filled ? Look.accent : Look.accent.opacity(0.13), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
        }
        .buttonStyle(Pressable())
        .accessibilityLabel(said)
    }
}

/// A wide button, as the timer sheet's Pause and Done: the one you came for filled, the other tinted.
struct WideAction: View {
    let label: String
    let icon: String
    let said: String
    var filled = false
    var id: String? = nil  // the sheet's own (the Now bar under it says the same words)
    let action: () async -> Void

    var body: some View {
        Button { Task { await action() } } label: {
            Label(label, systemImage: icon)
                .font(.body.weight(.semibold))
                .frame(maxWidth: .infinity, minHeight: 54)
                .foregroundStyle(filled ? Look.onAccent : Look.accent)
                .background(filled ? Look.accent : Look.accent.opacity(0.13), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                .contentShape(Rectangle())
        }
        .buttonStyle(Pressable())
        .accessibilityLabel(said)
        .accessibilityIdentifier(id ?? "")
    }
}

/// The slice of your day the sheet draws, as the Calendar tab draws a day: the ruler's times, each lane's block in its
/// paint, the red now line with the time; above the line what's been timed (or has gone), under it what's left.
struct SliceView: View {
    struct Lane: Identifiable {
        let id: Int
        let paint: Color
        let from: String  // the block's start
        let to: String  // its end: now, for a sitting
        let big: Bool  // one lane: the time at 32 points
        var name: String? = nil  // the block's name, where there's room (one lane)
        var sub: String? = nil  // its times
        var ghostTo: String? = nil  // what's left, dashed, to when it'd be done
        var faintUntil: String? = nil  // a planned block: the part already gone, fainter
        var up: String? = nil  // the time over the now line ("39:47"), and its word ("timed")
        var upWord: String? = nil
        var down: String? = nil  // under it ("36m"), and its word ("left", "over", "free")
        var downWord: String? = nil
        var lengthAt: String? = nil  // past its length: where it ran out, ruled across the block; the time stands on it
        var over: String? = nil  // "12m over", in the band from there to now (under now when the band is too thin)
        var free = false  // free time up to the block: dotted
    }

    let slice: DaySlice
    let now: String
    let words: Words
    let lanes: [Lane]
    let height: CGFloat

    private let ruler: CGFloat = 62
    private let edge: CGFloat = 12
    private let gap: CGFloat = 6

    /// Where a time falls, top to foot, inside a little margin.
    private func y(_ local: String) -> CGFloat { 14 + CGFloat(slice.share(local)) * (height - 28) }

    var body: some View {
        GeometryReader { box in
            let width = box.size.width
            let yNow = y(now)
            let laneWidth = (width - ruler - edge - gap * CGFloat(lanes.count - 1)) / CGFloat(max(1, lanes.count))
            ZStack(alignment: .topLeading) {
                ForEach(slice.marks, id: \.self) { mark in
                    Rectangle().fill(Look.ink.opacity(0.08)).frame(width: width - ruler - edge + 6, height: 1)
                        .offset(x: ruler - 6, y: y(mark))
                    if slice.hours.contains(mark) && abs(y(mark) - yNow) >= 15 {
                        Text(words.clockTime(mark)).font(Look.printed(.caption2)).foregroundStyle(.secondary)
                            .lineLimit(1).minimumScaleFactor(0.25).frame(width: 40, alignment: .leading)
                            .offset(x: 12, y: y(mark) - 7)
                    }
                }
                ForEach(Array(lanes.enumerated()), id: \.element.id) { index, lane in
                    laneView(lane, yNow: yNow, width: laneWidth)
                        .offset(x: ruler + CGFloat(index) * (laneWidth + gap))
                }
                Rectangle().fill(Look.now).frame(width: width - ruler - edge + 8, height: 2).offset(x: ruler - 8, y: yNow - 1)
                Circle().fill(Look.now).frame(width: 8, height: 8).offset(x: ruler - 10, y: yNow - 4)
                // up to the dot, never over it, at any text size (23 Dec, the audit: "12:45pm" ran over it)
                Text(words.clockTime(now)).font(Look.printed(.caption2, .semibold)).foregroundStyle(Look.now)
                    .lineLimit(1).minimumScaleFactor(0.25).frame(width: 48, alignment: .trailing)
                    .offset(x: 3, y: yNow - 7)
            }
        }
        .frame(height: height)
        .background(Look.leaf, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("now.slice")
    }

    @ViewBuilder
    private func laneView(_ lane: Lane, yNow: CGFloat, width: CGFloat) -> some View {
        let top = y(lane.from)
        let bottom = y(lane.to)
        let upHeight: CGFloat = lane.big ? 38 : 18
        ZStack(alignment: .topLeading) {
            if lane.free {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .strokeBorder(Look.ink.opacity(0.16), style: StrokeStyle(lineWidth: 1.5, dash: [2, 4]))
                    .frame(width: width, height: max(0, top - yNow - 6)).offset(y: yNow + 3)
            }
            block(lane, top: top, bottom: bottom, yNow: yNow, width: width,
                  room: (lane.lengthAt.map { min(y($0), bottom) } ?? bottom) - top - upHeight - 12)
            if let ghost = lane.ghostTo {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .strokeBorder(lane.paint.opacity(0.85), style: StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                    .frame(width: width, height: max(0, y(ghost) - yNow - 3)).offset(y: yNow + 3)
            }
            let stands = lane.lengthAt.map { min(y($0), yNow) } ?? yNow  // the line the time stands on
            if let up = lane.up {
                figure(up, lane.upWord, size: lane.big ? 32 : 15)
                    .frame(width: width - 12, height: upHeight, alignment: .bottomLeading)
                    .offset(x: 10, y: stands - 6 - upHeight)
                    .accessibilityIdentifier("now.timed")
            }
            if let over = lane.over {
                let band = yNow - stands
                Text(over).font(Look.printed(lane.big ? .footnote : .caption2, .semibold)).foregroundStyle(Look.ink)
                    .lineLimit(1).minimumScaleFactor(0.7)
                    .frame(width: width - 12, alignment: .leading)
                    .offset(x: 10, y: band >= 22 ? stands + band / 2 - 8 : yNow + 8)
                    .accessibilityIdentifier("now.over")
            }
            if let down = lane.down {
                figure(down, lane.downWord, size: lane.big ? 20 : 15)
                    .frame(width: width - 12, alignment: .leading)
                    .offset(x: 10, y: yNow + 8)
                    .accessibilityIdentifier("now.left")
            }
        }
        .frame(width: width, alignment: .topLeading)
    }

    /// The block: its paint, a stripe at its edge, its name where there's room (`room`: what's left of it over the time).
    private func block(_ lane: Lane, top: CGFloat, bottom: CGFloat, yNow: CGFloat, width: CGFloat, room: CGFloat) -> some View {
        let tall = max(2, bottom - top)
        let faint = lane.faintUntil.map { _ in min(tall, max(0, yNow - top)) } ?? 0
        let cut = lane.lengthAt.map { min(tall, max(0, y($0) - top)) }
        return ZStack(alignment: .topLeading) {
            Rectangle().fill(lane.paint.opacity(0.17))
            if faint > 0 { Rectangle().fill(Look.leaf.opacity(0.5)).frame(height: faint) }
            if let cut {  // past its length: deeper, under a rule where it ran out
                Rectangle().fill(lane.paint.opacity(0.22)).frame(height: max(0, tall - cut)).offset(y: cut)
                Rectangle().fill(Look.ink.opacity(0.7)).frame(height: 1).offset(y: cut)
            }
            Rectangle().fill(lane.paint).frame(width: 4)
            VStack(alignment: .leading, spacing: 1) {
                if let name = lane.name, room >= 34 {
                    Text(name).font(.footnote.weight(.semibold)).foregroundStyle(Look.ink).lineLimit(1)
                }
                if let sub = lane.sub, room >= (lane.name == nil ? 16 : 34) {
                    Text(sub).font(Look.printed(.caption2)).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            .padding(.leading, 11).padding(.top, 7).padding(.trailing, 4)
        }
        .frame(width: width, height: tall, alignment: .topLeading)
        .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
        .offset(y: top)
    }

    /// A length on the slice, in ink: its paint is the block's (24 Dec, the audit: what's left, in yellow, read at 2.6 to 1).
    private func figure(_ value: String, _ word: String?, size: CGFloat) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 5) {
            Text(value).font(.system(size: size, weight: .semibold, design: .monospaced)).monospacedDigit()
                .foregroundStyle(Look.ink).tracking(size > 30 ? -0.6 : 0)
            if let word { Text(word).font(Look.printed(.caption)).foregroundStyle(.secondary) }
        }
        .lineLimit(1)
        .minimumScaleFactor(0.6)
    }
}

/// When you really started, or really stopped, what's being timed (the Mac Now bar's "Wrong start time?" and "Forgot
/// to stop?"): a time to pick, then Save, or Stop then and Done then.
struct TimeFix: View {
    struct Ask: Identifiable {
        enum Kind { case start, stop }
        let kind: Kind
        let timed: Timed
        var id: String { "\(kind)-\(timed.itemId)" }
    }

    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    let ask: Ask
    let s: Snapshot
    @State private var picked = Date()

    var body: some View {
        let now = Words.localNow(s.timezone, at: Clock.now())
        // the wheel has hours and minutes alone, in the plan's zone as every time here: the last such time gone by, or, for
        // when you stopped, the first after you started
        let time = Words.localNow(s.timezone, at: picked)
        let at = ask.kind == .start ? Words.lately(time, now: now) : Words.stopped(time, started: ask.timed.started)
        let said = s.words.pickedWords(at, started: ask.timed.started, stopping: ask.kind == .stop, now: now)
        VStack(alignment: .leading, spacing: 12) {
            Text(ask.kind == .start ? "When did you start?" : "When did you stop?").font(Look.head(.title3))
                .accessibilityIdentifier("fix.title")
            Text(ask.timed.title).font(.subheadline).foregroundStyle(.secondary)
            DatePicker(ask.kind == .start ? "Started at" : "Stopped at", selection: $picked, displayedComponents: [.hourAndMinute])
                .datePickerStyle(.wheel)
                .labelsHidden()
                .frame(maxWidth: .infinity)
                .environment(\.timeZone, TimeZone(identifier: s.timezone) ?? .current)
            if let note = said.words {
                Text(note).font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity).accessibilityIdentifier("fix.note")
            }
            HStack(spacing: 10) {
                if ask.kind == .start {
                    WideAction(label: "Save", icon: "checkmark", said: "Save: started then", filled: true) {
                        dismiss()  // at once, then it's sent (23 Dec, the audit: it stayed up until iCloud had it)
                        await phone.startedAt(ask.timed.itemId, at: at)
                    }
                } else {
                    WideAction(label: "Stop then", icon: "pause.fill", said: "Stop then") {
                        dismiss()
                        await phone.stop(ask.timed.itemId, done: false, at: at)
                    }
                    WideAction(label: "Done then", icon: "checkmark", said: "Done then", filled: true) {
                        dismiss()
                        await phone.stop(ask.timed.itemId, done: true, at: at)
                    }
                }
            }
            .disabled(!said.ok)
            .opacity(said.ok ? 1 : 0.4)
            Button("Cancel") { dismiss() }.frame(maxWidth: .infinity).padding(.top, 2)
        }
        .padding(22)
        .presentationDetents([.medium])
        .presentationBackground(Look.desk)
        .onAppear { picked = ask.kind == .start ? Words.date(ask.timed.started, in: s.timezone) ?? Clock.now() : Clock.now() }
    }
}
