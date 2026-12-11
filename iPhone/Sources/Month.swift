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
    let choose: (String) -> Void

    var body: some View {
        let month = MonthGrid(of: chosen)
        VStack(spacing: 0) {
            HStack {
                Button { month.before.map(choose) } label: { Image(systemName: "chevron.left") }
                    .accessibilityLabel("The month before")
                Spacer()
                Button { month.after.map(choose) } label: { Image(systemName: "chevron.right") }
                    .accessibilityLabel("The month after")
            }
            .padding(.horizontal, 16)
            .padding(.top, 4)
            HStack(spacing: 0) {
                ForEach(Array(["S", "M", "T", "W", "T", "F", "S"].enumerated()), id: \.offset) { _, letter in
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
            Text(Words.longDay(chosen)).font(Look.head(.footnote)).foregroundStyle(.secondary)
                .padding(.bottom, 6)
                .accessibilityIdentifier("calendar.day")
            DayList(s: s, day: chosen, today: today, now: now, showing: showing, opened: $opened)
        }
    }

    private func cell(_ day: String) -> some View {
        let isToday = day == today, isChosen = day == chosen
        let paints = dots(day)
        return Button { choose(day) } label: {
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
        .buttonStyle(.plain)
        .accessibilityLabel(Words.longDay(day) + (isToday ? ", today" : "") + (paints.isEmpty ? "" : ", \(s.day(day, showing: showing).count) on it"))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }

    /// Up to three dots for a day: the paints of what's on it, one each.
    private func dots(_ day: String) -> [Color] {
        var seen = Set<String>()
        let shades = (s.allDay(day, showing: showing).map { Shade.pigment($0.paint ?? "graphite") } + s.day(day, showing: showing).map(s.shade(of:)))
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
                    Text("all day").font(Look.printed(.footnote)).foregroundStyle(.secondary)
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
                        Text(block.title).foregroundStyle(Look.ink)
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
                Text(Lists.empty(day, today: today)).foregroundStyle(.secondary).multilineTextAlignment(.center).padding()
            }
        }
        .accessibilityIdentifier("day.list")
    }

}
