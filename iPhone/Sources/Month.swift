import SwiftUI

/// The month, as Calendar's month view with its list under it (11 Dec, the user: "list view of items + the day in the
/// month (like apple calendar has)"): each day with dots in the paints of what's on it, today in red, the chosen day in
/// ink; the chosen day's events and work listed below. The phone has what your Mac planned, today and the six days
/// after: other days have no dots, and their list says why.
struct MonthView: View {
    let s: Snapshot
    let chosen: String
    let today: String
    let now: String
    let showing: Showing
    @Binding var opened: Snapshot.Block?
    var open: (String) -> Void = { _ in }  // the chosen day tapped again: its hours, as Calendar opens a day
    let choose: (String) -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var page: Int?
    @State private var settled = true
    @State private var kept = MonthMarks()

    private static let rowHeight: CGFloat = 44
    private static let height = rowHeight * CGFloat(MonthGrid.rows) + 2 * CGFloat(MonthGrid.rows - 1)

    var body: some View {
        let at = MonthGrid.index(of: chosen, around: today) ?? MonthGrid.pages / 2
        let shown = page ?? at  // the month on the page: the heading follows the finger, the chosen day once it settles
        let parts = Words.ymd(MonthGrid.month(at: shown, around: today) ?? chosen)
        VStack(spacing: 0) {
            // the month as a page's heading, its year beside it in gray; the months before and after a thumb's press
            // away, or a swipe up or down the grid, or across it (11 Dec: "more clean than just two small arrows with the text cut off")
            HStack(alignment: .center, spacing: 10) {
                let year = Text(verbatim: parts.map { "  " + String($0.year) } ?? "")
                    .font(Look.head(.title2, .regular)).foregroundColor(.secondary)
                Text("\(parts.map { Words.monthNames[$0.month - 1] } ?? "")\(year)")
                    .font(Look.head(.title2))
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                    .accessibilityIdentifier("month.title")
                Spacer(minLength: 8)
                step("chevron.left", "The month before") { turn(-1) }
                step("chevron.right", "The month after") { turn(1) }
            }
            .padding(.leading, 20)
            .padding(.trailing, 14)
            .padding(.top, 6)
            .padding(.bottom, 6)
            HStack(spacing: 0) {
                ForEach(Array(MonthGrid.letters(s.weekStart ?? "mon").enumerated()), id: \.offset) { _, letter in
                    Text(letter).font(.caption2.weight(.semibold)).foregroundStyle(.secondary).frame(maxWidth: .infinity)
                }
            }
            .padding(.horizontal, 8)
            months(at: at).padding(.bottom, 8)
            Text(Words.longDay(chosen)).font(Look.head(.footnote)).foregroundStyle(.secondary)
                .padding(.bottom, 6)
                .accessibilityIdentifier("calendar.day")
            DayList(s: s, day: chosen, today: today, now: now, showing: showing, opened: $opened)
        }
    }

    /// The months as pages, one a month, that slide up and down under the finger and settle on a month, as Calendar's
    /// do (22 Dec, the user: "the scrolling on the months, on the friday app is really bad"). A month settled on is
    /// chosen by its 1st, as the arrows do; one slid back to keeps its day. A month chosen elsewhere slides there.
    private func months(at: Int) -> some View {
        let marks = kept.of(s, showing)
        return ScrollView(.vertical) {
            LazyVStack(spacing: 0) {
                ForEach(0..<MonthGrid.pages, id: \.self) { index in
                    grid(MonthGrid.month(at: index, around: today) ?? today, marks)
                        .frame(height: Self.height, alignment: .top)
                        .id(index)
                }
            }
            .scrollTargetLayout()
        }
        .frame(height: Self.height)
        .scrollTargetBehavior(.paging)
        .scrollIndicators(.hidden)
        .scrollPosition(id: $page)
        .simultaneousGesture(DragGesture(minimumDistance: 30).onEnded { drag in  // a swipe across: the same slide
            guard let way = Day.swiped(across: drag.translation.width, down: drag.translation.height,
                                       heading: drag.predictedEndTranslation.width) else { return }
            turn(way)
        })
        .onAppear { page = at }
        .onChange(of: at) { _, now in slide(to: now) }
        .task(id: [at, marks.drawing]) { await readAhead(at, marks) }
        .onScrollPhaseChange { _, phase in settled = phase == .idle }
        .onChange(of: settled ? page : nil) { _, now in
            if let now, now != at { MonthGrid.month(at: now, around: today).map(choose) }
        }
    }

    /// The months either side, worked out while the page is still and a day at a time, so a slide never waits for one.
    private func readAhead(_ at: Int, _ marks: MonthMarks) async {
        for month in [at + 1, at - 1, at + 2].compactMap({ MonthGrid.month(at: $0, around: today) }) {
            for day in MonthGrid(of: month).weeks.joined().compactMap({ $0 }) {
                try? await Task.sleep(for: .milliseconds(4))
                if Task.isCancelled { return }
                _ = marks.day(day)
            }
        }
    }

