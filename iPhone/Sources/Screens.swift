import SwiftUI

/// The four places, as iPhone apps have them: a tab each. Seven or fewer (UI principles §3); Inbox wears its count.
struct RootView: View {
    @EnvironmentObject var phone: Phone
    let linked: Bool

    var body: some View {
        Group {
            if let shown = phone.shown {
                TabView {
                    TodayView(s: shown).tabItem { Label("Today", systemImage: "sun.max") }
                    WeekView(s: shown).tabItem { Label("Week", systemImage: "calendar") }
                    TodoView(s: shown).tabItem { Label("To-do", systemImage: "checklist") }
                    InboxView(s: shown)
                        .tabItem { Label("Inbox", systemImage: "tray") }
                        .badge(shown.badge)
                }
                .overlay(alignment: .bottom) { Toast().padding(.bottom, 56) }
            } else if phone.looked || !linked {
                NoMacView()
            } else {
                ProgressView("Looking for Friday on your Mac…")
            }
        }
    }
}

// MARK: - Today

struct TodayView: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 30)) { context in
                let now = Words.localNow(s.timezone, at: Clock.now(context.date))
                let today = s.words.planningDay(now)
                List {
                    Banners(s: s, now: now)
                    Section { NowCard(s: s, now: now) }
                    Section("Today") {
                        let rows = s.day(today)
                        if rows.isEmpty { Text("Nothing planned.").foregroundStyle(.secondary) }
                        ForEach(rows) { block in BlockRow(block: block, s: s, today: today, past: block.end <= now) }
                    }
                }
                .navigationTitle(Words.dayLabel(today))
            }
        }
    }
}

/// What's on now, as the Mac's Now bar says it (web/src/now/Dock.tsx): the timer, else the block at this time, else
/// free time until the next.
struct NowCard: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    let now: String

    var body: some View {
        let w = s.words
        let today = w.planningDay(now)
        if let timer = s.timer, let item = timer.itemId {
            VStack(alignment: .leading, spacing: 10) {
                Text("Timing").font(.caption).foregroundStyle(.secondary)
                Text(timer.title ?? "").font(.title3.weight(.semibold)).accessibilityIdentifier("now.title")
                if let started = timer.started {
                    Text("since \(w.clockTime(started)) · \(Words.dur(max(0, Words.minutes(from: started, to: now) ?? 0)))")
                        .font(.subheadline).foregroundStyle(.secondary).monospacedDigit()
                }
                HStack {
                    Button("Done") { Task { await phone.stop(done: true) } }
                        .buttonStyle(.borderedProminent)
                        .accessibilityLabel("Stop the timer and mark it done")
                    Button("Pause") { Task { await phone.stop(done: false) } }
                        .buttonStyle(.bordered)
                        .accessibilityLabel("Pause the timer")
                }
                .accessibilityElement(children: .contain)
                .id(item)
            }
            .padding(.vertical, 4)
        } else if let block = s.day(today).first(where: { $0.start <= now && now < $0.end }) {
            VStack(alignment: .leading, spacing: 10) {
                Text("Now · \(w.span(block.start, block.end))").font(.caption).foregroundStyle(.secondary)
                Text(block.title).font(.title3.weight(.semibold)).accessibilityIdentifier("now.title")
                if !block.isFixed {
                    HStack {
                        Button("Start") { Task { await phone.start(block.itemId, block.title) } }
                            .buttonStyle(.borderedProminent)
                            .accessibilityLabel("Start the timer")
                        Button("Done") { Task { await phone.done(block.itemId) } }
                            .buttonStyle(.bordered)
                            .accessibilityLabel("Mark it done")
                    }
                }
            }
            .padding(.vertical, 4)
        } else {
            let next = s.day(today).first { $0.start > now }
            VStack(alignment: .leading, spacing: 6) {
                Text(next.map { "Free until \(w.when($0.start, today: today))" } ?? "Free for the rest of today")
                    .font(.title3.weight(.semibold))
                    .accessibilityIdentifier("now.title")
                Text("Nothing needs this time. It's yours.").font(.subheadline).foregroundStyle(.secondary)
            }
            .padding(.vertical, 4)
        }
    }
}

