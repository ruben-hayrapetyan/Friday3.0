import SwiftUI

/// The calendar, as Apple's Calendar has it: the month over a week of days, the chosen day's hours below with a red
/// line at now, each block in its kind's paint. Friday's own: the week is the seven days your Mac planned from today;
/// work wears a ring to tick it done (as Amie puts tasks on a calendar), so it never looks like an event; and a list
/// of the whole week a tap away, as Calendar's list view.
struct CalendarView: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @EnvironmentObject var store: ShowStore
    let s: Snapshot
    @AppStorage("friday.calendarView") private var mode = "Day"  // Day, 2 days, Month or List, as Calendar keeps its view
    @State private var opened: Snapshot.Block?
    @State private var choosing = false

    static let modes = ["Day", "2 days", "Month", "List"]

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 30)) { context in
                let now = Words.localNow(s.timezone, at: Clock.now(context.date))
                let today = s.words.planningDay(now)
                let chosen = place.day ?? today
                let listed = mode == "List"
                let days = mode == "2 days" ? [chosen] + [Words.adding(1, to: chosen)].compactMap { $0 } : [chosen]
                VStack(spacing: 0) {
                    Banners(s: s, now: now)
                    if mode == "Month" {
                        MonthView(s: s, chosen: chosen, today: today, now: now, showing: store.showing, opened: $opened,
                                  open: { day in place.day = day; mode = "Day" }) { place.day = $0 }
                    } else {
                    WeekStrip(days: listed ? Day.weekOf(today, today: today) : Day.weekOf(chosen, today: today), today: today,
                              chosen: listed ? nil : chosen) {
                        place.day = $0
                        if listed { mode = "Day" }  // a day tapped in the list: that day's hours
                    }
                    .contentShape(Rectangle())
                    .gesture(DragGesture(minimumDistance: 30).onEnded { drag in  // swipe the strip: a week on or back
                        guard !listed, abs(drag.translation.width) > abs(drag.translation.height) else { return }
                        Day.stepped(chosen, by: drag.translation.width < 0 ? 7 : -7, today: today).map { place.day = $0 }
                    })
                    Text(listed ? "This week" : days.map(Words.longDay).joined(separator: " and "))
                        .font(Look.head(.footnote)).foregroundStyle(.secondary)
                        .padding(.bottom, 8)
                        .accessibilityIdentifier("calendar.day")
                    if !listed { AllDayRow(events: days.flatMap { s.allDay($0, showing: store.showing) }) }
                    if listed {
                        Agenda(s: s, today: today, now: now, showing: store.showing, opened: $opened)
                    } else {
                        DayTimeline(s: s, days: days, now: now, showing: store.showing, opened: $opened)
                            .id(chosen)
                            .simultaneousGesture(DragGesture(minimumDistance: 30).onEnded { drag in  // swipe to the next or day before
                                guard abs(drag.translation.width) > abs(drag.translation.height) else { return }
                                // a day on or back, to a year ahead (11 Dec: the week was as far as a swipe went)
                                Day.stepped(chosen, by: drag.translation.width < 0 ? 1 : -1, today: today).map { place.day = $0 }
                            })
                    }
                    }
                }
                .background(Look.desk)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .principal) {  // the month, beside Friday's ring (the month view heads its own)
                        HStack(spacing: 7) {
                            if mode != "Month" {
                                FridayRing(size: 11)
                                Text(Words.monthTitle(chosen, today: today)).font(Look.head(.headline))
                            }
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("calendar.month")
                    }
                    ToolbarItemGroup(placement: .topBarLeading) {
                        Button { choosing = true } label: { Image(systemName: "eye") }
                            .accessibilityLabel("Show")
                        if chosen != today || listed {
                            Button("Today") {
                                place.day = today
                                if listed { mode = "Day" }
                            }
                        }
                    }
                    ToolbarItemGroup(placement: .topBarTrailing) {
                        Menu {  // as Calendar switches its view: a day, two, the month with the day's list, or a list
                            Picker("View", selection: $mode) {
                                ForEach(Self.modes, id: \.self) { m in Label(m, systemImage: Self.icons[m] ?? "calendar").tag(m) }
                            }
                        } label: {
                            Image(systemName: Self.icons[mode] ?? "calendar")
                        }
                        .accessibilityLabel("View")
                        .accessibilityValue(mode)
                        Button { place.adding = .event(day: chosen) } label: { Image(systemName: "plus") }
                            .accessibilityLabel("New event")
                    }
                }
                .sheet(isPresented: $choosing) { ShowSheet(s: s).presentationDetents([.medium, .large]) }
                .sheet(item: $opened) { block in
                    BlockDetail(block: block, s: s, now: now).presentationDetents([.medium, .large])
                }
            }
        }
    }
}