    /// The month after or before the page's, if there is one: from where the page is now, so presses faster than it is
    /// drawn each count (three quick ones moved two months).
    private func turn(_ way: Int) {
        let to = (page ?? MonthGrid.index(of: chosen, around: today) ?? MonthGrid.pages / 2) + way
        guard let month = MonthGrid.month(at: to, around: today) else { return }
        slide(to: to)
        choose(month)
    }

    private func slide(to index: Int) {
        if page != index { withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.28)) { page = index } }
    }

    /// A month's days, in weeks from the Mac's first weekday (17 Dec).
    private func grid(_ month: String, _ marks: MonthMarks) -> some View {
        VStack(spacing: 2) {
            ForEach(Array(MonthGrid(of: month, weekStart: s.weekStart ?? "mon").weeks.enumerated()), id: \.offset) { _, week in
                HStack(spacing: 0) {
                    ForEach(Array(week.enumerated()), id: \.offset) { _, day in
                        if let day { cell(day, marks) } else { Color.clear.frame(maxWidth: .infinity).frame(height: Self.rowHeight) }
                    }
                }
            }
        }
        .padding(.horizontal, 8)
    }

    /// A month step: a round button, a thumb's size, in Friday's ink.
    private func step(_ icon: String, _ said: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: icon)
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(Look.accent)
                .frame(width: 38, height: 38)
                .background(Look.accent.opacity(0.1), in: Circle())
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(Pressable())
        .accessibilityLabel(said)
    }

    /// How much is on a day, to VoiceOver: "1 thing", "5 things" (it said "5 on it").
    static func things(_ n: Int) -> String { n == 1 ? "1 thing" : "\(n) things" }

    private func cell(_ day: String, _ marks: MonthMarks) -> some View {
        let isToday = day == today, isChosen = day == chosen
        let mark = marks.day(day)
        return Button { isChosen ? open(day) : choose(day) } label: {
            VStack(spacing: 3) {
                Text("\(Words.ymd(day)?.day ?? 0)")
                    .font(.system(size: 16, weight: isChosen ? .semibold : .regular))
                    .monospacedDigit()
                    .foregroundStyle(isChosen ? Look.leaf : isToday ? Look.now : Look.ink)
                    .frame(width: 30, height: 30)
                    .background(Circle().fill(isChosen ? (isToday ? Look.now : Look.ink) : .clear))
                HStack(spacing: 2) {
                    ForEach(Array(mark.shades.enumerated()), id: \.offset) { _, shade in Circle().fill(Paint.color(shade)).frame(width: 5, height: 5) }
                }
                .frame(height: 5)
            }
            .frame(maxWidth: .infinity, minHeight: Self.rowHeight)
            .contentShape(Rectangle())
        }
        .buttonStyle(Pressable())
        .accessibilityLabel(Words.longDay(day) + (isToday ? ", today" : "") + (mark.shades.isEmpty ? "" : ", \(Self.things(mark.things))"))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
        .accessibilityHint(isChosen ? "Opens its hours" : "")
    }
}

/// One day's events and work as a list, as Calendar lists the day under its month: all-day first, then by time.
struct DayList: View {
    let s: Snapshot
    let day: String
    let today: String
    let now: String
    let showing: Showing
    @Binding var opened: Snapshot.Block?

    var body: some View {
        let allDay = s.allDay(day, showing: showing)
        let rows = s.day(day, showing: showing, now: day == today ? now : nil)
        List {
            ForEach(allDay) { event in
                HStack(spacing: 10) {
                    RoundedRectangle(cornerRadius: 2).fill(Paint.color(event.paint ?? "graphite")).frame(width: 4, height: 16)
                    Text("all-day").font(Look.printed(.footnote)).foregroundStyle(.secondary)
                    Text(event.title)
                }
                .listRowBackground(Look.leaf)
            }
            ForEach(rows) { block in
                Button { opened = block } label: {
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        RoundedRectangle(cornerRadius: 2).fill(block.look == "running" ? Look.accent : Paint.of(block, in: s))
                            .frame(width: 4, height: 16)
                        Text(s.words.span(block.start, block.end)).font(Look.printed(.footnote)).foregroundStyle(.secondary)
                        Text(block.title).foregroundStyle(block.held == "off" ? Color.secondary : Look.ink)
                            .strikethrough(block.held == "off")  // not going: struck through, as the Mac's
                        Spacer(minLength: 0)
                    }
                }
                .listRowBackground(Look.leaf)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .background(Look.leaf, in: UnevenRoundedRectangle(topLeadingRadius: 18, topTrailingRadius: 18))
        .overlay {
            if allDay.isEmpty && rows.isEmpty {
                Text(Lists.empty(day, today: today, pastFrom: s.pastFrom)).foregroundStyle(.secondary).multilineTextAlignment(.center).padding()
            }
        }
        .accessibilityIdentifier("day.list")
    }

}