/// A block: its time, its title, its kind's color beside the words; swipe for what the phone may do with it.
struct BlockRow: View {
    @EnvironmentObject var phone: Phone
    let block: Snapshot.Block
    let s: Snapshot
    let today: String
    var past = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            RoundedRectangle(cornerRadius: 2).fill(Paint.of(block)).frame(width: 4, height: 16)
            Text(s.words.span(block.start, block.end))
                .font(.subheadline).monospacedDigit().foregroundStyle(.secondary)
                .lineLimit(1).minimumScaleFactor(0.75)
                .frame(width: 112, alignment: .leading)  // "10:10–11:25am": every title starts in one place
            Text(block.title).lineLimit(2)
            Spacer(minLength: 0)
        }
        .opacity(past ? 0.5 : 1)
        .accessibilityElement(children: .combine)
        .swipeActions(edge: .trailing) {
            if !block.isFixed && !past {
                Button("Skip") { Task { await phone.skip(block) } }.tint(.gray)
                Button("Done") { Task { await phone.done(block.itemId) } }.tint(.green)
            }
        }
        .swipeActions(edge: .leading) {
            if !block.isFixed && !past {
                Button("Start") { Task { await phone.start(block.itemId, block.title) } }.tint(.accentColor)
            }
        }
    }
}

// MARK: - Week

struct WeekView: View {
    let s: Snapshot

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 60)) { context in
                let now = Words.localNow(s.timezone, at: Clock.now(context.date))
                let today = s.words.planningDay(now)
                List {
                    ForEach((0..<7).compactMap { Words.adding($0, to: today) }, id: \.self) { day in
                        Section(day == today ? "Today · \(Words.dayLabel(day))" : Words.dayLabel(day)) {
                            let rows = s.day(day)
                            if rows.isEmpty { Text("Nothing planned.").foregroundStyle(.secondary) }
                            ForEach(rows) { block in BlockRow(block: block, s: s, today: today, past: block.end <= now) }
                        }
                    }
                }
                .navigationTitle("Week")
            }
        }
    }
}

// MARK: - To-do

struct TodoView: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    @State private var typed = ""
    @FocusState private var adding: Bool

    var body: some View {
        NavigationStack {
            List {
                Section {
                    TextField("Add a to-do…", text: $typed)
                        .focused($adding)
                        .autocorrectionDisabled()  // quick add's shorthand ("~20m", "hw 3 due fri") stays as typed
                        .submitLabel(.done)
                        .onSubmit {
                            let words = typed
                            typed = ""
                            Task { await phone.add(words) }
                        }
                        .accessibilityIdentifier("todo.add")
                }
                Section {
                    let today = s.words.planningDay(Words.localNow(s.timezone, at: Clock.now()))
                    let list = s.todoList
                    if list.isEmpty { Text("Nothing to do.").foregroundStyle(.secondary) }
                    ForEach(list) { todo in TodoRow(todo: todo, s: s, today: today) }
                }
            }
            .navigationTitle("To-do")
        }
    }
}

struct TodoRow: View {
    @EnvironmentObject var phone: Phone
    let todo: Snapshot.Todo
    let s: Snapshot
    let today: String

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            RoundedRectangle(cornerRadius: 2).fill(Paint.of(todo)).frame(width: 4, height: 16)
            VStack(alignment: .leading, spacing: 2) {
                Text(todo.title).lineLimit(2)
                Text(caption).font(.caption).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .combine)
        .swipeActions(edge: .trailing) {
            if !Phone.isSending(todo) {
                Button("Done") { Task { await phone.done(todo.id) } }.tint(.green)
            }
        }
        .swipeActions(edge: .leading) {
            if !Phone.isSending(todo) {
                Button("Start") { Task { await phone.start(todo.id, todo.title) } }.tint(.accentColor)
            }
        }
    }

    private var caption: String {
        if Phone.isSending(todo) { return "Sending to your Mac" }
        let due = todo.due.map { "due \(s.words.when($0, today: today))" }
        let left = todo.remainingMin.map { Words.dur($0) }
        return [due, left].compactMap { $0 }.joined(separator: " · ")
    }
}

