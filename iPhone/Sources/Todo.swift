import SwiftUI

/// To-do, as Things lists a day's work: a round box to tick, the title, when it's due beneath; in the Mac's sections by
/// when (Today, This week, Later, Someday, Ongoing, Waiting on), with a search over them all.
/// The phone's own way of listing To-do (ListView), kept on this iPhone: the Mac's To-do page's choice until you pick
/// your own here.
@MainActor
final class ListStore: ObservableObject {
    static let key = "friday.todoView"
    @Published var view: ListView {
        didSet { UserDefaults.standard.set(try? JSONEncoder().encode(view), forKey: Self.key) }
    }

    init() {
        view = UserDefaults.standard.data(forKey: Self.key).flatMap { try? JSONDecoder().decode(ListView.self, from: $0) } ?? ListView()
    }

    /// A grouping, sort or Show done of your own: from what's shown now (the Mac's, while following it), this changed.
    func choose(_ mac: Snapshot.TodoView?, _ change: (inout ListView) -> Void) {
        var own = view.effective(mac)
        own.sameAsMac = false
        change(&own)
        view = own
    }
}

struct TodoView: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @EnvironmentObject var lists: ListStore
    let s: Snapshot
    @State private var query = ""

    var body: some View {
        NavigationStack {
            let view = lists.view.effective(s.todoView)
            // by the clock, as the other tabs (23 Dec, the audit: left open overnight, "Tomorrow" was today)
            TimelineView(.periodic(from: .now, by: 30)) { context in
                list(view, now: Words.localNow(s.timezone, at: Clock.now(context.date)))
            }
            .sheet(item: $place.todo) { todo in
                TodoDetail(id: todo.id, s: phone.shown ?? s, now: Words.localNow(s.timezone, at: Clock.now())).toasted()
            }
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search to-dos")
            .pageTitle("To-do")
            .toolbar {
                ToolbarItemGroup(placement: .topBarTrailing) {  // both at the right: the page's name has the left
                    viewMenu(view)
                    Button { place.adding = .todo } label: { Image(systemName: "plus") }
                        .accessibilityLabel("Add a to-do")
                }
            }
        }
    }
}

extension TodoView {
    private func list(_ view: ListView, now: String) -> some View {
        let today = Words.calendarDay(now)
        let sections = s.todoGroups(view, today: today, now: now, query: query)
        return List {
            ForEach(sections, id: \.name) { section in
                Section {
                    ForEach(section.todos) { todo in
                        TodoRow(todo: todo, s: s, today: today, now: now) { place.todo = todo }
                    }
                } header: {
                    if !section.name.isEmpty {
                        Text(section.name).font(Look.head(.subheadline)).textCase(nil)
                            .foregroundStyle(section.red ? Look.due : .secondary)  // red: overdue, as the Mac's
                    }
                }
                .listRowBackground(Look.leaf)
            }
        }
        .listStyle(.insetGrouped)
        .onPaper()
        .safeAreaInset(edge: .top, spacing: 0) { Banners() }  // the sample's, iCloud's: on each tab
        .overlay {
            if sections.isEmpty {
                if query.isEmpty {
                    let empty = s.todoEmpty(view, today: today, now: now)
                    ContentUnavailableView {
                        Label(empty.title, systemImage: "checkmark.circle")
                    } description: {
                        if let words = empty.words { Text(words) }
                    } actions: {
                        if empty.showsOverdue {
                            Button("Show overdue") { lists.view.hideOverdue = false }.buttonStyle(.bordered).tapFeedback()
                        }
                    }
                } else {
                    ContentUnavailableView.search(text: query)
                }
            }
        }
    }

    /// How the list is grouped and sorted, in your Mac's To-do words; the same as your Mac's until you pick your own.
    @ViewBuilder func viewMenu(_ view: ListView) -> some View {
        Menu {
            Toggle("Same as my Mac", isOn: Binding(get: { lists.view.sameAsMac }, set: { lists.view.sameAsMac = $0 }))
            Picker("Group by", selection: Binding(get: { view.group }, set: { g in lists.choose(s.todoView) { $0.group = g } })) {
                ForEach(ListView.groups, id: \.self) { g in Text(TodoView.groupNames[g] ?? g).tag(g) }
            }
            .pickerStyle(.menu)
            if view.group != "Due" {  // the Due view goes by due, as the Mac's drawer
                Picker("Sort by", selection: Binding(get: { view.sort }, set: { o in lists.choose(s.todoView) { $0.sort = o } })) {
                    ForEach(ListView.sorts, id: \.self) { o in Text(o).tag(o) }
                }
                .pickerStyle(.menu)
            }
            Toggle("Show done", isOn: Binding(get: { view.showDone }, set: { on in lists.choose(s.todoView) { $0.showDone = on } }))
            Toggle("Hide overdue", isOn: Binding(get: { lists.view.hideOverdue }, set: { lists.view.hideOverdue = $0 }))
        } label: {
            Image(systemName: "line.3.horizontal.decrease.circle")
        }
        .accessibilityLabel("View")
        .accessibilityValue("\(TodoView.groupNames[view.group] ?? view.group), \(view.sort)\(view.sameAsMac && s.todoView != nil ? ", same as my Mac" : "")")
    }

