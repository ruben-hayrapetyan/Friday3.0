import SwiftUI

/// Try elsewhere on a block's card, as the Mac's (web/src/plan/Elsewhere.tsx; 17 Dec, the user chose it for the
/// phone): asked of Friday on your Mac, whose planner finds the cheapest other place; what it costs there rule by rule,
/// and Move there, which pins it there as a drag does. The card stays open.
struct TryElsewhere: View {
    @EnvironmentObject var phone: Phone
    let block: Snapshot.Block
    let s: Snapshot
    let now: String

    enum Looking: Equatable {
        case idle
        case looking
        case found(Elsewhere.Found)
        case said(String)
    }

    @State private var looking = Looking.idle

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button { Task { await look() } } label: {
                Label("Try elsewhere", systemImage: "arrow.left.arrow.right")
            }
            .buttonStyle(.bordered).tapFeedback()
            .disabled(looking == .looking)
            .accessibilityIdentifier("elsewhere")
            switch looking {
            case .idle:
                EmptyView()
            case .looking:
                HStack(spacing: 8) {
                    ProgressView()
                    Text("Looking for the cheapest other place…")
                }
                .font(.footnote).foregroundStyle(.secondary)
            case .found(let found):
                if let start = found.toStart {
                    place(found, start: start)
                } else {
                    Text(Elsewhere.nowhere(found)).font(.footnote).foregroundStyle(.secondary)
                }
            case .said(let words):
                Text(words).font(.footnote).foregroundStyle(.secondary)
            }
        }
    }

    private func place(_ found: Elsewhere.Found, start: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(Elsewhere.cost(found, s.words, today: Words.calendarDay(now))).font(.subheadline)
            ForEach(Array(Elsewhere.lines(found, rules: s.rules ?? [:]).enumerated()), id: \.offset) { _, line in
                HStack {
                    Text(line.0)
                    Spacer(minLength: 8)
                    Text(line.1).monospacedDigit().foregroundStyle(line.1.hasPrefix("+") ? Look.ink : Look.accent)
                }
                .font(.footnote)
            }
            Button("Move there") {
                let length = Words.minutes(from: block.start, to: block.end) ?? 0
                Task { await phone.move(block, to: start, Elsewhere.movedEnd(found, length: length)) }
                looking = .idle
            }
            .buttonStyle(.bordered).tapFeedback()
            .accessibilityIdentifier("elsewhere.move")
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Look.onCard, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    /// Asked of the Mac: a planner run, a few seconds on a big week; given up on after a minute and a half.
    private func look() async {
        looking = .looking
        switch await phone.ask("why_not", ["key": block.key], within: 90) {
        case .answer(let data):
            looking = (try? JSONDecoder.snake.decode(Elsewhere.Found.self, from: data)).map(Looking.found)
                ?? .said("Friday on your Mac answered in a way this app can't read. Update it from the App Store.")
        case .refused(let words):
            looking = .said(words)
        case .unanswered:
            looking = .said("Friday on your Mac didn't answer. Open it, then try again.")
        }
    }
}
