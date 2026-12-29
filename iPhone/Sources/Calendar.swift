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
    @State private var forward = true  // the way the last day change went: the next day slides in from the right
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let modes = ["Day", "2 days", "Month", "List"]

    /// Another day, as a page turns: the next from the right, the one before from the left.
    private func go(to day: String, from chosen: String) {
        forward = day >= chosen
        let today = Words.calendarDay(Words.localNow(s.timezone, at: Clock.now()))
        withAnimation(.easeInOut(duration: 0.28)) { place.show(day, today: today) }
    }

    /// A drag on the day or the week as a swipe across, if it is one (Day.swiped).
    private func swipe(_ drag: DragGesture.Value) -> Int? {
        Day.swiped(across: drag.translation.width, down: drag.translation.height,
                   heading: drag.predictedEndTranslation.width)
    }

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 30)) { context in
                let now = Words.localNow(s.timezone, at: Clock.now(context.date))
                let today = Words.calendarDay(now)
                let chosen = place.day ?? today
                let listed = mode == "List"
                let days = mode == "2 days" ? [chosen] + [Words.adding(1, to: chosen)].compactMap { $0 } : [chosen]
                VStack(spacing: 0) {
                    Banners()
                    if mode == "Month" {
                        MonthView(s: s, chosen: chosen, today: today, now: now, showing: store.showing, opened: $place.block,
                                  open: { day in place.show(day, today: today); mode = "Day" }) { place.show($0, today: today) }
                    } else {
                    if listed {
                        WeekStrip(days: Day.weekOf(today, today: today), today: today, chosen: nil) { day in
                            go(to: day, from: chosen)
                            mode = "Day"  // a day tapped in the list: that day's hours
                        }
                    } else {
                        // the weeks slide under the finger, a week on or back (17 Dec, the owner: "swipe to see prev
                        // dates and future dates", smoother "rathern then new dates just popping up"), back to the
                        // first day the Mac sent of the past
                        WeekPager(today: today, chosen: chosen, earliest: s.pastFrom) { day in
                            go(to: day, from: chosen)
                        } paged: { weeks in
                            Day.stepped(chosen, by: 7 * weeks, today: today, earliest: s.pastFrom).map { go(to: $0, from: chosen) }
                        }
                    }
                    HStack(spacing: 0) {
                        Text(listed ? "This week" : days.map(Words.longDay).joined(separator: " and "))
                            .accessibilityIdentifier("calendar.day")
                        PlannedAt(s: s, today: today)
                    }
                    .font(Look.head(.footnote)).foregroundStyle(.secondary)
                    .lineLimit(1).minimumScaleFactor(0.7)
                    .padding(.horizontal, 16).padding(.bottom, 8)
                    if !listed {
                        // the break a day is on, as the Mac's band over its days: its list a tap away (17 Dec); today's
                        // only while the Now bar isn't showing it (20 Dec: one place for today's list)
                        BreakBand(s: s, days: Day.bandDays(s, days, Day.now(s, at: now), today: today)) {
                            place.breakOpen = .init(id: $0)
                        }
                        // the day's deadlines as the Mac marks them: a count to open, or a row (17 Dec)
                        DueMarks(s: s, days: days, now: now, lanes: Look.worn.deadlines == "Lanes") { place.due = .init(id: $0) }
                        AllDayRow(s: s, days: days, showing: store.showing, opened: $place.block)
                    }
                    if listed {
                        Agenda(s: s, today: today, now: now, showing: store.showing, opened: $place.block)
                    } else {
                        DayTimeline(s: s, days: days, now: now, showing: store.showing, opened: $place.block)
                            .id(chosen)
                            // the day turns as a page does, from the side it came from: never a switch unseen
                            .transition(reduceMotion ? .opacity : .push(from: forward ? .trailing : .leading))
                            .simultaneousGesture(DragGesture(minimumDistance: 30).onEnded { drag in  // swipe to the next or day before
                                // a day on or back, to a year ahead (11 Dec: the week was as far as a swipe went)
                                guard let way = swipe(drag), Day.turns(held: place.held, heldEnded: place.heldEnded, at: Date())
                                else { return }  // a block's hold took this drag (17 Dec)
                                Day.stepped(chosen, by: way, today: today, earliest: s.pastFrom).map { go(to: $0, from: chosen) }
                            })
                    }
                    }
                }
                .background(Look.desk)
                .onChange(of: today) { place.turned(to: today) }
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .principal) {  // the month, beside Friday's ring (the month view heads its own)
                        HStack(spacing: 7) {
                            if mode != "Month" {
                                FridayRing(size: 11)
                                Text(Words.monthTitle(listed ? today : chosen, today: today)).font(Look.head(.headline))
                            }
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("calendar.month")
                    }
                    ToolbarItemGroup(placement: .topBarLeading) {
                        Button { place.choosing = true } label: { Image(systemName: "eye") }
                            .accessibilityLabel("Show")
                        if chosen != today || listed {
                            Button("Today") {
                                go(to: today, from: chosen)
                                if listed { mode = "Day" }
                            }
                        }
                    }
                    ToolbarItemGroup(placement: .topBarTrailing) {
                        Menu {  // as Calendar switches its view: a day, two, the month with the day's list, or a list
                            Picker("View", selection: $mode) {
                                ForEach(Self.modes, id: \.self) { m in Label(m, systemImage: Self.icons[m] ?? "calendar").tag(m) }
                            }
                            Divider()
                            Button { place.otherWays = true } label: {  // as the Mac's Plan menu (17 Dec)
                                Label("Other ways…", systemImage: "arrow.triangle.branch")
                            }
                        } label: {
                            Image(systemName: Self.icons[mode] ?? "calendar")
                        }
                        .accessibilityLabel("View")
                        .accessibilityValue(mode)
                        // the list is this week's, whatever day you chose before (23 Dec, the audit)
                        Button { place.adding = .event(day: listed ? today : chosen) } label: { Image(systemName: "plus") }
                            .accessibilityLabel("New event")
                    }
                }
                .sheet(isPresented: $place.choosing, onDismiss: place.closedTheEye) { ShowSheet(s: s, today: today) }
                .sheet(item: $place.due) { due in TodoDetail(id: due.id, s: phone.shown ?? s, now: now).toasted() }
                .sheet(item: $place.block) { block in
                    BlockDetail(block: s.live(block, now: now), s: s, now: now).presentationDetents([.medium, .large])
                        .toasted()  // what came of a change made here, above the card (it was under it)
                        .asCard()
                }
            }
        }
    }
}

