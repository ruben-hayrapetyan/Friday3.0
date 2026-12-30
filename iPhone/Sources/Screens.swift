import SwiftUI

/// Three places, as a calendar app has them: the calendar, To-do and the Inbox with its count; what's on now docked
/// over them all.
struct RootView: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    let linked: Bool

    var body: some View {
        // the phone's look, worn before anything draws: its ink, theme and blocks; a new one draws everything again
        let _ = Look.wear(phone.shown?.look)
        Group {
            if ProcessInfo.processInfo.environment["FRIDAY_GLANCES"] != nil, let shown = phone.shown {
                GlancePreview(s: shown)  // the glances, drawn here for the screen tests (20 Dec)
            } else {
                content
            }
        }
            .id(place.drawn(in: Look.worn))
            .tint(Look.accent)  // Friday's ink for what you tap: red is kept for now and overdue
            .background(WindowTheme(dark: Ink.dark(Look.worn.theme)))
            .onOpenURL { url in open(url) }
    }

    private func open(_ url: URL) {
        guard let link = GlanceLink(url) else { return }
        place.follow(link, today: Words.calendarDay(Words.localNow(phone.shown?.timezone ?? TimeZone.current.identifier, at: Clock.now())))
    }

    @ViewBuilder private var content: some View {
        if let shown = phone.shown {
            tabs(shown)
                .sheet(isPresented: $place.nowOpen) { NowSheet(s: shown).toasted() }
                .sheet(isPresented: $place.otherWays) { OtherWaysSheet(s: shown).toasted().asCard() }
                .sheet(item: $place.breakOpen) { open in
                    BreakDaySheet(date: open.id).presentationDetents([.medium, .large]).toasted().asCard()
                }
                .overlay(alignment: .bottom) { Toast().padding(.bottom, 132) }
                .sheet(item: $place.adding) { adding in
                    switch adding {
                    case .todo:
                        // as tall as it needs: large type clipped a fixed one (13 Dec, the review)
                        AddSheet().presentationDetents([.medium, .large]).presentationDragIndicator(.visible).asCard()
                    case .event(let day, let at):
                        EventSheet(s: shown, draft: at.map(EventDraft.at)
                                   ?? EventDraft.on(day, now: Words.localNow(shown.timezone, at: Clock.now())))
                    }
                }
        } else if phone.newerMac || phone.unreadable {  // never "Friday lives on your Mac" when it's this app that's old
            NoMacView(heading: "Update Friday on your iPhone",
                      words: phone.newerMac ? "Friday on your Mac is newer than this app, so the app can't show its plan."
                                            : "This app can't read the plan your Mac sent.",
                      next: "Update it from the App Store, then open it again. Until then, the sample week shows how it works.")
        } else if phone.looked || !linked || phone.iCloud != nil || phone.failed != nil {
            // nothing read: why, when something's wrong (13 Dec, the review: a first read that failed looked forever)
            NoMacView(said: Phone.firstWords(iCloud: phone.iCloud, failed: phone.failed))
        } else {
            LookingView()
        }
    }

    @ViewBuilder
    private func tabs(_ shown: Snapshot) -> some View {
        let tabs = TabView(selection: $place.tab) {
            CalendarView(s: shown)
                .tabItem { Label("Calendar", systemImage: "calendar") }
                .tag(Place.Tab.calendar)
            TodoView(s: shown)
                .tabItem { Label("To-do", systemImage: "checklist") }
                .tag(Place.Tab.todo)
            if let name = shown.mealsSleepTab {  // only what you track (11 Dec: "if i have it selected")
                MealsSleepView(s: shown)
                    .tabItem { Label(name, systemImage: shown.mealsSleepIcon) }
                    .tag(Place.Tab.mealsSleep)
            }
            InboxView(s: shown)
                .tabItem { Label("Inbox", systemImage: "tray") }
                .badge(shown.badge)
                .tag(Place.Tab.inbox)
        }
        tabs.tabViewBottomAccessory { NowBar(s: shown) }
    }
}

