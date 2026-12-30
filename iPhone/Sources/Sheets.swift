import SwiftUI

/// The phone's own Show switches, kept on this iPhone (the Mac's are kept on the Mac).
@MainActor
final class ShowStore: ObservableObject {
    static let key = "friday.showing"
    @Published var showing: Showing {
        didSet { UserDefaults.standard.set(try? JSONEncoder().encode(showing), forKey: Self.key) }
    }

    init() {
        showing = UserDefaults.standard.data(forKey: Self.key).flatMap { try? JSONDecoder().decode(Showing.self, from: $0) }
            ?? Showing()
    }
}

/// What the calendar draws, as the Mac's Plan page has its Show (web/src/plan/PlanPage.tsx), laid out as Calendar's
/// Calendars: Friday's plan and its past, what the filter hides, and each calendar with its paint, switched on or off
/// with a tap. Only this iPhone's calendar changes, never the plan.
struct ShowSheet: View {
    @EnvironmentObject var store: ShowStore
    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    let s: Snapshot
    let today: String
    @State private var height = PresentationDetent.medium

    /// Settings (26 Dec, the user: "don't show this without a mac"): with a Mac whose Friday answers it.
    private var pages: Bool { !phone.sample && s.pages == true }

    var body: some View {
        NavigationStack {
            List {
                Group {
                    Section {
                        Toggle(isOn: $store.showing.plan) {
                            Label {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("Friday's plan")
                                    Text("The time Friday gave your to-dos").font(.caption).foregroundStyle(.secondary)
                                }
                            } icon: { FridayRing(size: 18) }
                        }
                        Toggle(isOn: Binding(get: { store.showing.pastPlan ?? s.showPastPlan ?? true },
                                             set: { store.showing.pastPlan = $0 })) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Friday's past plan")
                                Text("Off: only when you worked").font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        .disabled(!store.showing.plan)
                        if let filter = s.filter {
                            Toggle(filter, isOn: $store.showing.filtered)
                        }
                    } header: {
                        if !phone.sample {  // always here; on the calendar only as it changes (26 Dec, the user)
                            Text("As your Mac planned it at \(s.words.startWhen(s.made, today: today))").font(.footnote).textCase(nil)
                                .accessibilityIdentifier("show.planned")
                        }
                    } footer: {
                        Text("What the calendar draws. It never changes the plan.")
                    }
                    if pages {
                        Section {
                            NavigationLink {
                                PagesView(pages: phone.pages, today: today).onAppear { height = .large }
                            } label: {
                                Label {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text("Settings").foregroundStyle(Look.ink)
                                        Text("Look, calendars, hours").font(.caption).foregroundStyle(.secondary)
                                    }
                                } icon: { Image(systemName: "gearshape").foregroundStyle(Look.accent) }
                            }
                            .accessibilityIdentifier("eye.settings")
                        }
                    }
                    Section {
                        calendarRow(name: "Only Friday", paint: nil, hint: "Events not saved to a calendar",
                                    on: store.showing.onlyFriday) { store.showing.calendars[""] = !store.showing.onlyFriday }
                        ForEach(s.calendars ?? []) { calendar in
                            let on = store.showing.isOn(calendar)
                            calendarRow(name: calendar.name, paint: calendar.color,
                                        hint: calendar.hidden == true ? "Hidden on your Mac" : nil, on: on) {
                                store.showing.calendars[calendar.name] = !on
                            }
                        }
                    } header: {
                        Text("Calendars").font(Look.head(.subheadline)).textCase(nil)
                    } footer: {
                        Text("Only on this iPhone: Friday on your Mac keeps its own Show.")
                    }
                }
                .listRowBackground(Look.rows)
            }
            .onPaper(Look.card)
            .navigationTitle("Show")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    let all = (s.calendars ?? []).allSatisfy { store.showing.isOn($0) } && store.showing.onlyFriday
                    Button(all ? "Hide All" : "Show All") {
                        store.showing.calendars[""] = !all
                        for calendar in s.calendars ?? [] { store.showing.calendars[calendar.name] = !all }
                    }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
        .presentationDetents([.medium, .large], selection: $height)
        .asCard(Look.desk)
        .onAppear { if pages { phone.warmPages(today: today) } }
    }

    /// A calendar, as Calendar's list has it: its paint as a ticked circle while it shows, an empty one while it doesn't.
    private func calendarRow(name: String, paint: String?, hint: String?, on: Bool, flip: @escaping () -> Void) -> some View {
        Button(action: flip) {
            HStack(spacing: 12) {
                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 22))
                    .foregroundStyle(paint.map(Paint.color) ?? Look.accent)
                VStack(alignment: .leading, spacing: 2) {
                    Text(name).foregroundStyle(Look.ink)
                    if let hint { Text(hint).font(.caption).foregroundStyle(.secondary) }
                }
                Spacer(minLength: 0)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(Pressable())
        .accessibilityLabel(name)
        .accessibilityValue(on ? "shown" : "hidden")
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier("show.calendar")
    }
}

