import SwiftUI

/// Which calendar an event is on, picked as Apple's Calendar picks it (11 Dec, the user: "there is no way to easily
/// change the clanedar of an event in friday (and also make this implementation inside the app replicating the way
/// that apple calendar has done it)"): your calendars by account, each in its color, a check by the one it's on; and
/// Only Friday, on no calendar. The same calendars the Mac's event editor offers.
struct CalendarPicker: View {
    @Environment(\.dismiss) var dismiss
    let s: Snapshot
    let current: String  // a target's id, "" only Friday
    let pick: (String) -> Void

    var body: some View {
        let targets = s.calendarTargets ?? []
        let accounts = targets.reduce(into: [String]()) { if !$0.contains(Self.account($1)) { $0.append(Self.account($1)) } }
        List {
            Group {
                ForEach(accounts, id: \.self) { account in
                    Section(account) {
                        ForEach(targets.filter { Self.account($0) == account }) { t in
                            row(t.id, t.name, Paint.color(t.color ?? "graphite"))
                        }
                    }
                }
                Section {
                    row("", "Only Friday", nil)
                } footer: {
                    Text("Kept in Friday, on none of your calendars.")
                }
            }
            .listRowBackground(Look.rows)
        }
        .inCard()
        .navigationTitle("Calendar")
        .navigationBarTitleDisplayMode(.inline)
    }

    /// The account a calendar is in, as Calendar heads its calendars: Google's by the address, the Mac's by its own.
    static func account(_ t: Snapshot.Target) -> String {
        t.account ?? (t.via == "google" ? "Google" : "On My Mac")
    }

    private func row(_ id: String, _ name: String, _ color: Color?) -> some View {
        Button {
            if id != current { pick(id) }
            dismiss()
        } label: {
            HStack(spacing: 12) {
                if let color {
                    Circle().fill(color).frame(width: 12, height: 12)
                } else {
                    Circle().strokeBorder(Color.secondary, lineWidth: 1.5).frame(width: 12, height: 12)
                }
                Text(name).foregroundStyle(Look.ink)
                Spacer()
                if id == current { Image(systemName: "checkmark").foregroundStyle(Look.accent).fontWeight(.semibold) }
            }
        }
        .accessibilityAddTraits(id == current ? .isSelected : [])
        .accessibilityIdentifier("calendar." + (id.isEmpty ? "only-friday" : id))
    }
}

/// The Calendar row, as Calendar shows it in an event: its calendar's color and name, tapped to pick another.
struct CalendarRow: View {
    let s: Snapshot
    let current: String  // a target's id, "" only Friday
    var body: some View {
        let target = s.calendarTargets?.first { $0.id == current }
        HStack(spacing: 8) {
            Text("Calendar").foregroundStyle(Look.ink)
            Spacer()
            if let target {
                Circle().fill(Paint.color(target.color ?? "graphite")).frame(width: 10, height: 10)
            }
            Text(target?.name ?? "Only Friday").foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }
}