extension View {
    /// A page's name: large, at the left of its buttons' row, and there as you scroll, the same on To-do, Meals & sleep
    /// and the Inbox (30 Dec, "besides the buttons": UI/iphone-titles; two were large and one small). The calendar's is
    /// its month. Placed in the row as the buttons are: the system's own (`.inlineLarge`) turns small, in the middle, once
    /// you scroll.
    func pageTitle(_ name: String) -> some View {
        navigationTitle(name)
            .toolbarTitleDisplayMode(.inline)
            .toolbar(removing: .title)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Text(name).font(Look.pageName).foregroundStyle(Look.ink).lineLimit(1).fixedSize()
                        .accessibilityAddTraits(.isHeader)
                }
                .sharedBackgroundVisibility(.hidden)  // words on the page, not a button on glass
            }
    }
}

/// The theme, on Friday's window: dark, light, or the phone's own. Said to SwiftUI instead (`preferredColorScheme`), a sheet
/// already open went dark but never back to the phone's own, and the theme is chosen in one (29 Dec).
private struct WindowTheme: UIViewRepresentable {
    let dark: Bool?

    final class Setter: UIView {
        var style = UIUserInterfaceStyle.unspecified { didSet { window?.overrideUserInterfaceStyle = style } }
        override func didMoveToWindow() { window?.overrideUserInterfaceStyle = style }
    }

    func makeUIView(context: Context) -> Setter {
        let view = Setter()
        view.isUserInteractionEnabled = false
        return view
    }

    func updateUIView(_ view: Setter, context: Context) { view.style = dark.map { $0 ? .dark : .light } ?? .unspecified }
}

// MARK: - Inbox

struct InboxView: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot

    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 30)) { context in  // its days, and how old the plan is, by the clock
                let now = Words.localNow(s.timezone, at: Clock.now(context.date))
                List {
                    ForEach(s.decisions) { decision in
                        Section { DecisionCard(decision: decision, s: s, today: Words.calendarDay(now)) }
                    }
                    if let words = s.inboxWords {
                        Section { Text(words).foregroundStyle(.secondary) }
                    }
                    Section {} footer: { PrivacyLink() }  // what the app keeps and sends, a tap away when linked too
                }
                .onPaper()
                .safeAreaInset(edge: .top, spacing: 0) { Banners() }
            }
            .pageTitle("Inbox")
        }
    }
}

/// A question only you can answer, with the Mac's answers (web/src/inbox/Decisions.tsx) where the phone may give
/// them; the rest are answered on the Mac.
struct DecisionCard: View {
    @EnvironmentObject var phone: Phone
    let decision: Snapshot.Decision
    let s: Snapshot
    let today: String

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(decision.title).font(Look.head(.headline))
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
                Button("Leave it late") { Task { await phone.leaveLate(decision) } }.buttonStyle(.bordered).tapFeedback()
                Text("To make room instead, choose a way in Friday's Inbox on your Mac.").font(.caption).foregroundStyle(.secondary)
            case "lock":
                HStack {
                    Button("Let it move") { Task { await phone.letMove(decision) } }.prominent().tapFeedback()
                    Button("Keep it") { Task { await phone.keepLock(decision) } }.buttonStyle(.bordered).tapFeedback()
                }
            case "learned":  // what Friday learned against a rule of yours, as the Mac's Inbox asks it
                ForEach(decision.evidence ?? [], id: \.label) { line in
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Text(line.label).foregroundStyle(.secondary)
                        Text(line.text)
                    }
                    .font(.footnote)
                }
                Text(decision.update == "rule" ? "Friday would update the rule."
                     : "Friday would keep your rule and change what it learned.")
                    .font(.footnote).foregroundStyle(.secondary)
                ForEach(decision.options ?? []) { option in
                    Text("\(Text("\(option.label): ").fontWeight(.medium))\(Text(option.detail ?? "").foregroundColor(.secondary))")
                        .font(.footnote)
                }
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(decision.options ?? []) { option in
                        if option.recommended == true {
                            Button(option.label) { Task { await phone.resolve(decision, option: option.id) } }.prominent().tapFeedback()
                        } else {
                            Button(option.label) { Task { await phone.resolve(decision, option: option.id) } }.buttonStyle(.bordered).tapFeedback()
                        }
                    }
                }
                Text("Nothing waits on your answer: the plan goes on meanwhile.").font(.caption).foregroundStyle(.secondary)
            case "length":  // how long a to-do is, asked when it decides whether something is late (24 Dec)
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(decision.answers) { option in
                        Button(option.label) { Task { await phone.resolve(decision, option: option.id) } }.buttonStyle(.bordered).tapFeedback()
                    }
                }
                Text("Leave it and Friday plans the most likely length.").font(.caption).foregroundStyle(.secondary)
            case "break":  // a break Friday saw coming, as the Mac's Inbox asks it
                HStack {
                    Button("Make it a break") { Task { await phone.takeBreak(decision, take: true) } }.prominent().tapFeedback()
                    Button("Not a break") { Task { await phone.takeBreak(decision, take: false) } }.buttonStyle(.bordered).tapFeedback()
                }
                Text("To change it first, open it in Friday on your Mac.").font(.caption).foregroundStyle(.secondary)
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

