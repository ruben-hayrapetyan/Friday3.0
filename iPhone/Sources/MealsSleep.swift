import SwiftUI

/// Meals and sleep, tapped as the Mac's Now bar taps them, in a tab of their own when you track them (11 Dec, the user:
/// "if i have it selected, start and stop meals and sleep from the app so add those two in a single tab"). Sleep: the
/// tap the night is at (done with work, going to bed, up, ready to work), a nap and I'm up, the last week's nights.
/// Meals: the meal it's time for (Eating now, Skip), Done eating while you eat, any other meal started, today's list.
/// Each shows at once; the Mac learns your days from them.
struct MealsSleepView: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 30)) { context in
                let at = Clock.now(context.date)
                let now = Words.localNow(s.timezone, at: at)
                ScrollView {
                    VStack(spacing: 16) {
                        if s.sleep?.on == true, let sleep = s.sleep { sleepCard(sleep, now: now) }
                        if s.meals?.on == true, let meals = s.meals { mealsCard(meals, now: now) }
                    }
                    .padding(16)
                }
                .background(Look.desk)
            }
            .navigationTitle(s.mealsSleepTab ?? "")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    // MARK: sleep

    private func sleepCard(_ sleep: Snapshot.Sleep, now: String) -> some View {
        Card(icon: "moon.zzz", title: "Sleep") {
            if let nap = sleep.napping {
                Status(words: "Napping since \(s.words.clockTime(nap.start))", since: nap.start, now: now)
                Primary(label: "I'm up", icon: "sun.max") { Task { await phone.napEnd() } }
            } else {
                if let next = sleep.next, let tap = Snapshot.Sleep.taps[next] {
                    Text(tap.ask).font(.body).foregroundStyle(Look.ink)
                    Primary(label: tap.button, icon: next == "bed" ? "moon" : next == "done" ? "laptopcomputer" : "sun.max") {
                        Task { await phone.sleepMark(next) }
                    }
                    if next == "done" {  // as the Mac's: straight to bed, from work
                        Secondary(label: "Going to bed") { Task { await phone.sleepMark("bed") } }
                    }
                } else {
                    Text("Nothing to mark now: Friday asks again at your evening.").font(.subheadline).foregroundStyle(.secondary)
                }
                Secondary(label: "Take a nap", icon: "bed.double") { Task { await phone.napStart() } }
            }
            let nights = (sleep.nights ?? []).filter { $0.bed != nil || $0.up != nil }
            if !nights.isEmpty {
                Divider().padding(.vertical, 4)
                Text("Last nights").font(Look.head(.subheadline)).foregroundStyle(.secondary)
                ForEach(nights.prefix(7), id: \.date) { night in
                    HStack {
                        Text(Lists.dueDay(night.date, today: String(now.prefix(10)))).frame(width: 82, alignment: .leading)
                        Text([night.bed.map(s.words.clockTime), night.up.map(s.words.clockTime)].map { $0 ?? "—" }
                            .joined(separator: "–"))
                        Spacer(minLength: 8)
                        Text(night.sleptMin.map(Words.dur) ?? "").foregroundStyle(.secondary)
                    }
                    .font(Look.printed(.footnote))
                }
            }
        }
        .accessibilityIdentifier("sleep.card")
    }

    // MARK: meals

    private func mealsCard(_ meals: Snapshot.Meals, now: String) -> some View {
        let today = String(now.prefix(10))
        let eaten = meals.days?.first { $0.date == today }?.meals ?? []
        return Card(icon: "fork.knife", title: "Meals") {
            if let meal = meals.eating, let start = meal.start {
                Status(words: "Eating \(Snapshot.mealLabel(meal.kind, nth: meal.nth ?? 1).lowercased()) since \(s.words.clockTime(start))",
                       since: start, now: now)
                Primary(label: "Done eating", icon: "checkmark") { Task { await phone.mealEnd() } }
            } else {
                if let next = meals.next {
                    Text("\(Snapshot.mealLabel(next))?").font(.body).foregroundStyle(Look.ink)
                    HStack(spacing: 10) {
                        Primary(label: "Eating now", icon: "fork.knife") { Task { await phone.mealStart(next) } }
                        Secondary(label: "Skip") { Task { await phone.mealSkip(next) } }
                    }
                }
                Text(meals.next == nil ? "Eating now?" : "Eating something else?").font(.subheadline).foregroundStyle(.secondary)
                HStack(spacing: 8) {
                    ForEach(["breakfast", "lunch", "dinner", "snack"], id: \.self) { kind in
                        Button(Snapshot.mealLabel(kind)) { Task { await phone.mealStart(kind) } }
                            .buttonStyle(.bordered)
                            .font(.footnote)
                            .lineLimit(1)
                            .fixedSize()
                    }
                }
            }
            if !eaten.isEmpty {
                Divider().padding(.vertical, 4)
                Text("Today").font(Look.head(.subheadline)).foregroundStyle(.secondary)
                ForEach(Array(eaten.enumerated()), id: \.offset) { _, meal in
                    HStack {
                        Text(Snapshot.mealLabel(meal.kind, nth: meal.nth ?? 1)).frame(width: 110, alignment: .leading)
                        if meal.skipped == true {
                            Text("skipped").foregroundStyle(.secondary)
                        } else if let start = meal.start {
                            Text(meal.end.map { s.words.span(start, $0) } ?? "since \(s.words.clockTime(start))")
                        }
                        Spacer(minLength: 8)
                        if let start = meal.start, let end = meal.end {
                            Text(Words.dur(Words.minutes(from: start, to: end) ?? 0)).foregroundStyle(.secondary)
                        }
                    }
                    .font(Look.printed(.footnote))
                }
            }
        }
        .accessibilityIdentifier("meals.card")
    }
}

/// A section of the tab: its icon and name, then what's in it, on a leaf of paper.
private struct Card<Content: View>: View {
    let icon: String
    let title: String
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label(title, systemImage: icon).font(Look.head(.headline)).foregroundStyle(Look.ink)
            content
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Look.leaf, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
    }
}

/// What's going on, with how long so far: "Napping since 2:10pm", "25m".
private struct Status: View {
    let words: String
    let since: String
    let now: String

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(words).foregroundStyle(Look.ink)
            Text(Words.dur(max(1, Words.minutes(from: since, to: now) ?? 0)))
                .font(Look.printed(.title3)).foregroundStyle(Look.accent)
        }
        .accessibilityElement(children: .combine)
    }
}

/// The tap you came for: filled with Friday's ink, the card's width.
private struct Primary: View {
    let label: String
    var icon: String? = nil
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Label(label, systemImage: icon ?? "checkmark")
                .labelStyle(.titleAndIcon)
                .font(.body.weight(.semibold))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 4)
        }
        .buttonStyle(.borderedProminent)
        .tint(Look.accent)
    }
}

/// Another tap beside it: bordered.
private struct Secondary: View {
    let label: String
    var icon: String? = nil
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Group {
                if let icon { Label(label, systemImage: icon) } else { Text(label) }
            }
            .font(.body)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 4)
        }
        .buttonStyle(.bordered)
        .tint(Look.accent)
    }
}
