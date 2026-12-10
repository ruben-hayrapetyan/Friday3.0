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
    @State private var listed = false
    @State private var opened: Snapshot.Block?
    @State private var choosing = false

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 30)) { context in
                let now = Words.localNow(s.timezone, at: Clock.now(context.date))
                let today = s.words.planningDay(now)
                let chosen = place.day ?? today
                VStack(spacing: 0) {
                    Banners(s: s, now: now)
                    WeekStrip(days: (0..<7).compactMap { Words.adding($0, to: today) }, today: today,
                              chosen: listed ? nil : chosen) {
                        place.day = $0
                        listed = false  // a day tapped in the list: that day's hours
                    }
                    Text(listed ? "This week" : Words.longDay(chosen))
                        .font(Look.head(.footnote)).foregroundStyle(.secondary)
                        .padding(.bottom, 8)
                        .accessibilityIdentifier("calendar.day")
                    if !listed { AllDayRow(events: s.allDay(chosen, showing: store.showing)) }
                    if listed {
                        Agenda(s: s, today: today, now: now, showing: store.showing, opened: $opened)
                    } else {
                        DayTimeline(s: s, day: chosen, now: now, showing: store.showing, opened: $opened)
                            .id(chosen)
                            .simultaneousGesture(DragGesture(minimumDistance: 30).onEnded { drag in  // swipe to the next or day before
                                guard abs(drag.translation.width) > abs(drag.translation.height) else { return }
                                let step = drag.translation.width < 0 ? 1 : -1
                                if let day = Words.adding(step, to: chosen),
                                   let gap = Words.days(from: today, to: day), (0..<7).contains(gap) { place.day = day }
                            })
                    }
                }
                .background(Look.desk)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .principal) {  // the month, beside Friday's ring
                        HStack(spacing: 7) {
                            FridayRing(size: 11)
                            Text(Words.monthTitle(chosen, today: today)).font(Look.head(.headline))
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
                                listed = false
                            }
                        }
                    }
                    ToolbarItemGroup(placement: .topBarTrailing) {
                        Button { listed.toggle() } label: {
                            Image(systemName: listed ? "calendar.day.timeline.left" : "list.bullet")
                        }
                        .accessibilityLabel(listed ? "Show the day" : "Show the week as a list")
                        Button { place.adding = .event(day: chosen) } label: { Image(systemName: "plus") }
                            .accessibilityLabel("New event")
                    }
                }
                .sheet(isPresented: $choosing) { ShowSheet(s: s).presentationDetents([.medium, .large]) }
                .sheet(item: $opened) { block in
                    BlockDetail(block: block, s: s, now: now).presentationDetents([.height(320), .medium])
                }
            }
        }
    }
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
    let day: String
    let now: String
    let showing: Showing
    @Binding var opened: Snapshot.Block?

    static let hour: CGFloat = 60  // points an hour
    static let gutter: CGFloat = 58

    var body: some View {
        let start = Words.hourMinute(s.dayStart).0
        let placed = Day.layout(s.day(day, showing: showing), on: day, dayStart: s.dayStart)
        let nowAt = Day.minutes(now, on: day, dayStart: s.dayStart).flatMap { (0..<1440).contains($0) ? $0 : nil }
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
                        let width = geo.size.width - Self.gutter - 6
                        ForEach(placed) { p in
                            let w = width / CGFloat(p.columns)
                            BlockTile(block: p.block, s: s, past: p.block.end <= now, height: CGFloat(p.length) * Self.hour / 60)
                                .frame(width: max(w - 2, 10), height: max(CGFloat(p.length) * Self.hour / 60 - 2, 18))
                                .offset(x: Self.gutter + CGFloat(p.column) * w, y: CGFloat(p.top) * Self.hour / 60 + 1)
                                .onTapGesture { opened = p.block }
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
                    Text(Words.days(from: s.today, to: day).map { $0 >= 7 } == true
                         ? "Not planned yet: Friday on your Mac plans a week ahead." : "Nothing planned.")
                        .foregroundStyle(.secondary).padding()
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

    var body: some View {
        let paint = Paint.of(block)
        HStack(alignment: .top, spacing: 0) {
            Rectangle().fill(paint).frame(width: 3)
            VStack(alignment: .leading, spacing: 1) {
                Text(block.title)
                    .font(.system(size: height < 30 ? 11 : 13, weight: .semibold))
                    .lineLimit(height < 44 ? 1 : 2)
                if height >= 44 {
                    Text(block.itemId < 0 ? "Sending to your Mac" : s.words.span(block.start, block.end))
                        .font(.system(size: 11, design: .monospaced))
                        .foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, 5)
            .padding(.vertical, height < 30 ? 1 : 4)
            Spacer(minLength: 0)
            if block.isWork && !past {
                Button { Task { await phone.done(block.itemId) } } label: {
                    Image(systemName: "circle").font(.system(size: 15)).foregroundStyle(paint)
                }
                .buttonStyle(.plain)
                .padding(4)
                .accessibilityLabel("Mark \(block.title) done")
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(paint.opacity(scheme == .dark ? 0.3 : 0.18), in: RoundedRectangle(cornerRadius: 5, style: .continuous))
        .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
        .opacity(past ? 0.55 : block.itemId < 0 ? 0.7 : 1)
        .accessibilityElement(children: .contain)
        .accessibilityLabel("\(s.words.span(block.start, block.end)), \(block.title)")
        .accessibilityIdentifier("block")
    }
}

/// A block opened, as Calendar's event details: what, when, its kind; for work, its due and what you can do with it.
struct BlockDetail: View {
    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    let block: Snapshot.Block
    let s: Snapshot
    let now: String

    var body: some View {
        let todo = s.todos.first { $0.id == block.itemId }
        let today = s.words.planningDay(now)
        VStack(alignment: .leading, spacing: 14) {
            Text(block.title).font(.title2.weight(.bold)).accessibilityIdentifier("detail.title")  // what you wrote: sans
            VStack(alignment: .leading, spacing: 4) {
                Text(Words.longDay(s.words.planningDay(block.start)))
                Text(s.words.span(block.start, block.end)).font(Look.printed(.body))
            }
            .foregroundStyle(.secondary)
            HStack(spacing: 8) {
                Circle().fill(Paint.of(block)).frame(width: 10, height: 10)
                Text(block.preset ?? (block.isFixed ? "Event" : "Task"))
                if let due = todo?.due {
                    Text("· due \(s.words.when(due, today: today))").foregroundStyle(.secondary)
                }
                if let left = todo?.remainingMin { Text("· \(Words.dur(left)) left").foregroundStyle(.secondary) }
            }
            .font(.subheadline)
            if block.itemId < 0 {
                Text("Sending to your Mac").font(.subheadline).foregroundStyle(.secondary)
            } else if block.isWork {
                HStack(spacing: 10) {
                    Button { Task { await phone.start(block.itemId, block.title); dismiss() } } label: {
                        Label("Start", systemImage: "play.fill").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .accessibilityLabel("Start the timer")
                    Button { Task { await phone.done(block.itemId); dismiss() } } label: {
                        Label("Done", systemImage: "checkmark").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.bordered)
                    .accessibilityLabel("Mark it done")
                }
                .controlSize(.large)
                if block.end > now {  // undone as easily as done: no red (kept for now and overdue)
                    Button("Skip this time") { Task { await phone.skip(block); dismiss() } }
                        .font(.subheadline)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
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
                    let rows = s.day(day, showing: showing)
                    if rows.isEmpty { Text("Nothing planned.").foregroundStyle(.secondary) }
                    ForEach(rows) { block in
                        Button { opened = block } label: {
                            HStack(alignment: .firstTextBaseline, spacing: 10) {
                                RoundedRectangle(cornerRadius: 2).fill(Paint.of(block)).frame(width: 4, height: 16)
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