extension CalendarView {
    static let icons = ["Day": "calendar.day.timeline.left", "2 days": "rectangle.split.2x1", "Month": "calendar",
                        "List": "list.bullet"]
}

/// Seven days, letters over numbers: today's number in a red circle when it's the one shown (red is kept for now),
/// another day shown in a dark one.
struct WeekStrip: View {
    let days: [String]
    let today: String
    let chosen: String?  // none while the week shows as a list
    let choose: (String) -> Void

    var body: some View {
        HStack(spacing: 0) {
            ForEach(days, id: \.self) { day in
                let isToday = day == today, isChosen = day == chosen
                Button { choose(day) } label: {
                    VStack(spacing: 6) {
                        Text(String(Words.weekday(day).prefix(1)))
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(.secondary)
                        Text("\(Words.ymd(day)?.day ?? 0)")
                            .font(.system(size: 19, weight: isChosen ? .semibold : .regular))
                            .monospacedDigit()
                            .foregroundStyle(isChosen ? Look.leaf : isToday ? Look.now : Look.ink)
                            .frame(width: 34, height: 34)
                            .background(Circle().fill(isChosen ? (isToday ? Look.now : Look.ink) : .clear))
                    }
                    .frame(maxWidth: .infinity)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Words.longDay(day) + (isToday ? ", today" : ""))
                .accessibilityAddTraits(isChosen ? .isSelected : [])
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 8)
    }
}

/// A day's hours from your day start, as Calendar's day view: hour lines, the blocks, the red line at now.
struct DayTimeline: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    let days: [String]  // one, or two side by side (2 days)
    let now: String
    let showing: Showing
    @Binding var opened: Snapshot.Block?

    static let hour: CGFloat = 60  // points an hour
    static let gutter: CGFloat = 58

    var body: some View {
        let start = Words.hourMinute(s.dayStart).0
        let columns = days.map { d in Day.layout(s.day(d, showing: showing, now: now), on: d, dayStart: s.dayStart) }
        let placed = columns.flatMap { $0 }
        let nowAt = days.lazy.compactMap { Day.minutes(now, on: $0, dayStart: self.s.dayStart) }
            .first { (0..<1440).contains($0) }
        ScrollViewReader { reader in
            ScrollView {
                ZStack(alignment: .topLeading) {
                    VStack(spacing: 0) {  // the hours, as markers to scroll to
                        ForEach(0..<24, id: \.self) { h in
                            HourLine(label: s.words.clockTime(String(format: "%02d:00", (start + h) % 24)),
                                     hideLabel: nowAt.map { abs($0 - h * 60) < 14 } ?? false)
                                .frame(height: Self.hour, alignment: .top)
                                .id(h)
                        }
                    }
                    GeometryReader { geo in
                        let dayWidth = (geo.size.width - Self.gutter - 6) / CGFloat(max(days.count, 1))
                        ForEach(Array(columns.enumerated()), id: \.offset) { index, column in
                            if index > 0 {  // the line between two days
                                Rectangle().fill(Color(.separator)).frame(width: 0.5, height: Self.hour * 24)
                                    .offset(x: Self.gutter + CGFloat(index) * dayWidth - 1)
                            }
                            ForEach(column) { p in
                                let w = dayWidth / CGFloat(p.columns)
                                let wide = max(w * CGFloat(p.span) - 2, 10)  // over the columns free beside it
                                BlockTile(block: p.block, s: s, past: p.block.end <= now && p.block.look != "running"
                                              && p.block.look != "eating", height: CGFloat(p.length) * Self.hour / 60,
                                          width: wide)
                                    .frame(width: wide, height: max(CGFloat(p.length) * Self.hour / 60 - 2, 18))
                                    .offset(x: Self.gutter + CGFloat(index) * dayWidth + CGFloat(p.column) * w,
                                            y: CGFloat(p.top) * Self.hour / 60 + 1)
                                    .onTapGesture { opened = p.block }
                            }
                        }
                        if let at = nowAt {
                            NowLine(label: s.words.clockTime(now))
                                .offset(y: CGFloat(at) * Self.hour / 60 - 6)
                        }
                    }
                }
                .frame(height: Self.hour * 24 + 12)
                .padding(.top, 8)
                if placed.isEmpty {
                    Text(Lists.empty(days.last ?? s.today, today: s.today)).foregroundStyle(.secondary).padding()
                }
            }
            .background(Look.leaf, in: UnevenRoundedRectangle(topLeadingRadius: 18, topTrailingRadius: 18))  // the day: a leaf
            .onAppear {
                let first = nowAt ?? placed.first?.top ?? 5 * 60
                reader.scrollTo(max(0, first / 60 - 1), anchor: .top)
            }
        }
    }
}