/// Friday's privacy policy, from inside the app: what the phone keeps and sends, on the site.
struct PrivacyLink: View {
    var body: some View {
        Link(destination: URL(string: "https://friday-scheduler.com/privacy.html")!) {
            Text("Privacy").font(.footnote).underline()
        }
        .foregroundStyle(.secondary)
        .frame(minHeight: 44)
        .accessibilityIdentifier("privacy")
    }
}

/// Before the zone's first answer (12 Dec, the user: "when it says looking for friday on your mac, there should be
/// some sort of loading animation"): Friday's ring, looking, its arc going round; with Reduce Motion, breathing
/// instead. A while on, what to do if it doesn't come: Friday on the Mac open, and iCloud the same.
struct LookingView: View {
    @State private var longWait = false

    var body: some View {
        VStack(spacing: 18) {
            LookingRing(size: 46)
            Text("Looking for Friday on your Mac…").font(Look.head(.body, .regular)).foregroundStyle(.secondary)
            if longWait {
                Text("Open Friday on a Mac signed into this iCloud: it shares your plan from there.")
                    .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    .frame(maxWidth: 280)
                    .transition(.opacity)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Look.desk)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("looking")
        .task {
            try? await Task.sleep(nanoseconds: UInt64(LookingView.hintAfter * 1_000_000_000))
            withAnimation(.easeOut(duration: 0.4)) { longWait = true }
        }
    }

    static let hintAfter: Double = 10  // seconds: a first read through iCloud can take a few
}

/// Friday's ring while it looks: a third of its arc going round its faint track, as the ring fills toward Friday
/// elsewhere; with Reduce Motion it stays still and breathes.
struct LookingRing: View {
    var size: CGFloat = 46
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var going = false

    var body: some View {
        let line = max(size * 0.12, 2)
        ZStack {
            Circle().stroke(Look.accent.opacity(0.16), lineWidth: line)
            Circle().trim(from: 0, to: 0.3)
                .stroke(Look.accent, style: StrokeStyle(lineWidth: line, lineCap: .round))
                .rotationEffect(.degrees(reduceMotion || !going ? -90 : 270))
        }
        .padding(line / 2)
        .frame(width: size, height: size)
        .opacity(reduceMotion && going ? 0.4 : 1)
        .animation(reduceMotion ? .easeInOut(duration: 1.4).repeatForever(autoreverses: true)
                                : .linear(duration: 1.1).repeatForever(autoreverses: false), value: going)
        .onAppear { going = true }
        .accessibilityHidden(true)
    }
}

struct NoMacView: View {
    @EnvironmentObject var samples: SampleSwitch
    var said: String?  // what keeps this iPhone from iCloud or your Mac, said first
    var heading = "Friday lives on your Mac"
    var words = "Friday on your iPhone shows what Friday on your Mac plans, through your iCloud. Open Friday on a Mac signed into this iCloud, and your day shows here."
    var next = "Friday for Mac is free at"

