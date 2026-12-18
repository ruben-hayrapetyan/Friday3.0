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

    var body: some View {
        let month = MonthGrid(of: chosen, weekStart: s.weekStart ?? "mon")  // the Mac's first weekday (17 Dec)
        let parts = Words.ymd(chosen)
        VStack(spacing: 0) {
            // the month as a page's heading, its year beside it in gray; the months before and after a thumb's press
            // away, or a swipe across the grid (11 Dec: "more clean than just two small arrows with the text cut off")
            HStack(alignment: .center, spacing: 10) {
                let year = Text(verbatim: parts.map { "  " + String($0.year) } ?? "")
                    .font(Look.head(.title2, .regular)).foregroundColor(.secondary)
                Text("\(parts.map { Words.monthNames[$0.month - 1] } ?? "")\(year)")
                    .font(Look.head(.title2))
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                    .accessibilityIdentifier("month.title")
                Spacer(minLength: 8)
                step("chevron.left", "The month before") { month.before.map(choose) }
                step("chevron.right", "The month after") { month.after.map(choose) }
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
            VStack(spacing: 2) {
                ForEach(Array(month.weeks.enumerated()), id: \.offset) { _, week in
                    HStack(spacing: 0) {
                        ForEach(Array(week.enumerated()), id: \.offset) { _, day in
                            if let day { cell(day) } else { Color.clear.frame(maxWidth: .infinity, minHeight: 44) }
                        }
                    }
                }
            }
            .padding(.horizontal, 8)
            .padding(.bottom, 8)
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 30).onEnded { drag in  // swipe to the month after or before
                guard let way = Day.swiped(across: drag.translation.width, down: drag.translation.height,
                                           heading: drag.predictedEndTranslation.width) else { return }
                (way > 0 ? month.after : month.before).map(choose)
            })
            Text(Words.longDay(chosen)).font(Look.head(.footnote)).foregroundStyle(.secondary)
                .padding(.bottom, 6)
                .accessibilityIdentifier("calendar.day")
            DayList(s: s, day: chosen, today: today, now: now, showing: showing, opened: $opened)
        }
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

    private func cell(_ day: String) -> some View {
        let isToday = day == today, isChosen = day == chosen
        let paints = dots(day)
        return Button { isChosen ? open(day) : choose(day) } label: {
            VStack(spacing: 3) {
                Text("\(Words.ymd(day)?.day ?? 0)")
                    .font(.system(size: 16, weight: isChosen ? .semibold : .regular))
                    .monospacedDigit()
                    .foregroundStyle(isChosen ? Look.leaf : isToday ? Look.now : Look.ink)
                    .frame(width: 30, height: 30)
                    .background(Circle().fill(isChosen ? (isToday ? Look.now : Look.ink) : .clear))
                HStack(spacing: 2) {
                    ForEach(Array(paints.enumerated()), id: \.offset) { _, paint in Circle().fill(paint).frame(width: 5, height: 5) }
                }
                .frame(height: 5)
            }
            .frame(maxWidth: .infinity, minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(Pressable())
        .accessibilityLabel(Words.longDay(day) + (isToday ? ", today" : "") + (paints.isEmpty ? "" : ", \(Self.things(s.day(day, showing: showing).count))"))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
        .accessibilityHint(isChosen ? "Opens its hours" : "")
    }

    /// Up to three dots for a day: the paints of what's on it, one each.
    private func dots(_ day: String) -> [Color] {
        var seen = Set<String>()
        let going = s.day(day, showing: showing).filter { $0.held != "off" }  // one you're not going to: no dot
        let shades = (s.allDay(day, showing: showing).map { Shade.pigment($0.paint ?? "graphite") } + going.map(s.shade(of:)))
        return shades.filter { seen.insert("\($0)").inserted }.prefix(3).map(Paint.color)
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