struct HourLine: View {
    let label: String
    var hideLabel = false

    var body: some View {
        HStack(alignment: .top, spacing: 6) {
            Text(label)
                .font(Look.printed(.caption2))
                .foregroundStyle(.secondary)
                .frame(width: DayTimeline.gutter - 10, alignment: .trailing)
                .offset(y: -7)
                .opacity(hideLabel ? 0 : 1)
            Rectangle().fill(Color(.separator)).frame(height: 0.5)
        }
    }
}

/// Now, as Calendar marks it: a red line across the day with the time in the hours' column.
struct NowLine: View {
    let label: String

    var body: some View {
        HStack(spacing: 0) {
            Text(label)
                .font(Look.printed(.caption2, .semibold))
                .foregroundStyle(Look.now)
                .frame(width: DayTimeline.gutter - 10, alignment: .trailing)
                .padding(.trailing, 2)
            Circle().fill(Look.now).frame(width: 8, height: 8)
            Rectangle().fill(Look.now).frame(height: 1.5)
        }
        .frame(height: 12)
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Now, \(label)")
        .accessibilityIdentifier("now.line")
    }
}

/// A block as Calendar draws an event: its paint, softly filled, a stronger edge; the words in ink, readable on any
/// paint. Work has a ring at its corner: tap it and it's done.
struct BlockTile: View {
    @EnvironmentObject var phone: Phone
    @Environment(\.colorScheme) var scheme
    let block: Snapshot.Block
    let s: Snapshot
    var past = false
    var height: CGFloat = 60
    var width: CGFloat = 200

    /// What you're timing or eating now: drawn in Friday's ink, as the Mac's Plan page draws a running timer.
    private var live: Bool { block.look == "running" || block.look == "eating" }

