import SwiftUI

/// Other ways being found, kept while their sheet is closed (the Mac's finding.ts store): asked of Friday on your Mac
/// one seed at a time until two unlike your plan and each other come back, or the seeds run out, or you stop.
@MainActor
final class WaysFinder: ObservableObject {
    @Published private(set) var finding: OtherWays.Finding?
    private var search: Task<Void, Never>?

    /// Two other ways, afresh: each asked of the Mac in turn (a planner run, half a minute or so on a full term).
    func plan(with phone: Phone) {
        search?.cancel()
        let begun = OtherWays.Finding(began: Date(), lastSeconds: finding?.lastSeconds)
        finding = begun
        search = Task { [weak self] in
            var seed = 1
            while let f = self?.finding, f.state == .planning, seed <= f.tries, !Task.isCancelled {
                let asked = await phone.ask("other_way", ["seed": seed], within: 240)
                guard !Task.isCancelled, let now = self?.finding else { return }
                switch asked {
                case .answer(let data):
                    if let one = try? JSONDecoder.snake.decode(OtherWays.OneWay.self, from: data) {
                        self?.finding = now.found(one.way, tries: one.tries, wanted: one.wanted, now: Date())
                    } else {
                        self?.finding = now.failed("Friday on your Mac answered in a way this app can't read. Update it from the App Store.")
                    }
                case .refused(let words):
                    self?.finding = now.failed(words)
                case .unanswered:
                    self?.finding = now.failed("Friday on your Mac didn't answer. Open it, then try again.")
                }
                seed += 1
            }
        }
    }

    /// Stop planning; the ways found so far stay.
    func stop() {
        search?.cancel()
        finding = finding?.stopped()
    }

    /// A way picked: the next look plans afresh, from the plan it made.
    func clear() {
        search?.cancel()
        finding = nil
    }
}

/// Other ways, as the Mac's dialog (web/src/plan/OtherWays.tsx; 17 Dec, the user chose them for the phone): each way a
/// card as it comes, with how it differs, its hours, sittings and what would be late, the next seven days at a
/// glance, and Pick this, which plans the week its way.
struct OtherWaysSheet: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var ways: WaysFinder
    @Environment(\.dismiss) var dismiss
    let s: Snapshot

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 1)) { context in
                let f = ways.finding
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        Text("Other ways").font(Look.head(.title))
                        if let f {
                            let said = OtherWays.heading(f, now: context.date)
                            Text(said.0).foregroundStyle(f.state == .planning ? Color.secondary : Look.ink)
                            if let note = said.1 { Text(note).font(.footnote).foregroundStyle(.secondary) }
                            let from = OtherWays.stripFrom(f.ways, today: Words.calendarDay(Words.localNow(s.timezone, at: Clock.now())))
                            ForEach(Array(OtherWays.slots(f, now: context.date).enumerated()), id: \.offset) { n, slot in
                                if let way = slot.way {
                                    card(way, n: n + 1, from: from)
                                } else {
                                    HStack(spacing: 8) {
                                        if f.state == .planning && slot.line != "Next" { ProgressView() }
                                        Text(slot.line).font(Look.printed(.footnote)).foregroundStyle(.secondary)
                                    }
                                    .padding(12)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .background(Look.onCard, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                                }
                            }
                        }
                    }
                    .padding(20)
                }
                .background(Look.card)
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    if ways.finding?.state == .planning {
                        Button("Stop") { ways.stop() }.tapFeedback()
                    } else {
                        Button("Plan again") { ways.plan(with: phone) }.tapFeedback()
                    }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() }.tapFeedback() }
            }
        }
        .onAppear { if OtherWays.stale(ways.finding, now: Date()) { ways.plan(with: phone) } }
    }

    private func card(_ way: OtherWays.Way, n: Int, from: Int) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Way \(n)").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            Text(way.summary).font(.body)
            HStack(spacing: 6) {
                ForEach(OtherWays.tags(way), id: \.self) { tag in
                    Text(tag).font(.caption.weight(.medium))
                        .foregroundStyle(tag.hasSuffix(" late") && tag != "nothing late" ? Look.due : Look.ink)
                        .padding(.horizontal, 8).padding(.vertical, 3)
                        .background(Look.ink.opacity(0.06), in: Capsule())
                }
            }
            WaySevenDays(way: way, s: s, start: from)
            Button("Pick this") {
                Task { await phone.pick(way) }
                ways.clear()
                dismiss()
            }
            .prominent().tapFeedback()
            .accessibilityIdentifier("way.pick")
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Look.onCard, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    }
}

/// The next seven days of a way, from `start` (OtherWays.stripFrom: 8am, or earlier) to midnight, as the Mac's card draws them: each block a bar in its paint.
struct WaySevenDays: View {
    let way: OtherWays.Way
    let s: Snapshot
    let start: Int

    var body: some View {
        let today = Words.calendarDay(Words.localNow(s.timezone, at: Clock.now()))
        let span = Double(1440 - start)
        let days = (0..<7).compactMap { Words.adding($0, to: today) }
        HStack(alignment: .top, spacing: 3) {
            ForEach(days, id: \.self) { day in
                VStack(spacing: 2) {
                    Text(String(Words.weekday(day).prefix(2))).font(.system(size: 9)).foregroundStyle(.secondary)
                    GeometryReader { box in
                        ZStack(alignment: .top) {
                            RoundedRectangle(cornerRadius: 3).fill(Look.ink.opacity(0.05))
                            ForEach(way.blocks.filter { Words.calendarDay($0.start) == day }, id: \.key) { b in
                                let from = Double(max(start, Day.minutes(b.start, on: day) ?? start) - start) / span
                                let to = Double(min(1440, Day.minutes(b.end, on: day) ?? 1440) - start) / span
                                RoundedRectangle(cornerRadius: 1.5).fill(Paint.of(b, in: s))
                                    .frame(height: max(2, box.size.height * (to - from)))
                                    .offset(y: box.size.height * from)
                            }
                        }
                    }
                    .frame(height: 56)
                }
                .frame(maxWidth: .infinity)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("The next seven days, this way")
    }
}