// MARK: - Inbox

struct InboxView: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot

    var body: some View {
        NavigationStack {
            List {
                if s.decisions.isEmpty { Text("Nothing waiting.").foregroundStyle(.secondary) }
                ForEach(s.decisions) { decision in
                    Section { DecisionCard(decision: decision, s: s) }
                }
            }
            .navigationTitle("Inbox")
        }
    }
}

/// A question only you can answer, with the Mac's answers (web/src/inbox/Decisions.tsx) where the phone may give
/// them; the rest are answered on the Mac.
struct DecisionCard: View {
    @EnvironmentObject var phone: Phone
    let decision: Snapshot.Decision
    let s: Snapshot

    var body: some View {
        let today = s.words.planningDay(Words.localNow(s.timezone, at: Clock.now()))
        VStack(alignment: .leading, spacing: 10) {
            Text(decision.title).font(.headline)
            ForEach(decision.late, id: \.itemId) { item in
                HStack(alignment: .firstTextBaseline) {
                    Text(item.title)
                    Spacer()
                    Text(lateWords(item, today: today)).font(.caption).foregroundStyle(.secondary).monospacedDigit()
                }
            }
            if let detail = decision.detail, !detail.isEmpty {
                Text(detail).font(.subheadline).foregroundStyle(.secondary)
            }
            switch decision.kind {
            case "late":
                Button("Leave it late") { Task { await phone.leaveLate(decision) } }.buttonStyle(.bordered)
                Text("Friday on your Mac shows the options.").font(.caption).foregroundStyle(.secondary)
            case "lock":
                HStack {
                    Button("Let it move") { Task { await phone.letMove(decision) } }.buttonStyle(.borderedProminent)
                    Button("Keep it") { Task { await phone.keepLock(decision) } }.buttonStyle(.bordered)
                }
            default:
                Text("Answer this in Friday on your Mac.").font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 4)
    }

    private func lateWords(_ item: Snapshot.LateItem, today: String) -> String {
        let due = item.due.map { "due \(s.words.when($0, today: today)), " } ?? ""
        return due + (item.planned == false ? "not planned" : "about \(Words.lateBy(item.hours ?? 0)) late")
    }
}

// MARK: - what's around the screens

struct NoMacView: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Image(systemName: "laptopcomputer").font(.system(size: 40)).foregroundStyle(.secondary)
            Text("Friday lives on your Mac").font(.title2.weight(.semibold))
            Text("Friday on your iPhone shows what Friday on your Mac plans, through your iCloud. Open Friday on a Mac signed into this iCloud, and your day shows here.")
                .foregroundStyle(.secondary)
        }
        .padding(28)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
    }
}

/// Said only when it matters: iCloud out of reach, a newer Mac, a snapshot from a while ago.
struct Banners: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    let now: String

    var body: some View {
        if !phone.reachable {
            Text("Can't reach iCloud. What you change waits here and goes when it's back.").font(.footnote)
        }
        if phone.newerMac {
            Text("Friday on your Mac is newer than this app. Update it to see your latest plan.").font(.footnote)
        }
        if let age = Words.minutes(from: s.made, to: now), age >= 15 {
            Text("As your Mac planned it at \(s.words.when(s.made, today: s.words.planningDay(now))).")
                .font(.footnote).foregroundStyle(.secondary)
        }
    }
}

/// What came of a change, in Friday's words, with Undo when it can be undone.
struct Toast: View {
    @EnvironmentObject var phone: Phone

    var body: some View {
        if let said = phone.said {
            HStack(spacing: 12) {
                Text(said.message).font(.subheadline).lineLimit(3)
                Spacer(minLength: 0)
                if said.undo != nil {
                    Button("Undo") { Task { await phone.undo(said) } }.font(.subheadline.weight(.semibold))
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 12)
            .background(.thickMaterial, in: RoundedRectangle(cornerRadius: 12))
            .padding(.horizontal, 12)
            .accessibilityIdentifier("toast")
            .task(id: said.message) {
                try? await Task.sleep(nanoseconds: 6_000_000_000)
                phone.dismiss()
            }
        }
    }
}
