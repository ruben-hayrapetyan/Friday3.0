import Combine
import Foundation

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
    @Published var choosing = false { didSet { if choosing { eyeOpen = true } } }  // the calendar's Show opened (ShowSheet)
    var writing = false  // an event being edited, over its card (its EventSheet)

    // the cards opened over a tab, kept here so a glance's tap can close them
    @Published var block: Snapshot.Block?  // on the calendar (BlockDetail)
    @Published var due: DueOpen?  // a deadline's to-do, opened from under the date
    @Published var todo: Snapshot.Todo?  // in To-do (TodoDetail)

    // The eye open, or still closing. Published: once it's closed, what's beneath is drawn as it looks now
    @Published private var eyeOpen = false
    private var beneath: Snapshot.LookOut?

    /// The eye has closed.
    func closedTheEye() { if !choosing, eyeOpen { eyeOpen = false } }

    /// The look the tabs are drawn in. A new one draws them all again, and takes with it a sheet open over them: while the
    /// eye is open, where the look is chosen (Settings), they stay as they were (29 Dec).
    func drawn(in look: Snapshot.LookOut) -> Snapshot.LookOut {
        if !eyeOpen || beneath == nil { beneath = look }
        return beneath!
    }

    /// Closes what's open over the tabs, but a to-do or an event being written, and the card an event is edited from (24 Dec,
    /// the audit: closed under it, it took what was typed); whether anything was.
    @discardableResult
    func uncover() -> Bool {
        let covered = nowOpen || otherWays || choosing || breakOpen != nil || (block != nil && !writing) || due != nil || todo != nil
        (nowOpen, otherWays, choosing, breakOpen, due, todo) = (false, false, false, nil, nil, nil)
        if !writing { block = nil }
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
            guard adding == nil, !writing else { return }  // it would come up as what you're writing is done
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

    /// A link in Settings behind the eye to a place of the app's own ("/?day=2026-12-28", "/todo?item=5"): there, with the
    /// eye closed. A to-do's card comes once that has gone, `after` it: iOS shows one sheet at a time.
    func go(to link: String, _ s: Snapshot?, today: String, after: Double = 0.6) {
        uncover()
        let parts = URLComponents(string: link)
        let given = { (name: String) in parts?.queryItems?.first { $0.name == name }?.value }
        switch parts?.path {
        case "/todo":
            tab = .todo
            guard let card = given("item").flatMap(Int.init).flatMap({ id in s?.todos.first { $0.id == id } }) else { return }
            Task {
                try? await Task.sleep(nanoseconds: UInt64(after * 1_000_000_000))
                todo = card
            }
        case "/inbox": tab = .inbox
        case "/body" where s?.mealsSleepTab != nil: tab = .mealsSleep
        default:
            tab = .calendar
            if let day = given("day") { show(day, today: today) }
        }
    }

    /// Today is `today` now: a day chosen before it, come or gone by since, is let go (Day.still).
    func turned(to today: String) {
        let still = Day.still(day, chosenOn: chosenOn ?? today, today: today)
        if day != still { day = still }
    }

    /// The calendar on `day`: the one way every screen and glance sets it, so today stays today (Day.keeping).
    func show(_ day: String, today: String) {
        self.day = Day.keeping(day, today: today)
        chosenOn = today
    }
    private var chosenOn: String?  // what today was then

    /// A deadline, by its to-do: its card's sheet.
    struct DueOpen: Identifiable { let id: Int }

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