    var body: some View {
        let paint = live ? Look.accent : Paint.of(block, in: s)
        HStack(alignment: .top, spacing: 0) {
            Rectangle().fill(paint).frame(width: 3)
            VStack(alignment: .leading, spacing: 1) {
                HStack(spacing: 3) {
                    if block.look == "sitting" { Image(systemName: "timer").font(.system(size: 10)) }  // as the Mac's
                    if live { Circle().fill(paint).frame(width: 6, height: 6) }
                    // the title takes the lines the tile has, the line under it one (11 Dec: "squished")
                    Text(block.title)
                        .font(.system(size: height < 30 || width < 84 ? 11.5 : 13, weight: .semibold))
                        .lineLimit(height < 44 ? 1 : max(2, Int((height - 26) / 16)))
                        .minimumScaleFactor(width < 84 ? 0.85 : 1)
                }
                .layoutPriority(1)
                if height >= 44 { second }
            }
            .padding(.horizontal, 5)
            .padding(.vertical, height < 30 ? 1 : 4)
            Spacer(minLength: 0)
            if block.isWork && !past && block.look == nil && width >= 96 {  // a narrow tile's is on its card
                Button { Task { await phone.done(block.itemId) } } label: {
                    Image(systemName: "circle").font(.system(size: 15)).foregroundStyle(paint)
                }
                .buttonStyle(.plain)
                .padding(4)
                .accessibilityLabel("Mark \(block.title) done")
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(paint.opacity(live ? 0.16 : scheme == .dark ? 0.3 : 0.18), in: RoundedRectangle(cornerRadius: 5, style: .continuous))
        .overlay { if live { RoundedRectangle(cornerRadius: 5, style: .continuous).strokeBorder(paint.opacity(0.55)) } }
        .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
        .opacity(past ? 0.55 : block.itemId < 0 && block.look == nil ? 0.7 : 1)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(said)
        .accessibilityIdentifier(block.look.map { "block.\($0)" } ?? "block")
    }

    /// The line under the title: its times; a sitting's with its length, as the Mac's; a timer counting up. One line
    /// always: where the whole doesn't fit, its shorter form ("1:05:32" for "Timing · 1:05:32", the start for 1–4pm).
    @ViewBuilder private var second: some View {
        Group {
            if block.look == "running", let since = Words.date(block.start, in: s.timezone) {
                TimelineView(.periodic(from: .now, by: 1)) { context in  // by the app's clock (a test's is shifted)
                    let clock = Words.hms(Clock.now(context.date).timeIntervalSince(since))
                    fitted(["Timing · " + clock, clock])
                }
            } else if block.look == "sitting" {
                let length = Words.dur(Words.minutes(from: block.start, to: block.end) ?? 0)
                fitted(["\(s.words.span(block.start, block.end)) · \(length)", length])
            } else if block.look == "eating" {
                fitted(["Eating since \(s.words.clockTime(block.start))", "since \(s.words.clockTime(block.start))"])
            } else if block.itemId < 0 {
                fitted(["Sending to your Mac", "Sending"])
            } else {
                fitted([s.words.span(block.start, block.end), s.words.clockTime(block.start)])
            }
        }
        .font(.system(size: 11, design: .monospaced))
        .foregroundStyle(.secondary)
    }

    /// The first of `forms` that fits on one line, else nothing.
    private func fitted(_ forms: [String]) -> some View {
        ViewThatFits(in: .horizontal) {
            ForEach(forms, id: \.self) { Text($0).lineLimit(1).fixedSize() }
            Color.clear.frame(width: 0, height: 0)
        }
    }

    /// As the Mac's block says itself: "Timed Essay: 9–9:40am (40m)".
    private var said: String {
        let span = s.words.span(block.start, block.end)
        switch block.look {
        case "sitting": return "Timed \(block.title): \(span) (\(Words.dur(Words.minutes(from: block.start, to: block.end) ?? 0)))"
        case "running": return "Timing \(block.title) since \(s.words.clockTime(block.start))"
        case "eating": return "Eating \(block.title) since \(s.words.clockTime(block.start))"
        case "meal": return "Ate \(block.title): \(span)"
        default: return "\(span), \(block.title)"
        }
    }
}

/// A block opened, as Calendar's event details: what, when, its kind; for work, its due and what you can do with it.
struct BlockDetail: View {
    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    let block: Snapshot.Block
    let s: Snapshot
    let now: String
    @State private var asking = false  // a repeat's Delete: just this one, or from this one on
    @State private var choosingCalendar = false
    @State private var whereToo = false  // a calendar's own repeat: only in Friday, or on the calendar too

    var body: some View {
        let today = s.words.planningDay(now)
        let todo = s.todos.first { $0.id == block.itemId } ?? s.doneToday?.first { $0.id == block.itemId }
        let event = block.isFixed ? s.plan.fixed.first { $0.id == block.itemId } : nil
        let kind = Day.cardKind(of: block)
        let past = ["timed", "missed", "counted", "meal"].contains(kind)  // what happened: nothing to move or pin
        let flexible = !block.isFixed && kind != "meal"
        let timedNow = s.timer?.itemId == block.itemId || (s.alongside ?? []).contains { $0.itemId == block.itemId }
        let other = s.timer != nil && !timedNow ? (s.timer?.title ?? "what you're timing") : nil
        let worked = todo?.doneMin ?? 0
        let finished = todo?.status == "done"
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 8) {
                    // an event's paint as it is now (moved to another calendar: that one's), not as the card opened
                    Circle().fill(block.look == "running" ? Look.accent : event.map { Paint.color($0.paint ?? "graphite") } ?? Paint.of(block, in: s))
                        .frame(width: 8, height: 8)
                    Text(event.map { [$0.calendar ?? "Event"].joined() } ?? ([block.area ?? todo?.area, block.preset]
                        .compactMap { $0 }.joined(separator: ", ").nonEmpty ?? "No tag"))
                }
                .font(.footnote).foregroundStyle(.secondary)
                Text(block.title).font(.title2.weight(.bold)).accessibilityIdentifier("detail.title")  // what you wrote: sans
                Text("\(Words.longDay(s.words.planningDay(block.start))) · \(s.words.span(block.start, block.end))")
                    .font(Look.printed(.subheadline)).foregroundStyle(.secondary)
                if block.itemId < 0 {
                    Text("Sending to your Mac").font(.subheadline).foregroundStyle(.secondary)
                } else if let event, event.ahead == true {  // on your calendar, past Friday's weeks: as it is
                    aheadFacts(event)
                } else {
                    if let event, event.eventKind != "shove", Self.choosable(event) { EventChoice(event: event) }
                    if let event, event.eventKind != "shove" { calendarRow(event) }
                    if flexible && finished {
                        HStack {  // finished: nothing to start; it says so, and can be opened again
                            Label("Done" + (worked > 0 ? " · \(Words.dur(worked)) in all" : ""), systemImage: "checkmark.circle.fill")
                                .foregroundStyle(Look.accent)
                            Spacer()
                            Button("Open again") { Task { await phone.reopen(block.itemId) } }
                        }
                    } else if kind == "missed" {  // not done in its time, so planned again: did it after all?
                        HStack(spacing: 8) {
                            BigButton(icon: "checkmark", label: "I did it", note: "Counts it; comes off the new plan", primary: true) {
                                Task { await phone.settle(block, done: true) }
                            }
                            BigButton(icon: "play.fill", label: worked > 0 ? "Resume" : "Start", note: "Times it now") {
                                Task { await phone.start(block.itemId, block.title) }
                            }
                        }
                    } else if kind == "counted" {
                        Button("Didn’t do it? Plan it again") { Task { await phone.settle(block, done: false); dismiss() } }
                            .font(.footnote)
                    } else if flexible && !past {
                        // large and first: what you came to the block for. Three never share a row (11 Dec: "Along-
                        // side" broke in two): Switch takes the width, Alongside and Done share the row under it
                        let three = !timedNow && other != nil
                        let layout = three ? AnyLayout(VStackLayout(spacing: 8)) : AnyLayout(HStackLayout(spacing: 8))
                        layout {
                            if timedNow {
                                BigButton(icon: "pause.fill", label: "Pause", note: "Keeps the time for next time") {
                                    Task { await phone.stop(block.itemId, done: false) }
                                }
                            } else {
                                BigButton(icon: "play.fill", label: other != nil ? "Switch" : worked > 0 ? "Resume" : "Start",
                                          note: other != nil ? "Stops what's on" : worked > 0
                                              ? "\(Words.dur(worked)) done" + (todo?.remainingMin.map { " · \(Words.dur($0)) left" } ?? "")
                                              : "Times this sitting", primary: true) {
                                    Task { await phone.start(block.itemId, block.title) }
                                }
                                .accessibilityLabel(other != nil ? "Switch: time this instead" : "Start the timer")
                            }
                            HStack(spacing: 8) {
                                if three {  // two things at once: this one too, and what you're timing goes on
                                    BigButton(icon: "plus", label: "Alongside", note: "Both at once") {
                                        Task { await phone.startAlongside(block.itemId, block.title) }
                                    }
                                    .accessibilityHint("Times this too: \(other ?? "") keeps going")
                                }
                                BigButton(icon: "checkmark", label: "Done", note: "Ticks it off") {
                                    Task { timedNow ? await phone.stop(block.itemId, done: true) : await phone.done(block.itemId) }
                                }
                                .accessibilityLabel("Mark it done")
                            }
                        }
                    }
                    // what it is ("Planned · Friday decides"): said in gray, as a fact, not in the ink of what you tap
                    Text(Day.cardKinds[kind] ?? "").font(.footnote).foregroundStyle(.secondary)
                    if let todo, !block.isFixed, kind != "meal" { TodoFacts(todo: todo, s: s, today: today) }
                    actions(kind: kind, flexible: flexible, past: past, todo: todo, event: event)
                    if let series = event?.seriesId {
                        Button("Make this the last one") {
                            Task { await phone.seriesFrom(block, seriesId: series, endHere: true); dismiss() }
                        }
                        .font(.footnote)
                    }
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    /// An event on your calendar past Friday's weeks: where it is, and that Friday hasn't made it its own yet.
    @ViewBuilder private func aheadFacts(_ event: Snapshot.Event) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 6) {
            if let calendar = event.calendar {
                GridRow { Text("Calendar").foregroundStyle(.secondary); Text(calendar) }
            }
            if let place = event.location?.nonEmpty {
                GridRow { Text("Where").foregroundStyle(.secondary); Text(place) }
            }
        }
        .font(.footnote)
        Text("Not in Friday's plan yet: Friday plans around it from 12 weeks before.")
            .font(.footnote).foregroundStyle(.secondary)
    }

    /// Its calendar, as Calendar shows it in an event: tapped, the calendars to move it to; a calendar's own repeat (or
    /// one on a calendar Friday doesn't write to) says where it is, and is moved there.
    @ViewBuilder private func calendarRow(_ event: Snapshot.Event) -> some View {
        let current = s.calendarTargets?.first { $0.name == event.calendar }?.id ?? ""
        if s.movable(event) {
            Button { choosingCalendar = true } label: {
                HStack {
                    CalendarRow(s: s, current: current)
                    Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.tertiary)
                }
                .contentShape(Rectangle())  // the whole row: a plain button is otherwise dead between its words
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("calendar.row")
            .sheet(isPresented: $choosingCalendar) {
                NavigationStack {
                    CalendarPicker(s: s, current: current) { to in Task { await phone.moveCalendar(event, to: to) } }
                }
                .presentationDetents([.medium, .large])
            }
        } else if let name = event.calendar {
            HStack {
                Text("Calendar")
                Spacer()
                Text(name + (event.calendarRepeat == true ? " · its repeat moves there" : "")).foregroundStyle(.secondary)
            }
            .font(.subheadline)
        }
    }

    /// An event whose time you choose what to do with: not one you hid, filtered, or that holds a to-do's time alone.
    static func choosable(_ e: Snapshot.Event) -> Bool {
        e.leftOut == nil || ["skipped", "through", "free"].contains(e.leftOut ?? "")
    }

    /// The card's last row, as the Mac's: might not happen, pin or unlock, skip this one, delete (a repeat asks which).
    @ViewBuilder private func actions(kind: String, flexible: Bool, past: Bool, todo: Snapshot.Todo?, event: Snapshot.Event?) -> some View {
        let series = event?.seriesId ?? todo?.seriesId
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                if flexible && !past {
                    let loose = block.tentative == true || todo?.certainty == "tentative"
                    Button(loose ? "It will happen" : "Might not happen", systemImage: "cloud") {
                        Task { await phone.loosely(block.itemId, !loose) }
                    }
                    if kind == "locked" {
                        Button("Unlock", systemImage: "lock.open") { Task { await phone.pin(block, here: true) } }
                    } else {
                        Button(kind == "preferred" ? "Unpin" : "Pin here", systemImage: "pin") {
                            Task { await phone.pin(block, here: kind != "preferred") }
                        }
                    }
                }
            }
            .buttonStyle(.bordered)
            .font(.footnote)
            if !past && kind != "running" {
                if asking, let series {
                    if whereToo {
                        Text("Delete it from \(event?.calendar ?? "your calendar") too?").font(.footnote)
                        HStack {
                            Button("Only in Friday") { Task { await phone.seriesFrom(block, seriesId: series); dismiss() } }
                            Button("On your calendar too") {
                                Task { await phone.seriesFrom(block, seriesId: series, fromCalendar: true); dismiss() }
                            }
                        }
                    } else {
                        HStack {
                            Button("Just this one") { Task { await phone.skip(block); dismiss() } }
                            Button("From this one on") {
                                if event?.calendarRepeat == true && event?.savesToCalendar == true { whereToo = true } else {
                                    Task { await phone.seriesFrom(block, seriesId: series); dismiss() }
                                }
                            }
                        }
                    }
                } else {
                    HStack {
                        if todo?.seriesId != nil && !block.isFixed {
                            Button("Skip this one", systemImage: "forward.end") { Task { await phone.skip(block); dismiss() } }
                        }
                        Spacer()
                        Button("Delete", systemImage: "trash") {  // no red: kept for now and overdue
                            if series != nil { asking = true } else { Task { await phone.drop(block.itemId); dismiss() } }
                        }
                    }
                }
            }
        }
        .font(.footnote)
    }
}