/// When your Mac planned, beside the day for a minute after another plan comes (26 Dec, the user): on the day's own line,
/// so nothing under it moves as it comes and goes.
struct PlannedAt: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    let today: String

    var body: some View {
        if let planned = phone.planned, !phone.sample {
            TimelineView(.explicit([planned, planned.addingTimeInterval(Phone.saysFor)])) { _ in
                if phone.saysPlanned(at: Clock.now()) {
                    Text(" · planned at \(s.words.startWhen(s.made, today: today))")
                        .accessibilityLabel("Your Mac planned this at \(s.words.startWhen(s.made, today: today))")
                        .accessibilityIdentifier("calendar.planned")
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
/// The week strip as pages, one a week, that slide under the finger and settle on a week, as Calendar's do: from the
/// week of the first day you can go back to, to a year after today. A week paged to moves the chosen day a week on or
/// back (`paged`), as a swipe did; a day chosen elsewhere slides the strip to its week.
struct WeekPager: View {
    let today: String
    let chosen: String
    let earliest: String?
    let choose: (String) -> Void
    let paged: (Int) -> Void
    @State private var page: Int?

    var body: some View {
        if let at = Day.weekIndex(chosen, today: today, earliest: earliest) {
            pages(at)
        } else {  // a day past them, chosen in the month: its own week (23 Dec, the audit: the strip stayed on another)
            WeekStrip(days: Day.weekOf(chosen, today: today), today: today, chosen: chosen, choose: choose)
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("calendar.strip")
        }
    }

    private func pages(_ at: Int) -> some View {
        let weeks = Day.weeks(today: today, earliest: earliest)
        // a week's height, not the page's: a sideways scroll knows no height of its own (17 Dec: it swelled to a third
        // of the screen), so an unseen week sizes it and the weeks slide over that
        return WeekStrip(days: Day.weekOf(chosen, today: today), today: today, chosen: chosen, choose: { _ in })
            .hidden()
            .accessibilityHidden(true)
            .overlay {
                ScrollView(.horizontal) {
                    LazyHStack(spacing: 0) {
                        ForEach(Array(weeks.enumerated()), id: \.offset) { index, first in
                            WeekStrip(days: (0..<7).compactMap { Words.adding($0, to: first) }, today: today,
                                      chosen: chosen, choose: choose)
                                .containerRelativeFrame(.horizontal)
                                .id(index)
                        }
                    }
                    .scrollTargetLayout()
                }
                .scrollTargetBehavior(.paging)
                .scrollIndicators(.hidden)
                .scrollPosition(id: $page)
                .scrollClipDisabled()  // today's glow goes on past the strip's foot; the weeks beside are off the screen
            }
            .onAppear { page = at }
            .onChange(of: at) { _, now in
                if page != now { withAnimation(.easeInOut(duration: 0.28)) { page = now } }
            }
            .onChange(of: page) { _, now in
                guard let now, now != at else { return }  // slid by the finger: the chosen day follows a week at a time
                paged(now - at)
            }
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("calendar.strip")
    }
}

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
                            .foregroundStyle(isChosen ? Look.leaf : isToday ? Look.due : Look.ink)
                            .frame(width: 34, height: 34)
                            .background {
                                let mark = Circle().fill(isChosen ? (isToday ? Look.now : Look.ink) : .clear)
                                if isToday { mark.lit(.today, Look.now) } else { mark }
                            }
                    }
                    .frame(maxWidth: .infinity)
                    .contentShape(Rectangle())
                }
                .buttonStyle(Pressable())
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
    @EnvironmentObject var place: Place
    let s: Snapshot
    let days: [String]  // one, or two side by side (2 days)
    let now: String
    let showing: Showing
    @Binding var opened: Snapshot.Block?
    // a block held and let go: selected, its edges to drag (its length); the block itself, not its key: a new plan
    // gives a key ("its item at its start") to another block, and the selection went with it (13 Dec)
    @State private var lifted: Snapshot.Block?
    @State private var placedOnce = false  // scrolled to now: done when the day first showed
    @State private var change: Change?  // a move or a new length under way, as Calendar drags an event

    /// What's being dragged: a block's key, by which part (its body moves it, an edge changes its length), how far.
    struct Change: Equatable {
        enum Grab { case move, top, bottom }
        var from: Snapshot.Block  // the block as it was when the drag began: what's saved, whatever plan lands meanwhile
        var grab: Grab
        var dy: CGFloat
    }

    static let hour: CGFloat = 60  // points an hour
    static let gutter: CGFloat = 58

    /// "04:00" as minutes after midnight (the day's start), 4am if unreadable.
    static func minutes(_ hhmm: String) -> Int {
        let parts = hhmm.split(separator: ":").compactMap { Int($0) }
        return parts.count == 2 ? parts[0] * 60 + parts[1] : 240
    }

    /// A drag's minutes kept within the day's hours, as the Mac's column keeps it (18 Dec: a block dragged past midnight
    /// went off the day, pinned in the night): the block moved, or its start or end.
    static func kept(_ by: Int, _ grab: Change.Grab, _ b: Snapshot.Block, on day: String, axis: Day.Axis) -> Int {
        guard let start = Day.minutes(b.start, on: day), let end = Day.minutes(b.end, on: day) else { return by }
        switch grab {
        case .move: return Day.clamped(by, start: start, end: end, axis: axis)
        case .top: return Day.clamped(by, edge: .top, start: start, end: end, axis: axis)
        case .bottom: return Day.clamped(by, edge: .bottom, start: start, end: end, axis: axis)
        }
    }

    /// Whether a block's edge is on `day`, for its dot (Day.has).
    static func has(_ edge: Day.Edge, _ b: Snapshot.Block, on day: String) -> Bool {
        guard let start = Day.minutes(b.start, on: day), let end = Day.minutes(b.end, on: day) else { return true }
        return Day.has(edge, start: start, end: end)
    }

    /// Minutes a drag of `dy` points comes to, in quarter hours, as the Mac's drag snaps.
    static func snapped(_ dy: CGFloat) -> Int { Day.quarterHours(Double(dy), perHour: Double(hour)) }

    var body: some View {
        // as the Mac's Plan page lays a day out: events you're not going to behind, on their own; the rest side by side
        let shown = days.map { d in s.day(d, showing: showing, now: now) }
        // its hours as the Mac shows them (17 Dec: its Hours shown), out to everything on it and now
        let things = shown.flatMap { $0 }.map { ($0.start, $0.end) } + [(now, Words.shifted(now, by: 1))]
        let axis = Day.axis(waking: Look.worn.hours == "Waking", on: days, days: s.days ?? [], things: things,
                            dayStart: Self.minutes(s.dayStart))
        let tall = CGFloat(axis.end - axis.start) * Self.hour / 60
        let columns = zip(days, shown).map { d, all in Day.layout(all.filter { !Day.tileLook($0).behind }, on: d) }
        let behind = zip(days, shown).map { d, all in Day.layout(all.filter { Day.tileLook($0).behind }, on: d) }
        let placed = columns.flatMap { $0 } + behind.flatMap { $0 }
        let nowAt = days.lazy.compactMap { Day.minutes(now, on: $0) }
            .first { (0..<1440).contains($0) }
        ScrollViewReader { reader in
            ScrollView {
                ZStack(alignment: .topLeading) {
                    VStack(spacing: 0) {  // the hours, as markers to scroll to
                        ForEach(axis.start / 60 ..< axis.end / 60, id: \.self) { h in
                            HourLine(label: s.words.clockTime(String(format: "%02d:00", h % 24)),
                                     hideLabel: nowAt.map { abs($0 - h * 60) < 14 } ?? false)
                                .frame(height: Self.hour, alignment: .top)
                                .id(h)
                        }
                    }
                    GeometryReader { geo in
                        let dayWidth = (geo.size.width - Self.gutter - 6) / CGFloat(max(days.count, 1))
                        // hold an empty time: a new event there, as Calendar makes one (12 Dec: "making"); a tap on
                        // it lets a selected block go. Under the blocks: a touch on one is the block's.
                        emptyTime(width: geo.size.width, dayWidth: dayWidth, axis: axis)
                        ForEach(Array(days.enumerated()), id: \.offset) { index, day in
                            // the nights, as the Mac's: the wind-down from bedtime, then the core night (17 Dec)
                            ForEach(Day.nights(on: day, days: s.days ?? [], axis: axis), id: \.start) { night in
                                NightBand(night: night, height: CGFloat(night.end - night.start) * Self.hour / 60)
                                    .frame(width: dayWidth)
                                    .offset(x: Self.gutter + CGFloat(index) * dayWidth,
                                            y: CGFloat(night.start - axis.start) * Self.hour / 60)
                            }
                            if index > 0 {  // the line between two days
                                Rectangle().fill(Color(.separator)).frame(width: 0.5, height: tall)
                                    .offset(x: Self.gutter + CGFloat(index) * dayWidth - 1)
                            }
                            ForEach(behind[index]) { p in tile(p, index: index, dayWidth: dayWidth, axis: axis) }
                            ForEach(columns[index]) { p in tile(p, index: index, dayWidth: dayWidth, axis: axis) }
                        }
                        if let at = nowAt {
                            NowLine(label: s.words.clockTime(now))
                                .offset(y: CGFloat(at - axis.start) * Self.hour / 60 - 6)
                        }
                    }
                }
                .frame(height: tall + 12)
                .padding(.top, 8)
            }
            // over the hours you see, as the month's list says it: under them, they were off the screen (23 Dec, the audit)
            .overlay {
                if let words = s.nothingOn(days, showing: showing, now: now) {
                    Text(words).foregroundStyle(.secondary).multilineTextAlignment(.center)
                        .padding(.horizontal, 14).padding(.vertical, 6)
                        .background(Look.onCard, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .padding()
                        .allowsHitTesting(false)  // a hold there still makes an event
                        .accessibilityIdentifier("day.empty")
                }
            }
            .background(Look.leaf, in: UnevenRoundedRectangle(topLeadingRadius: 18, topTrailingRadius: 18))  // the day: a leaf
            .onAppear {  // to now when the day first shows; back from another tab, where you left it (13 Dec, the review)
                guard !placedOnce else { return }
                placedOnce = true
                let first = nowAt ?? placed.first?.top ?? axis.start
                reader.scrollTo(max(axis.start / 60, first / 60 - 1), anchor: .top)
            }
        }
    }

    /// The day's empty time: held, a new event where the finger is (to the quarter hour); tapped, nothing selected.
    @ViewBuilder private func emptyTime(width: CGFloat, dayWidth: CGFloat, axis: Day.Axis) -> some View {
        let make = { (point: CGPoint) in
            let index = min(days.count - 1, max(0, Int((point.x - Self.gutter) / dayWidth)))
            let minute = max(0, axis.start + Int(point.y / (Self.hour / 60)) / 15 * 15)
            lifted = nil
            place.adding = .event(day: days[index], at: Repeat.later("\(days[index])T00:00", by: minute))
        }
        Color.clear.contentShape(Rectangle())  // as SwiftUI's own gesture, under the blocks
            .frame(width: width, height: CGFloat(axis.end - axis.start) * Self.hour / 60)
            .gesture(HoldGesture(onHold: make))
            .simultaneousGesture(TapGesture().onEnded { lifted = nil })  // never in the hold's way
            .accessibilityHidden(true)
    }

    /// Whether a block can be moved by hand here, as on the Mac's Plan page: not what's past, timed, eaten or done,
    /// nor what's still on its way to the Mac, nor an event of your calendar's that isn't Friday's yet.
    private func movable(_ b: Snapshot.Block) -> Bool {
        b.end > now && b.look == nil && b.state == nil && b.itemId > 0 && b.itemId < Snapshot.aheadIDs
    }

    /// A block on its day, where a drag under way puts it: held, it lifts; let go, it's pinned there (work) or given that
    /// time (an event), as the Mac's drag saves it.
    @ViewBuilder private func tile(_ p: Day.Placed, index: Int, dayWidth: CGFloat, axis: Day.Axis) -> some View {
        let start = axis.start, day = days[index]
        let b = p.block
        let w = dayWidth / CGFloat(p.columns)
        let wide = max(w * CGFloat(p.span) - 2, 10)  // over the columns free beside it
        let mine = change.flatMap { Day.same($0.from, b) ? $0 : nil }
        let by = mine.map { Self.kept(Self.snapped($0.dy), $0.grab, $0.from, on: day, axis: axis) } ?? 0  // within the day
        let top = p.top + (mine?.grab == .bottom ? 0 : by)
        let length = max(15, p.length + (mine?.grab == .top ? -by : mine?.grab == .bottom ? by : 0))
        let held = lifted.map { Day.same($0, b) } == true || mine != nil
        let canMove = movable(b) || mine != nil  // one in hand stays so, its end gone by meanwhile
        let size = CGSize(width: wide, height: max(CGFloat(length) * Self.hour / 60 - 2, 18))
        BlockTile(block: b, s: s, past: b.end <= now && b.look != "running" && b.look != "eating",
                  height: CGFloat(length) * Self.hour / 60, width: wide)
            .frame(width: size.width, height: size.height)
            .contentShape(Rectangle())
            .blockHold(canMove, size: size) { dy in  // held: lifted, then where the finger takes it
                let from = change?.from ?? b
                hold(true)
                lifted = from
                change = Change(from: from, grab: .move, dy: dy)
            } ended: { dy in
                let from = change?.from ?? b
                hold(false)
                change = nil
                let moved = Self.kept(Self.snapped(dy), .move, from, on: day, axis: axis)  // within the day (18 Dec)
                if moved != 0 { lifted = nil; commit(from, start: moved, end: moved) }  // let go elsewhere: moved
            }
            .overlay { if held { RoundedRectangle(cornerRadius: 5, style: .continuous).strokeBorder(Look.accent, lineWidth: 1.5) } }
            .overlay(alignment: .top) { if held && canMove && Self.has(.top, b, on: day) { handle(b, .top, on: day, axis: axis).offset(y: -7) } }
            .overlay(alignment: .bottom) { if held && canMove && Self.has(.bottom, b, on: day) { handle(b, .bottom, on: day, axis: axis).offset(y: 7) } }
            .overlay(alignment: .topLeading) {
                if mine != nil {  // where it'll be, as you drag: the time in Friday's print
                    Text(s.words.span(Repeat.later(b.start, by: mine?.grab == .bottom ? 0 : by),
                                      Repeat.later(b.end, by: mine?.grab == .top ? 0 : by)))
                        .font(Look.printed(.caption2, .semibold)).foregroundStyle(Look.leaf)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Look.accent, in: Capsule())
                        .fixedSize()
                        .offset(y: -22)
                        .accessibilityIdentifier("drag.time")
                }
            }
            .shadow(color: .black.opacity(mine?.grab == .move ? 0.18 : 0), radius: 8, y: 4)
            .scaleEffect(mine?.grab == .move ? 1.02 : 1)
            .offset(x: Self.gutter + CGFloat(index) * dayWidth + CGFloat(p.column) * w, y: CGFloat(top - start) * Self.hour / 60 + 1)
            .zIndex(held ? 2 : 1)
            .sensoryFeedback(.selection, trigger: by)
            .onTapGesture {  // its card, selected or not, as Calendar opens an event's details
                lifted = nil
                opened = b
            }
            .accessibilityHint(canMove ? "Hold and drag to move it" : "")
            .accessibilityActions {  // where it can move, and no further than a drag takes it (24 Dec, the audit)
                if canMove {
                    ForEach([15, -15], id: \.self) { minutes in
                        Button("\(minutes > 0 ? "Later" : "Earlier") by 15 minutes") {
                            let by = Self.kept(minutes, .move, b, on: day, axis: axis)
                            if by != 0 { commit(b, start: by, end: by) }
                        }
                    }
                }
            }
    }

    /// An edge of a selected block, as Calendar's dots: dragged, its start or end moves, a quarter hour at a time.
    private func handle(_ b: Snapshot.Block, _ grab: Change.Grab, on day: String, axis: Day.Axis) -> some View {
        Circle().fill(Look.leaf).overlay(Circle().strokeBorder(Look.accent, lineWidth: 2))
            .frame(width: 13, height: 13)
            .frame(width: 44, height: 30)  // a thumb's target
            .contentShape(Rectangle())
            // at a touch, and by the block's own gesture: SwiftUI's drag says nothing of one taken back (a call, the
            // block gone), and the hold stayed on: no swipe turned the day (23 Dec)
            .blockHold(true, size: CGSize(width: 44, height: 30), after: 0) { dy in
                hold(true)
                change = Change(from: change?.from ?? b, grab: grab, dy: dy)
            } ended: { dy in
                let from = change?.from ?? b
                hold(false)
                change = nil
                let moved = Self.kept(Self.snapped(dy), grab, from, on: day, axis: axis)
                if moved != 0 { commit(from, start: grab == .top ? moved : 0, end: grab == .bottom ? moved : 0) }
            }
            .accessibilityLabel(grab == .top ? "Its start" : "Its end")
            .accessibilityIdentifier(grab == .top ? "handle.top" : "handle.bottom")
    }

    /// A finger on a block or an edge of it, or off it: no swipe turns the day (Place), and the day stands still (Phone).
    private func hold(_ on: Bool) {
        place.hold(on)
        phone.hold(on)
    }

    /// A block's new time saved as the Mac saves a drag: work pinned there (locked if it was), an event given it.
    private func commit(_ b: Snapshot.Block, start: Int, end: Int) {
        let from = Repeat.later(b.start, by: start), to = Repeat.later(b.end, by: end)
        guard Day.saves(start: start, end: end, length: Words.minutes(from: from, to: to) ?? 0) else { return }
        if let held = lifted, Day.same(held, b) { lifted = Day.retimed(b, from, to) }  // still selected, at its new time
        Task { b.isFixed ? await phone.retime(b.itemId, title: b.title, to: from, to) : await phone.move(b, to: from, to) }
    }
}

/// A block held, then dragged: UIKit's long press, as Calendar's, so a swipe that starts on a block scrolls the day
/// (12 Dec, the user: "the scrolling is a little buggy either it doesn't work or its not smooth"; SwiftUI's long press
/// then drag kept the touch: a swipe begun on any block didn't scroll). Moved before it's held, it's a scroll; held a
/// moment, the block is the finger's until it's let go. An edge's is the same, held at a touch.
///
/// Where the finger is comes from UIKit, never the block: iOS takes a hold back when its block goes, and SwiftUI stops the
/// app when a block that's gone is asked where the finger is on it (23 Dec).
struct BlockHoldGesture: UIGestureRecognizerRepresentable {
    let size: CGSize  // the block's, on the screen: a hold counts only inside it
    let after: TimeInterval  // held this long: a hold
    let moved: (CGFloat) -> Void  // how far down from where it was held (up: below zero)
    let ended: (CGFloat) -> Void

    final class Coordinator {
        var from: CGFloat = 0
        var holding = false  // this block's hold under way: begun inside it
    }

    func makeCoordinator(converter: CoordinateSpaceConverter) -> Coordinator { Coordinator() }

    func makeUIGestureRecognizer(context: Context) -> UILongPressGestureRecognizer {
        let press = UILongPressGestureRecognizer()
        press.minimumPressDuration = after
        return press
    }

    func handleUIGestureRecognizerAction(_ press: UILongPressGestureRecognizer, context: Context) {
        let y = press.location(in: nil).y  // the block moves under the finger: the window's
        let hold = context.coordinator
        switch press.state {
        case .began:
            // only the block under the finger (13 Dec: a block the Mac's new plan put in just then took a hold begun on
            // another, and the phone pinned and locked the wrong one)
            hold.holding = Day.holds(size, at: context.converter.localLocation)
            guard hold.holding else { return }
            hold.from = y
            moved(0)
        case .changed:
            if hold.holding { moved(y - hold.from) }
        case .ended:
            if hold.holding { ended(y - hold.from) }
            hold.holding = false
        case .cancelled, .failed:
            if hold.holding { ended(0) }
            hold.holding = false
        default:
            break
        }
    }
}

extension View {
    /// Held and dragged, the block moves (BlockHoldGesture), on the block itself: `size` is its frame's.
    @ViewBuilder func blockHold(_ enabled: Bool, size: CGSize, after: TimeInterval = 0.35, moved: @escaping (CGFloat) -> Void,
                                ended: @escaping (CGFloat) -> Void) -> some View {
        if enabled { gesture(BlockHoldGesture(size: size, after: after, moved: moved, ended: ended)) } else { self }
    }
}

/// A long press, where it lands (SwiftUI's own long press doesn't say where): making an event at the time held.
struct HoldGesture: UIGestureRecognizerRepresentable {
    let onHold: (CGPoint) -> Void

    func makeUIGestureRecognizer(context: Context) -> UILongPressGestureRecognizer {
        let press = UILongPressGestureRecognizer()
        press.minimumPressDuration = 0.45
        return press
    }

    func handleUIGestureRecognizerAction(_ press: UILongPressGestureRecognizer, context: Context) {
        if press.state == .began { onHold(context.converter.localLocation) }
    }
}

extension View {
    /// A label in the hours' column: one line, smaller where the text size makes it wider than the column (23 Dec, the
    /// audit: one step up, the red time read "12:4…").
    func inGutter() -> some View {
        lineLimit(1).minimumScaleFactor(0.25).frame(width: DayTimeline.gutter - 10, alignment: .trailing)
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
                .inGutter()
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
                .foregroundStyle(Look.due)
                .inGutter()
                .padding(.trailing, 2)
            HStack(spacing: 0) {
                Circle().fill(Look.now).frame(width: 8, height: 8)
                Rectangle().fill(Look.now).frame(height: 1.5)
            }
            .lit(.now, Look.now)
        }
        .frame(height: 12)
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Now, \(label)")
        .accessibilityIdentifier("now.line")
    }
}

