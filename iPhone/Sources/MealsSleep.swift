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
                .safeAreaInset(edge: .top, spacing: 0) { Banners(s: s, now: now) }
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
                if let next = s.sleepTap(at: now), let tap = Snapshot.Sleep.taps[next] {
                    Text(tap.ask).font(.body).foregroundStyle(Look.ink)
                    Primary(label: tap.button, icon: next == "bed" ? "moon" : next == "done" ? "laptopcomputer" : "sun.max") {
                        Task { await phone.sleepMark(next) }
                    }
                    if next == "done" {  // as the Mac's: straight to bed, from work
                        Secondary(label: "Going to bed") { Task { await phone.sleepMark("bed") } }
                    }
                } else {
                    Text(s.sleepQuiet(at: now)).font(.subheadline).foregroundStyle(.secondary)
                }
                Secondary(label: "Take a nap", icon: "bed.double") { Task { await phone.napStart() } }
            }
            let nights = (sleep.nights ?? []).filter { $0.bed != nil || $0.up != nil }
            if !nights.isEmpty {
                Divider().padding(.vertical, 4)
                Text("Recent nights").font(Look.head(.subheadline)).foregroundStyle(.secondary)
                ForEach(nights.prefix(7), id: \.date) { night in
                    Facts(name: Lists.dueDay(night.date, today: String(now.prefix(10))), width: 82,
                          what: [night.bed.map(s.words.clockTime), night.up.map(s.words.clockTime)].map { $0 ?? "—" }
                              .joined(separator: "–"),
                          how: night.sleptMin.map(Words.dur) ?? "")
                }
            }
        }
        .accessibilityIdentifier("sleep.card")
    }

    // MARK: meals

    private func mealsCard(_ meals: Snapshot.Meals, now: String) -> some View {
        let eaten = s.mealsToday(at: now)
        return Card(icon: "fork.knife", title: "Meals") {
            if let meal = meals.eating, let start = meal.start {
                Status(words: "Eating \(Snapshot.mealLabel(meal.kind, nth: meal.nth ?? 1).lowercased()) since \(s.words.clockTime(start))",
                       since: start, now: now)
                Primary(label: "Done eating", icon: "checkmark") { Task { await phone.mealEnd() } }
            } else {
                let next = s.mealTap(at: now)
                if let next {
                    Text("\(Snapshot.mealLabel(next))?").font(.body).foregroundStyle(Look.ink)
                    HStack(spacing: 10) {
                        Primary(label: "Eating now", icon: "fork.knife") { Task { await phone.mealStart(next) } }
                        Secondary(label: "Skip") { Task { await phone.mealSkip(next) } }
                    }
                }
                Text(next == nil ? "Eating now?" : "Eating something else?").font(.subheadline).foregroundStyle(.secondary)
                // in a row while they fit; larger, two by two, then one under another (23 Dec, the audit: Snack ran off)
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 8) { others(["breakfast", "lunch", "dinner", "snack"]) }
                    Grid(alignment: .leading, horizontalSpacing: 8, verticalSpacing: 8) {
                        GridRow { others(["breakfast", "lunch"]) }
                        GridRow { others(["dinner", "snack"]) }
                    }
                    VStack(alignment: .leading, spacing: 8) { others(["breakfast", "lunch", "dinner", "snack"]) }
                }
            }
            if !eaten.isEmpty {
                Divider().padding(.vertical, 4)
                Text("Today").font(Look.head(.subheadline)).foregroundStyle(.secondary)
                ForEach(Array(eaten.enumerated()), id: \.offset) { _, meal in
                    Facts(name: Snapshot.mealLabel(meal.kind, nth: meal.nth ?? 1), width: 110,
                          what: meal.skipped == true ? "skipped"
                              : meal.start.map { start in meal.end.map { s.words.span(start, $0) } ?? "since \(s.words.clockTime(start))" } ?? "",
                          how: meal.start.flatMap { start in meal.end.map { Words.dur(Words.minutes(from: start, to: $0) ?? 0) } } ?? "",
                          faint: meal.skipped == true)
                }
            }
        }
        .accessibilityIdentifier("meals.card")
    }

    private func others(_ kinds: [String]) -> some View {
        ForEach(kinds, id: \.self) { kind in
            Button(Snapshot.mealLabel(kind)) { Task { await phone.mealStart(kind) } }
                .buttonStyle(.bordered).tapFeedback()
                .font(.footnote)
                .lineLimit(1)
                .fixedSize()
        }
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
        .prominent().tapFeedback()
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
        .buttonStyle(.bordered).tapFeedback()
        .tint(Look.accent)
    }
}

/// A line of what was: its name, when, how long; in a row while it fits, else its name over the rest (13 Dec, the
/// review: at large type the name's column cut "Second dinner" off).
struct Facts: View {
    let name: String
    let width: CGFloat
    let what: String
    let how: String
    var faint = false

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack {
                Text(name).frame(width: width, alignment: .leading)
                rest
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(name)
                HStack { rest }
            }
        }
        .font(Look.printed(.footnote))
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private var rest: some View {
        Text(what).foregroundStyle(faint ? .secondary : .primary)
        Spacer(minLength: 8)
        Text(how).foregroundStyle(.secondary)
    }
}