    /// The Mac's words for each grouping: its To-do page's, and its drawer's Due.
    static let groupNames = ["Due": "Due", "When": "By when", "Tag": "By tag", "Kind": "By kind"]
}

struct TodoRow: View {
    @EnvironmentObject var phone: Phone
    let todo: Snapshot.Todo
    let s: Snapshot
    let today: String
    let now: String
    var open: () -> Void = {}  // tapped anywhere but its box: its card
    @State private var ticked = false

    /// Done today, listed under Show done: its box ticked, and a tap reopens it (13 Dec, the review: it marked it done
    /// again).
    var isDone: Bool { s.doneToday?.contains { $0.id == todo.id } ?? false }

    var body: some View {
        let sending = Phone.isSending(todo)
        let checked = ticked || isDone, stands = Lists.row(todo, done: checked, now: now)
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Button {
                if isDone {
                    Task { await phone.reopen(todo.id) }
                    return
                }
                guard !ticked else { return }  // tapped twice (24 Dec, the audit: "That's done already")
                ticked = true
                Task {
                    try? await Task.sleep(nanoseconds: 350_000_000)  // the tick seen, then gone (Things' beat)
                    await phone.done(todo.id)
                }
            } label: {
                Image(systemName: checked ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 21, weight: .light))
                    .foregroundStyle(checked ? Paint.of(todo, in: s) : Color.secondary)
                    .frame(minWidth: 44, minHeight: 44)  // a thumb's room
            }
            .buttonStyle(Pressable())
            .disabled(sending)
            .accessibilityLabel(isDone ? "Reopen \(todo.title)" : "Mark \(todo.title) done")
            VStack(alignment: .leading, spacing: 3) {
                Text(todo.title)
                    .strikethrough(checked)
                    .foregroundStyle(checked ? .secondary : .primary)
                    .lineLimit(2)
                // the kind's dot, on the caption's first line
                let mark = Text(Image(systemName: "circle.fill")).font(.system(size: 7)).baselineOffset(1.5)
                    .foregroundColor(Paint.of(todo, in: s))
                let dot = sending ? Text("") : Text("\(mark)  ")
                let words = Text(caption).font(.caption).foregroundColor(stands.overdue ? Look.due : .secondary)
                Text("\(dot)\(words)")
                if detailed {  // the Mac's two-line rows: how far it has come (17 Dec)
                    let (share, said) = Lists.progress(todo)
                    HStack(spacing: 8) {
                        Capsule().fill(Look.ink.opacity(0.08))
                            .overlay(alignment: .leading) {
                                GeometryReader { box in
                                    Capsule().fill(Paint.of(todo, in: s)).frame(width: box.size.width * share)
                                }
                            }
                            .frame(width: 80, height: 4)
                        Text(said).font(Look.printed(.caption2)).foregroundStyle(.secondary)
                    }
                    .padding(.top, 2)
                }
            }
            Spacer(minLength: 0)
            if let left = stands.left, !sending {
                Text(Words.dur(left)).font(Look.printed(.footnote)).foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 2)
        .contentShape(Rectangle())
        .onTapGesture { if !sending { open() } }
        // to VoiceOver: what it is, then how it stands; its box and its swipes as its actions (13 Dec, the review: it
        // was read as "Mark Essay draft done", and opened its card)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(todo.title)
        .accessibilityValue(isDone ? "Done" : [caption, detailed ? Lists.progress(todo).1 : "",
                                                todo.remainingMin.map { "\(Words.dur($0)) left" } ?? ""]
            .filter { !$0.isEmpty }.joined(separator: ", "))
        .accessibilityAddTraits(.isButton)
        .accessibilityHint("Opens it")
        .accessibilityActions {  // its swipes, when it has them (23 Dec, the audit: the Mac refused one still being sent)
            if !sending {
                Button(isDone ? "Reopen" : "Mark done") {
                    Task { isDone ? await phone.reopen(todo.id) : await phone.done(todo.id) }
                }
                if !isDone { Button("Start the timer") { Task { await phone.start(todo.id, todo.title) } } }
            }
        }
        .accessibilityIdentifier("todo.row")
        .swipeActions(edge: .leading) {
            if !sending && !isDone {
                Button { Task { await phone.start(todo.id, todo.title) } } label: { Label("Start", systemImage: "play.fill") }
                    .tint(Look.deepAccent)
            }
        }
        .swipeActions(edge: .trailing) {
            if !sending && isDone {
                Button { Task { await phone.reopen(todo.id) } } label: { Label("Reopen", systemImage: "arrow.uturn.backward") }
                    .tint(Look.deepAccent)
            } else if !sending {
                Button { Task { await phone.done(todo.id) } } label: { Label("Done", systemImage: "checkmark") }
                    .tint(Look.deepGreen)
            }
        }
    }

    /// Settings → Appearance → To-do rows: With progress (look todo_rows "Detailed"; the Mac's Rows, Two lines), how far each has come.
    private var detailed: Bool { Look.worn.todoRows == "Detailed" && !Phone.isSending(todo) && !isDone }

    private var caption: String {
        if Phone.isSending(todo) { return phone.sendingWords.long }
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
                    .onChange(of: typed) { was, now in  // Return adds it, as on the Mac (a line that grows has no submit)
                        let (text, adds) = Lists.typed(was, now)
                        if text != now { typed = text }
                        if adds { add() }
                    }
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