    var body: some View {
        GeometryReader { screen in
            ScrollView {  // large type is taller than the screen (23 Dec, the audit); when it fits, as it was
                all.frame(minHeight: screen.size.height, alignment: .leading)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .background(Look.desk)
    }

    private var all: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 10) {
                FridayRing(size: 26)
                Text("Friday").font(Look.head(.largeTitle, .bold))
            }
            if let said {
                Text(said).font(Look.head(.title3)).accessibilityIdentifier("icloud.unavailable")
            }
            Text(heading).font(Look.head(.title2))
            Text(words).foregroundStyle(.secondary)
            if next.hasSuffix(" at") {  // Friday for Mac: its site, to tap
                Text("\(next) [friday-scheduler.com](https://friday-scheduler.com).").foregroundStyle(.secondary)
            } else {
                Text(next).foregroundStyle(.secondary)
            }
            // without a Mac: try it (12 Dec, so App Review, and anyone curious, can use every screen)
            Button { samples.open() } label: {
                VStack(alignment: .leading, spacing: 2) {
                    Text("See a sample week").font(.headline)
                    Text("Alex's made-up week, on this phone only").font(.subheadline).foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.bordered).tapFeedback()
            .padding(.top, 8)
            .accessibilityIdentifier("sample.open")
            Spacer(minLength: 0)
            PrivacyLink()  // in the app as well as on its page (App Review 5.1.1)
        }
        .padding(28)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
    }
}

/// Said only when it matters: iCloud out of reach, a newer Mac. Over the calendar. When your Mac planned is said beside the
/// day for a minute, then only under the eye (26 Dec).
struct Banners: View {
    @EnvironmentObject var phone: Phone

    @EnvironmentObject var samples: SampleSwitch

    var body: some View {
        if phone.sample {  // said plainly, with the way back (the rest is about a Mac: none here)
            if !samples.quiet {
                HStack(spacing: 10) {
                    Text("A sample week: Alex's, made up. What you change stays on this phone.")
                        .font(.footnote).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                    Button("Leave") { samples.close() }.font(.footnote.weight(.semibold))
                        .accessibilityIdentifier("sample.leave")
                }
                .padding(.horizontal, 16).padding(.vertical, 8)
                .background(Color(.secondarySystemBackground))
                .accessibilityElement(children: .contain)  // its Leave keeps its own name
                .accessibilityIdentifier("sample.banner")
            }
        } else if !phone.reachable || phone.newerMac || phone.unsent != nil {
            VStack(alignment: .leading, spacing: 4) {
                if let words = Phone.cloudWords(iCloud: phone.iCloud, failed: phone.failed, reachable: phone.reachable) {
                    Text(words).accessibilityIdentifier("unreachable")
                }
                if phone.reachable, let unsent = phone.unsent {  // the zone reads, but a change won't save (full, say)
                    Text("Not sent to your Mac yet: \(unsent)").accessibilityIdentifier("unsent")
                }
                if phone.newerMac { Text("Friday on your Mac is newer than this app. Update it to see your latest plan.") }
            }
            .font(.footnote).foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 16).padding(.vertical, 8)
            .background(Color(.secondarySystemBackground))
        }
    }
}

extension View {
    /// The toast over a sheet, where what's changed was tapped (13 Dec, the review: said under the card, unseen).
    func toasted() -> some View { overlay(alignment: .bottom) { Toast().padding(.bottom, 16) } }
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
            .task(id: said.id) {  // each its own six seconds
                // said aloud too (13 Dec, the review: VoiceOver heard nothing of what came of a change)
                if phone.saysAloud(said) { AccessibilityNotification.Announcement(said.message).post() }
                // stopped, as the next is said or the sheet it was over closes: what's said now isn't this one's to end
                // (23 Dec, the audit: a second answer's toast, or the calendar's under the sheet, went at once with its Undo)
                do { try await Task.sleep(nanoseconds: 6_000_000_000) } catch { return }
                phone.dismiss(said)
            }
        }
    }
}
