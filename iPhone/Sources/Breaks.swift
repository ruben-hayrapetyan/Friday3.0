import SwiftUI

/// The break a shown day is on, as the Mac's band over its days (web/src/breaks/BreakRow.tsx; 17 Dec, the user on
/// breaks: "Show + tick off"): its name, Off or Light with about how much work, and the day's line; a tap opens the
/// day's list. Making and changing breaks is the Mac's.
struct BreakBand: View {
    let s: Snapshot
    let days: [String]
    let open: (String) -> Void

    var body: some View {
        let on = days.compactMap { day in s.breakOn(day).map { (day, $0) } }
        if !on.isEmpty {
            HStack(spacing: 6) {
                ForEach(on, id: \.0) { day, v in
                    Button { open(day) } label: {
                        HStack(spacing: 8) {
                            Image(systemName: "calendar.badge.minus").font(.system(size: 14))
                            VStack(alignment: .leading, spacing: 1) {
                                Text(v.name).font(.footnote.weight(.semibold)).lineLimit(1)
                                Text(Lists.breakNote(v)).font(.caption2).lineLimit(1)
                            }
                            Spacer(minLength: 4)
                            Text(Lists.breakLine(v)).font(.caption.weight(.medium)).lineLimit(1)
                            Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold))
                        }
                        .foregroundStyle(Look.breakInk)
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .background(Look.breakInk.opacity(0.12), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                    }
                    .buttonStyle(Pressable())
                    .accessibilityLabel("\(v.name), \(Lists.breakNote(v)): \(Lists.breakLine(v))")
                    .accessibilityHint("Opens the day's list")
                    .accessibilityIdentifier("break.band")
                }
            }
            .padding(.horizontal, 8).padding(.bottom, 6)
        }
    }
}

/// A break day in a list of days, first in it: what it has is its list's, opened from here (24 Dec, the audit: the lists
/// said "Nothing planned." of a day with two things to do). Today's only in words while the Now bar is its way in, as over
/// the day (Day.bandDays).
struct BreakRow: View {
    @EnvironmentObject var place: Place
    let s: Snapshot
    let day: String
    let now: String

    var body: some View {
        if let v = s.breakOn(day) {
            let bands = Day.bandDays(s, [day], Day.now(s, at: now), today: Words.calendarDay(now))
            Group {
                if bands.isEmpty {
                    Text(Lists.breakLine(v)).foregroundStyle(.secondary)
                } else {
                    BreakBand(s: s, days: bands) { place.breakOpen = .init(id: $0) }
                }
            }
            .listRowBackground(Look.leaf)
            .listRowSeparator(.hidden)
        }
    }
}

/// A break day's list, as the Mac's break day (web/src/breaks/BreakDay.tsx): what to get done that day, by name, each
/// ticked off or back at once, or its timer started; what you timed of it beside.
struct BreakDaySheet: View {
    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    let date: String

    var body: some View {
        let s = phone.shown
        let day = s?.breakDays?.first { $0.date == date }
        NavigationStack {
            List {
                Group {
                    if let day, let v = day.vacation {
                        Section {
                            if day.items.isEmpty {
                                Text(Lists.breakEmpty(v)).foregroundStyle(.secondary)
                            }
                            ForEach(day.items, id: \.itemId) { thing in row(thing) }
                        } header: {
                            Text("\(Lists.breakNote(v)) · \(Lists.breakLine(v))")
                        }
                    }
                }
                .listRowBackground(Look.rows)
            }
            .inCard()
            .navigationTitle(day?.vacation?.name ?? "Break")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    VStack(spacing: 0) {
                        Text(day?.vacation?.name ?? "Break").font(Look.head(.headline))
                        Text(Words.longDay(date)).font(.caption).foregroundStyle(.secondary)
                    }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() }.tapFeedback() }
            }
        }
    }

    private func row(_ thing: Snapshot.BreakThing) -> some View {
        HStack(spacing: 12) {
            Button {
                Task { await phone.tick(date, thing.itemId, !thing.ticked) }
            } label: {
                Image(systemName: thing.ticked ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 21, weight: .light))
                    .foregroundStyle(thing.ticked ? Look.breakInk : Color.secondary)
                    .frame(minWidth: 44, minHeight: 44)
            }
            .buttonStyle(Pressable())
            .accessibilityLabel(thing.ticked ? "Put \(thing.title) back on the list" : "Tick \(thing.title) off")
            VStack(alignment: .leading, spacing: 2) {
                Text(thing.title).strikethrough(thing.ticked).foregroundStyle(thing.ticked ? .secondary : .primary)
                if thing.timedMin > 0 {
                    Text("\(Words.dur(thing.timedMin)) timed").font(Look.printed(.caption)).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
            if !thing.ticked && !thing.done {
                Button { Task { await phone.start(thing.itemId, thing.title) } } label: {
                    Image(systemName: "play.fill").font(.system(size: 14)).frame(minWidth: 44, minHeight: 44)
                }
                .buttonStyle(Pressable())
                .foregroundStyle(Look.accent)
                .accessibilityLabel("Start the timer on \(thing.title)")
            }
        }
    }
}