/// A night on the day, as the Mac's Plan page draws it (Pieces.tsx SleepBand): the wind-down from bedtime in a wash of
/// the ink, "only if due" at its foot where there's room; the core night darker, the desk's own. Never in a touch's way.
struct NightBand: View {
    let night: Day.Night
    let height: CGFloat

    var body: some View {
        Rectangle()
            .fill(night.core ? Look.desk.opacity(0.55) : Look.accent.opacity(0.07))
            .frame(height: height)
            .overlay(alignment: .bottomLeading) {
                if !night.core && height >= 20 {
                    Text("only if due").font(.caption2).foregroundStyle(Look.accent).padding(.horizontal, 8).padding(.bottom, 3)
                }
            }
            .allowsHitTesting(false)
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier(night.core ? "night.core" : "night.winddown")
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
    @ScaledMetric(relativeTo: .footnote) private var hundred: CGFloat = 100  // the phone's text size, as Day.tileText takes it

    /// What you're timing or eating now: drawn in Friday's ink, as the Mac's Plan page draws a running timer.
    private var live: Bool { block.look == "running" || block.look == "eating" }

    var body: some View {
        let paint = live ? Look.accent : Paint.of(block, in: s)
        let t = live || block.look != nil ? Day.TileLook() : Day.tileLook(block, solid: Look.worn.blocks == "Solid")  // as the Mac draws its kind
        let solid = t.solid ? Paint.solid(block, in: s) : nil
        let words = solid?.words ?? Look.ink
        let text = Day.tileText(height: Double(height), width: Double(width), grown: Double(hundred) / 100)
        HStack(alignment: .top, spacing: 0) {
            Rectangle().fill(t.stripe ? paint : .clear).frame(width: 3)
            VStack(alignment: .leading, spacing: 1) {
                HStack(spacing: 3) {
                    if block.look == "sitting" { Image(systemName: "timer").font(.system(size: 10)) }  // as the Mac's
                    if live { Circle().fill(paint).frame(width: 6, height: 6) }
                    if let badge = t.badge, badge != "Skip?" {  // pinned or locked, as the Mac's corner says
                        Image(systemName: badge == "lock" ? "lock.fill" : "pin.fill").font(.system(size: 9, weight: .semibold))
                            .foregroundStyle(words.opacity(0.75))
                    }
                    // the title takes the lines the tile has, the line under it one (11 Dec: "squished")
                    Text(block.title)
                        .font(.system(size: text.title, weight: .semibold))
                        .strikethrough(t.struck)
                        .foregroundStyle(t.faded ? Color.secondary : words)
                        .lineLimit(text.lines)
                        .minimumScaleFactor(width < 84 ? 0.85 : 1)
                }
                .layoutPriority(1)
                if height >= 44 { second(text.time).foregroundStyle(solid.map { AnyShapeStyle($0.words) } ?? AnyShapeStyle(.secondary)) }
            }
            .padding(.horizontal, 5)
            .padding(.vertical, height < 30 ? 1 : 4)
            Spacer(minLength: 0)
            if t.badge == "Skip?" && width >= 80 {  // Friday would give it to work: yours to decide, on its card
                Text("Skip?").font(.caption2.weight(.semibold)).foregroundStyle(Look.ink)
                    .padding(.horizontal, 5).padding(.vertical, 1)
                    .background(paint.opacity(0.25), in: Capsule())
                    .padding(4)
            }
            if block.isWork && !past && block.look == nil && width >= 96 {  // a narrow tile's is on its card
                Button { Task { await phone.done(block.itemId) } } label: {
                    Image(systemName: "circle").font(.system(size: 15)).foregroundStyle(solid?.words ?? paint)
                }
                .buttonStyle(Pressable())
                .padding(4)
                .accessibilityLabel("Mark \(block.title) done")
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(solid?.fill ?? (t.fill ? paint.opacity(live ? 0.16 : scheme == .dark ? 0.3 : 0.18) : .clear),
                    in: RoundedRectangle(cornerRadius: 5, style: .continuous))
        .overlay {
            let shape = RoundedRectangle(cornerRadius: 5, style: .continuous)
            let ink = t.grayEdge ? Color.secondary : paint
            if live {
                shape.strokeBorder(paint.opacity(0.55))
            } else {
                switch t.edge {
                case .solid: shape.strokeBorder(ink, lineWidth: 1.2)
                case .dashed: shape.strokeBorder(ink.opacity(0.8), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
                case .dotted: shape.strokeBorder(ink, style: StrokeStyle(lineWidth: 1.6, lineCap: .round, dash: [0.1, 3.6]))
                case .none: EmptyView()
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
        // all of it answers a tap or a hold: an unfilled one (not going, could fit here) is otherwise only its words
        .contentShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
        .opacity(past ? 0.55 : block.isSending ? 0.7 : 1)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(said)
        .accessibilityIdentifier(block.look.map { "block.\($0)" } ?? "block")
    }

    /// The line under the title: its times; a sitting's with its length, as the Mac's; a timer counting up. One line
    /// always: where the whole doesn't fit, its shorter form ("1:05:32" for "Timing · 1:05:32", the start for 1–4pm).
    private func second(_ size: Double) -> some View {
        Group {
            // from its timer's second, as the Now sheet counts it (24 Dec, the audit: up to a minute more)
            if block.look == "running",
               let since = s.timed(at: Clock.now()).first(where: { $0.itemId == block.itemId })?.since ?? Words.date(block.start, in: s.timezone) {
                TimelineView(.periodic(from: .now, by: 1)) { context in  // by the app's clock (a test's is shifted)
                    let clock = Words.hms(Clock.now(context.date).timeIntervalSince(since))
                    fitted(["Timing · " + clock, clock])
                }
            } else if block.look == "sitting" {
                let length = Words.dur(Words.minutes(from: block.start, to: block.end) ?? 0)
                fitted(["\(s.words.span(block.start, block.end)) · \(length)", length])
            } else if block.look == "eating" {
                fitted(["Eating since \(s.words.clockTime(block.start))", "since \(s.words.clockTime(block.start))"])
            } else if block.isSending {
                fitted([phone.sendingWords.long, phone.sendingWords.short])
            } else {
                fitted([s.words.span(block.start, block.end), s.words.clockTime(block.start)])
            }
        }
        .font(.system(size: size, design: .monospaced))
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
        default:
            // as the Mac's Plan page says each kind
            let said = ["off": "Not going: ", "proposed": "Skip? Friday would give it to work: ", "open": "Its time free for work: "]
            let kind = block.isFixed ? said[block.held ?? ""] ?? ""
                : block.pinned == "locked" ? "Locked: " : block.pinned == "preferred" ? "Pinned: "
                : block.tentative == true ? "Could fit here: " : block.state == "missed" ? "Missed: " : ""
            return "\(kind)\(span), \(block.title)"
        }
    }
}

/// A block opened, as Calendar's event details: what, when, its kind; for work, its due and what you can do with it.
struct BlockDetail: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @Environment(\.dismiss) var dismiss
    let block: Snapshot.Block
    let s: Snapshot
    let now: String
    @State private var asking = false  // a repeat's Delete: just this one, or from this one on
    @State private var choosingCalendar = false
    @State private var editingEvent = false  // its details, in the event sheet (12 Dec: "event manipulations as mac")
    @State private var whereToo = false  // a calendar's own repeat: only in Friday, or on the calendar too

    var body: some View {
        let today = Words.calendarDay(now)
        let todo = s.todos.first { $0.id == block.itemId } ?? s.doneToday?.first { $0.id == block.itemId }
        let event = s.event(of: block)
        let timedNow = s.timer?.itemId == block.itemId || (s.alongside ?? []).contains { $0.itemId == block.itemId }
        let kind = Day.cardKind(of: block, timed: timedNow)
        let past = ["timed", "missed", "counted", "meal"].contains(kind)  // what happened: nothing to move or pin
        let flexible = !block.isFixed && kind != "meal"
        let other = s.timer != nil && !timedNow ? (s.timer?.title ?? "what you're timing") : nil
        let worked = todo?.doneMin ?? 0
        let finished = todo?.status == "done"
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 8) {
                    // an event's paint as it is now (moved to another calendar: that one's), not as the card opened
                    Circle().fill(kind == "running" ? Look.accent : event.map { Paint.color($0.paint ?? "graphite") } ?? Paint.of(block, in: s))
                        .frame(width: 8, height: 8)
                    Text(event.map { [$0.calendar ?? "Event"].joined() } ?? ([block.area ?? todo?.area, block.preset]
                        .compactMap { $0 }.joined(separator: ", ").nonEmpty ?? "No tag"))
                }
                .font(.footnote).foregroundStyle(.secondary)
                HStack(alignment: .firstTextBaseline) {
                    Text(block.title).font(.title2.weight(.bold)).accessibilityIdentifier("detail.title")  // what you wrote: sans
                    Spacer(minLength: 8)
                    if let event, event.ahead != true, event.eventKind != "shove", block.itemId > 0 {
                        Button("Edit") { editingEvent = true }  // as Calendar's: its title, time, place, notes
                            .font(.body.weight(.medium))
                            .accessibilityIdentifier("event.edit")
                            .sheet(isPresented: $editingEvent) {
                                EventSheet(s: s, draft: EventDraft.of(event, in: s), editing: event)
                            }
                    }
                }
                Text(s.words.cardTime(block))
                    .font(Look.printed(.subheadline)).foregroundStyle(.secondary)
                if let event, event.ahead != true, let place = event.location?.nonEmpty {
                    Label(place, systemImage: "mappin.and.ellipse").font(.subheadline).foregroundStyle(.secondary)
                }
                if block.end > now && block.look == nil && block.state == nil && block.itemId > 0 && !block.isAllDay
                    && block.itemId < Snapshot.aheadIDs && !finished {  // the way to move it, where it's done: on the calendar
                    Text("Hold it on the calendar to move it, or to change its length.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if block.isSending {
                    Text(phone.sendingWords.long).font(.subheadline).foregroundStyle(.secondary)
                } else if let event, event.ahead == true {  // on your calendar, past Friday's weeks: as it is
                    aheadFacts(event)
                } else {
                    if let event, event.eventKind != "shove", Day.choosable(event) { EventChoice(event: event) }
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
                        Button("Didn't do it? Plan it again") { dismiss(); Task { await phone.settle(block, done: false) } }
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
                    if let words = Day.cardWords(kind, done: finished) {
                        Text(words).font(.footnote).foregroundStyle(.secondary)
                    }
                    if let todo, !block.isFixed, kind != "meal" { TodoFacts(todo: todo, s: s, today: today) }
                    // the cheapest other place, as the Mac's card finds it (17 Dec)
                    if Elsewhere.offered(block) && block.end > now && !finished { TryElsewhere(block: block, s: s, now: now) }
                    actions(kind: kind, flexible: flexible, past: past, finished: finished, todo: todo, event: event)
                    if let series = event?.seriesId {
                        Button("Make this the last one") {
                            dismiss(); Task { await phone.seriesFrom(block, seriesId: series, endHere: true) }
                        }
                        .font(.footnote)
                    }
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .onChange(of: editingEvent) { place.writing = editingEvent }  // a glance tapped meanwhile leaves it open
        .onDisappear { place.writing = false }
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
            .buttonStyle(Pressable())
            .accessibilityIdentifier("calendar.row")
            .sheet(isPresented: $choosingCalendar) {
                NavigationStack {
                    CalendarPicker(s: s, current: current) { to in Task { await phone.moveCalendar(event, to: to) } }
                }
                .presentationDetents([.medium, .large])
                .asCard()
            }
        } else if let words = s.calendarWords(event) {
            HStack {
                Text("Calendar")
                Spacer()
                Text(words).foregroundStyle(.secondary)
            }
            .font(.subheadline)
        }
    }

    /// The card's last row, as the Mac's: might not happen, pin or unlock, skip this one, delete (a repeat asks which).
    @ViewBuilder private func actions(kind: String, flexible: Bool, past: Bool, finished: Bool, todo: Snapshot.Todo?,
                                      event: Snapshot.Event?) -> some View {
        let series = event?.seriesId ?? todo?.seriesId
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                if Day.pinnable(kind) && !finished {  // done, the Mac refuses all three (24 Dec, the audit)
                    let loose = block.tentative == true || todo?.certainty == "tentative"
                    let looseButton = Button(loose ? "It will happen" : "Might not happen", systemImage: "cloud") {
                        Task { await phone.loosely(block.itemId, !loose) }
                    }
                    // pinned: Friday keeps it here if it can; locked: never moved (the Mac's Pin and Lock)
                    let keep = Group {
                        if kind == "locked" {
                            Button("Unlock", systemImage: "lock.open") { Task { await phone.pin(block, here: true) } }
                        } else {
                            Button(kind == "preferred" ? "Unpin" : "Pin here", systemImage: "pin") {
                                Task { await phone.pin(block, here: kind != "preferred") }
                            }
                            Button("Lock here", systemImage: "lock") { Task { await phone.lock(block) } }
                        }
                    }
                    ViewThatFits(in: .horizontal) {  // one row if it fits, else two: never a button squeezed
                        HStack(spacing: 8) { looseButton; keep }
                        VStack(alignment: .leading, spacing: 8) { looseButton; HStack(spacing: 8) { keep } }
                    }
                }
            }
            .buttonStyle(.bordered).tapFeedback()
            .font(.footnote)
            if !past && kind != "running" {
                if asking, let series {
                    if whereToo {
                        Text("Delete it from \(event?.calendar ?? "your calendar") too?").font(.footnote)
                        HStack {
                            Button("Only in Friday") { dismiss(); Task { await phone.seriesFrom(block, seriesId: series) } }
                            Button("On your calendar too") {
                                dismiss(); Task { await phone.seriesFrom(block, seriesId: series, fromCalendar: true) }
                            }
                        }
                    } else {
                        HStack {
                            Button("Just this one") { dismiss(); Task { await phone.skip(block) } }
                            Button("From this one on") {
                                if event?.calendarRepeat == true && event?.savesToCalendar == true { whereToo = true } else {
                                    dismiss(); Task { await phone.seriesFrom(block, seriesId: series) }
                                }
                            }
                        }
                    }
                } else {
                    HStack {
                        if todo?.seriesId != nil && !block.isFixed {
                            Button("Skip this one", systemImage: "forward.end") { dismiss(); Task { await phone.skip(block) } }
                        }
                        Spacer()
                        if block.itemId < Snapshot.aheadIDs {  // past Friday's weeks: not Friday's to delete yet
                            Button("Delete", systemImage: "trash") {  // no red: kept for now and overdue
                                if series != nil { asking = true } else { dismiss(); Task { await phone.drop(block.itemId) } }
                            }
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
            // one line, smaller where it doesn't fit (23 Dec, the audit: at large text sizes it ran past the edge)
            Label(label, systemImage: icon).font(.subheadline.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.5)
            Text(note).font(.caption2).multilineTextAlignment(.center).opacity(0.8).lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 4)
        if primary {
            Button(action: action) { content }.prominent().tapFeedback()
        } else {
            Button(action: action) { content }.buttonStyle(.bordered).tapFeedback()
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
        if Day.asksOnlyGoing(event) { wholeDay(skipping: now == "skip") } else { VStack(alignment: .leading, spacing: 6) {
            choice("going", "I'm going", event.givesWayTo != nil && now != "going" ? "Go anyway: work keeps off it" : "Work keeps off its time", now)
            choice("through", "Work through it", "You're there, and Friday plans work in its time", now)
            choice("skip", "Skip it", "You're not going: crossed out, its time free", now)
            if now == nil {
                Text(event.givesWayTo.map { "Friday would skip it: \($0) needs the time." } ?? "Optional: Friday uses its time only if work needs it.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("What you'll do in its time") }
    }

    /// A whole day's answer, and the way back (24 Dec, the user's answer: one you skipped said nothing of it).
    private func wholeDay(skipping: Bool) -> some View {
        HStack(spacing: 10) {
            Text(skipping ? "You're skipping it." : "You're going.").font(.subheadline)
            Spacer(minLength: 0)
            Button(skipping ? "I'm going" : "Skip it") { Task { await phone.choose(event, skipping ? "going" : "skip") } }
                .buttonStyle(.bordered).tapFeedback()
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Whether you're going")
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
        .buttonStyle(Pressable())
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
    @ScaledMetric(relativeTo: .footnote) private var timeWidth: CGFloat = 112  // the time's column, as wide as its text grows
    @Environment(\.dynamicTypeSize) private var size

    var body: some View {
        // at the largest sizes the time is over the title: beside it, neither has room (24 Dec, the audit: "11:30am–12:4…")
        let row = size.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2))
                                           : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: 10))
        List {
            ForEach((0..<7).compactMap { Words.adding($0, to: today) }, id: \.self) { day in
                Section {
                    let rows = s.listed(day, showing: showing, now: now)
                    BreakRow(s: s, day: day, now: now)
                    if rows.isEmpty && s.breakOn(day) == nil { Text("Nothing planned.").foregroundStyle(.secondary) }
                    ForEach(rows) { block in
                        Button { opened = block } label: {
                            HStack(alignment: .firstTextBaseline, spacing: 10) {
                                RoundedRectangle(cornerRadius: 2).fill(Paint.of(block, in: s)).frame(width: 4, height: 16)
                                row {
                                    Text(s.words.listTime(block))
                                        .font(Look.printed(.footnote)).foregroundStyle(.secondary)
                                        .lineLimit(1).minimumScaleFactor(0.6)
                                        .frame(width: size.isAccessibilitySize ? nil : timeWidth, alignment: .leading)
                                    Text(block.title).foregroundStyle(block.held == "off" ? Color.secondary : Color.primary)
                                        .strikethrough(block.held == "off").lineLimit(2)  // not going: struck, as the Mac's
                                }
                                Spacer(minLength: 0)
                            }
                            .opacity(block.end <= now ? 0.5 : 1)
                        }
                        .accessibilityLabel("\(s.words.listTime(block)), \(block.title)")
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
/// A day's deadlines as the Mac marks them (17 Dec, the user chose them for the phone), as its Appearance says:
/// Count on top (DueCount.tsx), a red flag with how many that lists them, each opening its to-do; or a Due row
/// (DueRow.tsx), the three most pressing under the date, late ones first in red, each ticked off or opened there, and
/// how many more.
struct DueMarks: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    let days: [String]
    let now: String
    let lanes: Bool
    let open: (Int) -> Void

    var body: some View {
        let marked = days.map { Day.dayDues(s.dues ?? [], on: $0, now: now) }
        if marked.contains(where: { !$0.all.isEmpty }) {
            if lanes { row(marked) } else { counts(marked) }
        }
    }

    private func counts(_ marked: [(shown: [Snapshot.Due], all: [Snapshot.Due], more: Int)]) -> some View {
        HStack(spacing: 10) {
            ForEach(Array(zip(days, marked).enumerated()), id: \.offset) { _, pair in
                let (day, due) = pair
                if !due.all.isEmpty {
                    Menu {
                        ForEach(due.all, id: \.itemId) { d in
                            Button { open(d.itemId) } label: {
                                Text(d.title)
                                Text(Day.dueAt(d, s.words))
                            }
                        }
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "flag.fill").font(.system(size: 11))
                            Text("\(days.count > 1 ? Words.weekday(day) + " · " : "")\(due.all.count) due")
                                .font(.footnote.weight(.semibold)).monospacedDigit()
                            Image(systemName: "chevron.down").font(.system(size: 9, weight: .semibold))
                        }
                        .foregroundStyle(Look.due)
                        .padding(.horizontal, 10).padding(.vertical, 4)
                        .background(Look.now.opacity(0.1), in: Capsule())
                    }
                    .accessibilityLabel("\(due.all.count) due: \(due.all.map(\.title).joined(separator: ", "))")
                    .accessibilityIdentifier("due.count")
                }
            }
        }
        .padding(.bottom, 6)
    }

    private func row(_ marked: [(shown: [Snapshot.Due], all: [Snapshot.Due], more: Int)]) -> some View {
        HStack(alignment: .top, spacing: 6) {
            Text("Due").font(Look.printed(.caption2)).foregroundStyle(.secondary)
                .inGutter()
                .padding(.top, 4)
            ForEach(Array(marked.enumerated()), id: \.offset) { _, due in
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(due.shown, id: \.itemId) { d in line(d) }
                    if due.more > 0 {
                        Menu {
                            ForEach(due.all, id: \.itemId) { d in
                                Button { open(d.itemId) } label: { Text(d.title); Text(Day.dueAt(d, s.words)) }
                            }
                        } label: {
                            Text("+\(due.more) more").font(.caption.weight(.semibold)).foregroundStyle(Look.accent)
                        }
                        .accessibilityIdentifier("due.more")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(.horizontal, 8).padding(.bottom, 6)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("due.row")
    }

    private func line(_ d: Snapshot.Due) -> some View {
        let late = d.due < now
        return HStack(spacing: 6) {
            // ticked, it goes from the dues at once (Phone.apply), and comes back undone or refused: nothing of its own to
            // keep (23 Dec, the audit: after Undo the line stayed crossed out, its circle dead)
            Button { Task { await phone.done(d.itemId) } } label: {
                Image(systemName: "circle").font(.system(size: 15))
                    .foregroundStyle(late ? Look.now : Color.secondary)
                    .frame(minWidth: 28, minHeight: 28)
            }
            .buttonStyle(Pressable())
            .accessibilityLabel("Mark \(d.title) done")
            Button { open(d.itemId) } label: {
                HStack(spacing: 6) {
                    Text(d.title).font(.footnote.weight(.medium)).lineLimit(1)
                        .foregroundStyle(late ? Look.due : Look.ink)
                    Text(Day.dueAt(d, s.words)).font(Look.printed(.caption2)).foregroundStyle(.secondary)
                }
            }
            .buttonStyle(Pressable())
            .accessibilityLabel("\(d.title), due \(Day.dueAt(d, s.words))")
            .accessibilityIdentifier("due.open")
        }
    }
}

/// All-day events over the day's hours, each opened by a tap (23 Dec, the audit: they were words alone, so one couldn't
/// be changed or deleted on the phone); with two days shown, one on only one of them says which. Past three, the rest are a
/// tap away (Day.allDayRow).
struct AllDayRow: View {
    let s: Snapshot
    let days: [String]
    let showing: Showing
    @Binding var opened: Snapshot.Block?
    @State private var open = false

    var body: some View {
        let events = s.allDay(days, showing: showing).compactMap(Snapshot.block(of:))
        let (shown, more) = Day.allDayRow(events.count, open: open)
        if !events.isEmpty {
            HStack(alignment: .top, spacing: 6) {
                Text("all-day").font(Look.printed(.caption2)).foregroundStyle(.secondary)
                    .inGutter()
                VStack(alignment: .leading, spacing: 3) {
                    if open {  // as tall as they are, to a point: past it they scroll, and the day's hours keep their room
                        ScrollView { rows(events[...]) }.scrollBounceBehavior(.basedOnSize)
                            .frame(maxHeight: 180).fixedSize(horizontal: false, vertical: true)
                    } else {
                        rows(events.prefix(shown))
                    }
                    if Day.allDayRow(events.count, open: false).more > 0 {
                        Button(open ? "Show less" : "+\(more) more") { open.toggle() }
                            .font(.caption.weight(.semibold)).tint(Look.accent)
                            .accessibilityIdentifier("allday.more")
                    }
                }
            }
            .padding(.horizontal, 8).padding(.bottom, 8)
            .onChange(of: days) { open = false }
        }
    }

    private func rows(_ events: ArraySlice<Snapshot.Block>) -> some View {
        VStack(spacing: 3) { ForEach(events) { row($0) } }
    }

    private func row(_ event: Snapshot.Block) -> some View {
        let paint = Paint.of(event, in: s), title = s.allDayTitle(event, among: days)
        let off = event.held == "off"  // not going, or a break pauses it: struck through, as the Mac's (24 Dec, the audit)
        return Button { opened = event } label: {
            HStack(spacing: 0) {
                Rectangle().fill(off ? Color.secondary : paint).frame(width: 3)
                Text(title).font(.footnote.weight(.semibold)).lineLimit(1).padding(.horizontal, 6)
                    .strikethrough(off).foregroundStyle(off ? Color.secondary : Look.ink)
                Spacer(minLength: 0)
            }
            .frame(minHeight: 22)  // more with a larger text size
            .fixedSize(horizontal: false, vertical: true)
            .background(off ? .clear : paint.opacity(0.18), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
            .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(Pressable())
        .opacity(event.isSending ? 0.7 : 1)
        .accessibilityLabel("all-day, \(off ? "Not going: " : "")\(title)")
        .accessibilityIdentifier("allday")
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
