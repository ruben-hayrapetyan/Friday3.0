import SwiftUI

/// One to-do opened from To-do, as the Mac's To-do details has it (11 Dec, the user: "can you click into a todo or no?",
/// then "add those when i click into it"): its tag and kind, due, deadline and what's left; its planned sessions, each
/// opening its day on the calendar; Start (Switch and Alongside while something else is timed), Done or Open again,
/// Might not happen, and Delete (a repeat asks which). What it is stays the Mac's to change. It stays open after each.
struct TodoDetail: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @Environment(\.dismiss) var dismiss
    let id: Int
    let s: Snapshot
    let now: String
    @State private var asking = false  // a repeat's Delete: just this one, or from this one on

    var body: some View {
        let today = Words.calendarDay(now)
        Group {
            if let todo = s.todos.first(where: { $0.id == id }) ?? s.doneToday?.first(where: { $0.id == id }) {
                card(todo, today: today)
            } else {
                Text("It's no longer on your list.").foregroundStyle(.secondary).padding(40)
            }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
        .asCard()
    }

    private func card(_ todo: Snapshot.Todo, today: String) -> some View {
        let finished = todo.status == "done"
        let timedNow = s.timer?.itemId == todo.id || (s.alongside ?? []).contains { $0.itemId == todo.id }
        let other = s.timer != nil && !timedNow ? (s.timer?.title ?? "what you're timing") : nil
        let worked = todo.doneMin ?? 0
        return ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 8) {
                    Circle().fill(Paint.of(todo, in: s)).frame(width: 8, height: 8)
                    Text([todo.area, todo.preset].compactMap { $0 }.joined(separator: ", ").nonEmpty ?? "No tag")
                }
                .font(.footnote).foregroundStyle(.secondary)
                Text(todo.title).font(.title2.weight(.bold)).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("todo.title")
                if Phone.isSending(todo) {
                    Text(phone.sendingWords.long).font(.subheadline).foregroundStyle(.secondary)
                } else {
                    if finished {
                        HStack {  // finished: nothing to start; it says so, and can be opened again
                            Label("Done" + (worked > 0 ? " · \(Words.dur(worked)) in all" : ""), systemImage: "checkmark.circle.fill")
                                .foregroundStyle(Look.accent)
                            Spacer()
                            Button("Open again") { Task { await phone.reopen(todo.id) } }
                        }
                    } else {
                        timing(todo, timedNow: timedNow, other: other, worked: worked)
                    }
                    TodoFacts(todo: todo, s: s, today: today)
                    sessions(todo, today: today)
                    if !finished { last(todo) }
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    /// Start, as the Mac's card: Pause and Done while it's timed; Switch, Alongside and Done while something else is
    /// (Switch across, the other two under it); else Start (or Resume) and Done.
    @ViewBuilder
    private func timing(_ todo: Snapshot.Todo, timedNow: Bool, other: String?, worked: Int) -> some View {
        let three = !timedNow && other != nil
        let layout = three ? AnyLayout(VStackLayout(spacing: 8)) : AnyLayout(HStackLayout(spacing: 8))
        layout {
            if timedNow {
                BigButton(icon: "pause.fill", label: "Pause", note: "Keeps the time for next time") {
                    Task { await phone.stop(todo.id, done: false) }
                }
            } else {
                BigButton(icon: "play.fill", label: other != nil ? "Switch" : worked > 0 ? "Resume" : "Start",
                          note: other != nil ? "Stops what's on" : worked > 0 ? "\(Words.dur(worked)) done" : "Times it now",
                          primary: true) {
                    Task { await phone.start(todo.id, todo.title) }
                }
                .accessibilityLabel(other != nil ? "Switch: time this instead" : "Start the timer")
            }
            HStack(spacing: 8) {
                if three {
                    BigButton(icon: "plus", label: "Alongside", note: "Both at once") {
                        Task { await phone.startAlongside(todo.id, todo.title) }
                    }
                    .accessibilityHint("Times this too: \(other ?? "") keeps going")
                }
                BigButton(icon: "checkmark", label: "Done", note: "Ticks it off") {
                    Task { timedNow ? await phone.stop(todo.id, done: true) : await phone.done(todo.id) }
                }
                .accessibilityLabel("Mark it done")
            }
        }
    }

    /// Its planned sessions this week, as the Mac's card lists them; each opens its day on the calendar.
    @ViewBuilder
    private func sessions(_ todo: Snapshot.Todo, today: String) -> some View {
        let planned = s.plan.blocks.filter { $0.itemId == todo.id && $0.end > now }.sorted { $0.start < $1.start }
        VStack(alignment: .leading, spacing: 6) {
            Text("Planned sessions").font(Look.head(.subheadline))
            if planned.isEmpty {
                Text(s.nextStarts[todo.id].map { "Next: \(s.listWords(on: $0, today: today) ?? s.words.startWhen($0, today: today))" } ?? "Nothing planned this week.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            ForEach(planned, id: \.key) { block in
                let day = Words.calendarDay(block.start)
                Button {
                    place.tab = .calendar
                    place.show(day, today: today)
                    dismiss()
                } label: {
                    HStack(spacing: 12) {
                        Text(Lists.dueDay(day, today: today)).lineLimit(1).frame(minWidth: 74, alignment: .leading)
                        // a break day has its list and no times, as the day it opens (24 Dec, the audit)
                        Text(s.listWords(on: block.start, today: today) ?? s.words.span(block.start, block.end))
                        Spacer(minLength: 8)
                        Text(Words.dur(Words.minutes(from: block.start, to: block.end) ?? 0)).foregroundStyle(.secondary)
                    }
                    .font(Look.printed(.footnote))
                    .foregroundStyle(Look.ink)
                    .padding(.vertical, 9).padding(.horizontal, 12)
                    .background(Look.onCard, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .contentShape(Rectangle())
                }
                .buttonStyle(Pressable())
                .accessibilityHint("Shows that day on the calendar")
                .accessibilityIdentifier("todo.session")
            }
        }
    }

    /// The card's last row, as the block's: might not happen; delete (a repeat asks which).
    @ViewBuilder
    private func last(_ todo: Snapshot.Todo) -> some View {
        let loose = todo.certainty == "tentative"
        if asking, let series = todo.seriesId {
            HStack {
                Button("Just this one") { dismiss(); Task { await phone.drop(todo.id) } }
                Button("From this one on") { dismiss(); Task { await phone.seriesFrom(todo: todo, seriesId: series) } }
            }
            .buttonStyle(.bordered).tapFeedback()
            .font(.footnote)
        } else {
            HStack {
                Button(loose ? "It will happen" : "Might not happen", systemImage: "cloud") {
                    Task { await phone.loosely(todo.id, !loose) }
                }
                .buttonStyle(.bordered).tapFeedback()
                Spacer()
                Button("Delete", systemImage: "trash") {  // no red: kept for now and overdue
                    if todo.seriesId != nil { asking = true } else { dismiss(); Task { await phone.drop(todo.id) } }
                }
            }
            .font(.footnote)
        }
    }
}
