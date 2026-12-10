import SwiftUI

/// To-do, as Things lists a day's work: a round box to tick, the title, when it's due beneath; in the Mac's sections by
/// when (Today, This week, Later, Someday, Ongoing, Waiting on), with a search over them all.
struct TodoView: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    let s: Snapshot
    @State private var query = ""

    var body: some View {
        NavigationStack {
            let now = Words.localNow(s.timezone, at: Clock.now())
            let today = s.words.planningDay(now)
            let sections = s.todoSections(today: today, query: query)
            List {
                ForEach(sections, id: \.name) { section in
                    Section {
                        ForEach(section.todos) { todo in TodoRow(todo: todo, s: s, today: today, now: now) }
                    } header: {
                        if !section.name.isEmpty { Text(section.name).font(Look.head(.subheadline)).textCase(nil) }
                    }
                    .listRowBackground(Look.leaf)
                }
            }
            .listStyle(.insetGrouped)
            .onPaper()
            .overlay {
                if sections.isEmpty {
                    if query.isEmpty {
                        ContentUnavailableView("Nothing to do", systemImage: "checkmark.circle",
                                               description: Text("Add a to-do with +, as you would on your Mac."))
                    } else {
                        ContentUnavailableView.search(text: query)
                    }
                }
            }
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search to-dos")
            .navigationTitle("To-do")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { place.adding = .todo } label: { Image(systemName: "plus") }
                        .accessibilityLabel("Add a to-do")
                }
            }
        }
    }
}

struct TodoRow: View {
    @EnvironmentObject var phone: Phone
    let todo: Snapshot.Todo
    let s: Snapshot
    let today: String
    let now: String
    @State private var ticked = false

    var body: some View {
        let sending = Phone.isSending(todo)
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Button {
                ticked = true
                Task {
                    try? await Task.sleep(nanoseconds: 350_000_000)  // the tick seen, then gone (Things' beat)
                    await phone.done(todo.id)
                }
            } label: {
                Image(systemName: ticked ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 21, weight: .light))
                    .foregroundStyle(ticked ? Paint.of(todo) : Color.secondary)
            }
            .buttonStyle(.plain)
            .disabled(sending)
            .accessibilityLabel("Mark \(todo.title) done")
            VStack(alignment: .leading, spacing: 3) {
                Text(todo.title)
                    .strikethrough(ticked)
                    .foregroundStyle(ticked ? .secondary : .primary)
                    .lineLimit(2)
                (sending ? Text("") : Text(Image(systemName: "circle.fill")).font(.system(size: 7)).baselineOffset(1.5)
                    .foregroundColor(Paint.of(todo)) + Text("  "))  // the kind's dot, on the caption's first line
                    + Text(caption).font(.caption).foregroundColor(overdue ? Look.now : .secondary)
            }
            Spacer(minLength: 0)
            if let left = todo.remainingMin, !sending {
                Text(Words.dur(left)).font(Look.printed(.footnote)).foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 2)
        .accessibilityElement(children: .combine)
        .swipeActions(edge: .leading) {
            if !sending {
                Button { Task { await phone.start(todo.id, todo.title) } } label: { Label("Start", systemImage: "play.fill") }
                    .tint(Look.accent)
            }
        }
        .swipeActions(edge: .trailing) {
            if !sending {
                Button { Task { await phone.done(todo.id) } } label: { Label("Done", systemImage: "checkmark") }
                    .tint(Paint.color("green"))
            }
        }
    }

    private var overdue: Bool { todo.due.map { $0 < now } ?? false }

    private var caption: String {
        if Phone.isSending(todo) { return "Sending to your Mac" }
        let kind = todo.preset ?? ""
        guard let due = todo.due else { return kind }
        let when = "due \(s.words.when(due, today: today))"
        return kind.isEmpty ? when : "\(kind) · \(when)"
    }
}

/// A to-do added as quick add reads it on the Mac ("Essay ~2h due fri"): typed here, sent as typed.
struct AddSheet: View {
    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    @State private var typed = ""
    @FocusState private var focused: Bool

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 10) {
                TextField("Add a to-do…", text: $typed, axis: .vertical)
                    .font(.title3)
                    .focused($focused)
                    .autocorrectionDisabled()  // quick add's shorthand ("~20m", "hw 3 due fri") stays as typed
                    .submitLabel(.done)
                    .onSubmit(add)
                    .accessibilityIdentifier("todo.add")
                Text("Type it as on your Mac: “Essay ~2h due fri” is two hours of essay, due Friday.")
                    .font(.footnote).foregroundStyle(.secondary)
                Spacer(minLength: 0)
            }
            .padding(20)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add", action: add).disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .navigationTitle("New to-do")
            .navigationBarTitleDisplayMode(.inline)
            .onAppear { focused = true }
        }
    }

    private func add() {
        let words = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        dismiss()
        Task { await phone.add(words) }
    }
}
