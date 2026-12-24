import SwiftUI

/// Where you are in the app: the tab, the day the calendar shows, and whether a to-do is being added. The Now bar and
/// the + buttons move you between them.
@MainActor
final class Place: ObservableObject {
    enum Tab: Hashable { case calendar, todo, mealsSleep, inbox }
    @Published var tab: Tab = .calendar
    @Published var day: String?  // nil: today
    @Published var adding: Adding?
    @Published var nowOpen = false  // the Now bar opened: NowSheet
    @Published var breakOpen: BreakOpen?  // a break day's list opened (BreakDaySheet), from its band or the Now bar
    @Published var otherWays = false  // Other ways opened, from the calendar's View menu (OtherWaysSheet)

    // the cards opened over a tab, kept here so a glance's tap can close them
    @Published var block: Snapshot.Block?  // on the calendar (BlockDetail)
    @Published var due: DueMarks.Opened?  // a deadline's to-do, opened from under the date
    @Published var todo: Snapshot.Todo?  // in To-do (TodoDetail)

    /// Closes what's open over the tabs, but a to-do or an event being written; whether anything was.
    @discardableResult
    func uncover() -> Bool {
        let covered = nowOpen || otherWays || breakOpen != nil || block != nil || due != nil || todo != nil
        (nowOpen, otherWays, breakOpen, block, due, todo) = (false, false, nil, nil, nil, nil)
        return covered
    }

    /// A glance tapped: what it says, with nothing left open over it (23 Dec, the audit: the Now sheet stayed over the
    /// day asked for). The Now sheet comes once what was open has gone: iOS shows one sheet at a time.
    func follow(_ link: GlanceLink, today: String) {
        tab = .calendar
        switch link {
        case .now:
            guard !nowOpen else { return }
            let covered = uncover()
            Task {
                if covered { try? await Task.sleep(nanoseconds: 600_000_000) }
                nowOpen = true
            }
        case .day(let day):
            uncover()
            show(day, today: today)
        case .today:
            uncover()
            day = nil
        }
    }

    /// The calendar on `day`: the one way every screen and glance sets it, so today stays today (Day.keeping).
    func show(_ day: String, today: String) { self.day = Day.keeping(day, today: today) }

    /// A break day, by its date: its list's sheet.
    struct BreakOpen: Identifiable { let id: String }
    // A block or its edge held on the day, and when the last was let go: that drag isn't a swipe to another day
    // (Day.turns). Not published: nothing is drawn from it.
    var held = false
    var heldEnded: Date?
    // the screen tests': told as each hold begins, which it is (FRIDAY_SAMPLE_WHILE_HELD, FridayPhoneApp)
    var whenHeld: ((Int) -> Void)?
    private var holds = 0

    func hold(_ on: Bool) {
        if on, !held {
            holds += 1
            whenHeld?(holds)
        }
        held = on
        if !on { heldEnded = Date() }
    }

    /// What + adds where you are: on the calendar an event, on its day; in To-do a to-do.
    enum Adding: Identifiable {
        case event(day: String, at: String? = nil)  // at: a time held on the calendar (12 Dec: "making")
        case todo
        var id: String { if case .event(let day, let at) = self { return "event \(day) \(at ?? "")" } else { return "todo" } }
    }
}

/// Three places, as a calendar app has them: the calendar, To-do and the Inbox with its count; what's on now docked
/// over them all.
struct RootView: View {
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    let linked: Bool

    var body: some View {
        // the Mac's look, worn before anything draws: its ink, theme and blocks; a new one draws everything again
        let _ = Look.wear(phone.shown?.look)
        Group {
            if ProcessInfo.processInfo.environment["FRIDAY_GLANCES"] != nil, let shown = phone.shown {
                GlancePreview(s: shown)  // the glances, drawn here for the screen tests (20 Dec)
            } else {
                content
            }
        }
            .id(Look.worn)
            .tint(Look.accent)  // Friday's ink for what you tap: red is kept for now and overdue
            .preferredColorScheme(Look.scheme)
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
                .sheet(isPresented: $place.otherWays) { OtherWaysSheet(s: shown).toasted() }
                .sheet(item: $place.breakOpen) { open in
                    BreakDaySheet(date: open.id).presentationDetents([.medium, .large]).toasted()
                }
                .overlay(alignment: .bottom) { Toast().padding(.bottom, 132) }
                .sheet(item: $place.adding) { adding in
                    switch adding {
                    case .todo:
                        // as tall as it needs: large type clipped a fixed one (13 Dec, the review)
                        AddSheet().presentationDetents([.medium, .large]).presentationDragIndicator(.visible)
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
                .safeAreaInset(edge: .top, spacing: 0) { Banners(s: s, now: now) }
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

/// Said only when it matters: iCloud out of reach, a newer Mac, a plan from a while ago. Over the calendar.
struct Banners: View {
    @EnvironmentObject var phone: Phone
    let s: Snapshot
    let now: String

    @EnvironmentObject var samples: SampleSwitch

    var body: some View {
        let old = s.isOld(at: now)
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
        } else if !phone.reachable || phone.newerMac || old || phone.unsent != nil {
            VStack(alignment: .leading, spacing: 4) {
                if let words = Phone.cloudWords(iCloud: phone.iCloud, failed: phone.failed, reachable: phone.reachable) {
                    Text(words).accessibilityIdentifier("unreachable")
                }
                if phone.reachable, let unsent = phone.unsent {  // the zone reads, but a change won't save (full, say)
                    Text("Not sent to your Mac yet: \(unsent)").accessibilityIdentifier("unsent")
                }
                if phone.newerMac { Text("Friday on your Mac is newer than this app. Update it to see your latest plan.") }
                if old { Text("As your Mac planned it at \(s.words.startWhen(s.made, today: Words.calendarDay(now))).") }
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