/// What you came to the card for, large: its words and what it does, as the Mac's card's big buttons.
struct BigButton: View {
    let icon: String
    let label: String
    let note: String
    var primary = false
    let action: () -> Void

    var body: some View {
        let content = VStack(spacing: 3) {
            Label(label, systemImage: icon).font(.subheadline.weight(.semibold)).lineLimit(1).fixedSize()
            Text(note).font(.caption2).multilineTextAlignment(.center).opacity(0.8).lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 4)
        if primary {
            Button(action: action) { content }.buttonStyle(.borderedProminent)
        } else {
            Button(action: action) { content }.buttonStyle(.bordered)
        }
    }
}

/// What you'll do in an event's time, as the Mac's card asks it: go, and work keeps off it; work through it; or skip it.
struct EventChoice: View {
    @EnvironmentObject var phone: Phone
    let event: Snapshot.Event

    var body: some View {
        let optional = event.optional == true
        let now: String? = event.leftOut == "skipped" ? "skip"
            : ["through", "free"].contains(event.leftOut ?? "") || event.holds != nil ? "through"
            : optional && event.going != true ? nil : "going"
        VStack(alignment: .leading, spacing: 6) {
            choice("going", "I'm going", event.givesWayTo != nil && now != "going" ? "Go anyway: work keeps off it" : "Work keeps off its time", now)
            choice("through", "Work through it", "You're there, and Friday plans work in its time", now)
            choice("skip", "Skip it", "You're not going: crossed out, its time free", now)
            if now == nil {
                Text(event.givesWayTo.map { "Friday would skip it: \($0) needs the time." } ?? "Optional: Friday uses its time only if work needs it.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("What you'll do in its time")
    }

    private func choice(_ id: String, _ label: String, _ note: String, _ now: String?) -> some View {
        Button { if now != id { Task { await phone.choose(event, id) } } } label: {
            HStack {
                Image(systemName: now == id ? "largecircle.fill.circle" : "circle").foregroundStyle(Look.accent)
                VStack(alignment: .leading, spacing: 1) {
                    Text(label).font(.subheadline.weight(.semibold)).foregroundStyle(Look.ink)
                    Text(note).font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .padding(10)
            .background(Look.leaf, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(now == id ? .isSelected : [])
    }
}

extension String {
    var nonEmpty: String? { isEmpty ? nil : self }
}

/// The week as a list, as Calendar's list view: each day's blocks in order, with their times.
struct Agenda: View {
    let s: Snapshot
    let today: String
    let now: String
    let showing: Showing
    @Binding var opened: Snapshot.Block?

    var body: some View {
        List {
            ForEach((0..<7).compactMap { Words.adding($0, to: today) }, id: \.self) { day in
                Section {
                    let rows = s.day(day, showing: showing, now: now)
                    if rows.isEmpty { Text("Nothing planned.").foregroundStyle(.secondary) }
                    ForEach(rows) { block in
                        Button { opened = block } label: {
                            HStack(alignment: .firstTextBaseline, spacing: 10) {
                                RoundedRectangle(cornerRadius: 2).fill(Paint.of(block, in: s)).frame(width: 4, height: 16)
                                Text(s.words.span(block.start, block.end))
                                    .font(Look.printed(.footnote)).foregroundStyle(.secondary)
                                    .lineLimit(1).minimumScaleFactor(0.75)
                                    .frame(width: 112, alignment: .leading)
                                Text(block.title).foregroundStyle(Color.primary).lineLimit(2)
                                Spacer(minLength: 0)
                            }
                            .opacity(block.end <= now ? 0.5 : 1)
                        }
                        .accessibilityLabel("\(s.words.span(block.start, block.end)), \(block.title)")
                        .listRowBackground(Look.leaf)
                    }
                } header: {
                    Text(day == today ? "Today · \(Words.dayLabel(day))" : Words.dayLabel(day))
                        .font(Look.head(.subheadline)).textCase(nil)
                }
            }
        }
        .listStyle(.plain)
        .onPaper()
    }
}

/// A day's all-day events, as Calendar's all-day row: each a soft bar of its paint, over the day's hours.
struct AllDayRow: View {
    let events: [Snapshot.Event]

    var body: some View {
        if !events.isEmpty {
            HStack(alignment: .top, spacing: 6) {
                Text("all-day").font(Look.printed(.caption2)).foregroundStyle(.secondary)
                    .frame(width: DayTimeline.gutter - 10, alignment: .trailing)
                VStack(spacing: 3) {
                    ForEach(events, id: \.id) { event in
                        let paint = Paint.color(event.paint ?? "graphite")
                        HStack(spacing: 0) {
                            Rectangle().fill(paint).frame(width: 3)
                            Text(event.title).font(.system(size: 13, weight: .semibold)).lineLimit(1).padding(.horizontal, 6)
                            Spacer(minLength: 0)
                        }
                        .frame(height: 22)
                        .background(paint.opacity(0.18), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
                        .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                        .opacity(event.id < 0 ? 0.7 : 1)
                        .accessibilityElement(children: .combine)
                        .accessibilityLabel("all-day, \(event.title)")
                        .accessibilityIdentifier("allday")
                    }
                }
            }
            .padding(.horizontal, 8).padding(.bottom, 8)
        }
    }
}

/// A to-do's facts, as the Mac's card lists them: due, how hard the deadline is, what's left, what's done so far.
struct TodoFacts: View {
    let todo: Snapshot.Todo
    let s: Snapshot
    let today: String

    var body: some View {
        let worked = todo.doneMin ?? 0
        Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 6) {
            GridRow { Text("Due").foregroundStyle(.secondary); Text(todo.due.map { s.words.when($0, today: today) } ?? "—") }
            GridRow { Text("Deadline").foregroundStyle(.secondary); Text(Day.firm[todo.firmness ?? ""] ?? "—") }
            GridRow {
                Text("Remaining").foregroundStyle(.secondary)
                Text(todo.remainingMin.map { "\(Words.dur($0)) left" + (todo.durationMin.map { " of \(Words.dur($0))" } ?? "") } ?? "—")
            }
            if worked > 0 { GridRow { Text("Done so far").foregroundStyle(.secondary); Text(Words.dur(worked)) } }
        }
        .font(.footnote)
    }
}