/// A new event, as Calendar's New Event and the Mac's new-event pane have it: a title and where, all day or its times,
/// how it repeats, notes. Times in the Mac's zone, as its calendar keeps them.
struct EventSheet: View {
    @EnvironmentObject var phone: Phone
    @Environment(\.dismiss) var dismiss
    let s: Snapshot
    @State var draft: EventDraft
    var editing: Snapshot.Event? = nil  // an event's details changed, as the Mac's event editor saves them (12 Dec)
    @FocusState private var titled: Bool

    var body: some View {
        let zone = TimeZone(identifier: s.timezone) ?? .current
        NavigationStack {
            Form {
                Group {
                    Section {
                        TextField("Title", text: $draft.title).focused($titled).accessibilityIdentifier("event.title")
                        TextField("Location", text: $draft.location)
                    }
                    Section {
                        Toggle("All-day", isOn: Binding(get: { draft.allDay }, set: { draft.setAllDay($0) }))
                        DatePicker("Starts", selection: moment(\.start, zone: zone, moves: true),
                                   displayedComponents: draft.allDay ? [.date] : [.date, .hourAndMinute])
                        DatePicker("Ends", selection: moment(\.end, zone: zone, moves: false),
                                   displayedComponents: draft.allDay ? [.date] : [.date, .hourAndMinute])
                        if let wrong = draft.wrongTimes {
                            Text(wrong).font(.footnote).foregroundStyle(.secondary).accessibilityIdentifier("event.wrong")
                        }
                        if s.alerts == true {  // its alert, as Calendar's row (21 Dec, approved: UI/goals-4-2/notifications.html)
                            Picker("Alert", selection: $draft.alert) {
                                ForEach(EventDraft.alertChoices(draft.alert, allDay: draft.allDay), id: \.self) { minutes in
                                    Text(s.words.alert(minutes, allDay: draft.allDay)).tag(minutes)
                                }
                            }
                            .accessibilityIdentifier("event.alert")
                        }
                    }
                    .environment(\.timeZone, zone)
                    Section {  // where it's saved, as Calendar's New Event asks (the Mac's "New events go to" unless you pick)
                        if let words = editing.flatMap(s.calendarWords) {  // it can't be moved here: where it is, as its card says
                            LabeledContent("Calendar", value: words)
                        } else {
                            NavigationLink {
                                CalendarPicker(s: s, current: draft.calendar ?? s.newEventsTo ?? "") { draft.calendar = $0 }
                            } label: {
                                CalendarRow(s: s, current: draft.calendar ?? s.newEventsTo ?? "")
                            }
                            .accessibilityIdentifier("calendar.row")
                        }
                    }
                    if editing == nil {  // a new one's repeat; an event's own is changed on your Mac
                        Section {
                            Picker("Repeat", selection: $draft.every) {
                                ForEach(draft.repeatChoices, id: \.value) { Text($0.label).tag($0.value) }
                            }
                        }
                    }
                    Section {
                        TextField("Notes", text: $draft.notes, axis: .vertical).lineLimit(3...8)
                    }
                }
                .listRowBackground(Look.rows)
            }
            .onPaper(Look.card)
            .navigationTitle(editing == nil ? "New event" : "Edit event")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(editing == nil ? "Add" : "Save") {
                        let made = draft
                        dismiss()
                        Task {
                            guard let e = editing else { return await phone.addEvent(made) }
                            let was = s.calendarTargets?.first { $0.name == e.calendar }?.id ?? ""
                            await phone.editEvent(e, title: made.title.trimmingCharacters(in: .whitespaces), start: made.start,
                                                  end: made.end, location: made.location, notes: made.notes, alert: made.alert,
                                                  calendar: s.movable(e) && made.calendar != was ? made.calendar : nil)
                        }
                    }
                    .disabled(!draft.valid)
                }
            }
            .onAppear { titled = editing == nil }
        }
        .asCard()
    }

    /// A date picker's moment for one of the draft's times: all day, the day it covers (the end is the day before the
    /// next midnight); moving the start moves the end with it.
    private func moment(_ field: WritableKeyPath<EventDraft, String>, zone: TimeZone, moves: Bool) -> Binding<Date> {
        Binding(get: {
            let local = draft.allDay && !moves ? Words.shifted(draft[keyPath: field], by: -1440) : draft[keyPath: field]
            return Words.date(local, in: s.timezone) ?? Date()
        }, set: { picked in
            var local = Words.localNow(s.timezone, at: picked)
            if draft.allDay {
                local = "\(local.prefix(10))T00:00"
                if !moves { local = Words.shifted(local, by: 1440) }
            }
            if moves { draft.move(to: local) } else { draft[keyPath: field] = local }
        })
    }
}
