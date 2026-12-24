import AppKit
import Combine
import ServiceManagement
import SwiftUI

/// The Mac app around Friday's website: one window showing the website, and what a browser can't do: the keys from any
/// app (Shortcuts.swift), the live Dock icon (with the count of decisions waiting in the Inbox), opening at login, the
/// menus and the timer in the menu bar. It starts `fridayd` when nothing answers, and stays running with its window
/// closed, so those keys still work.
@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    private let dockIcon = DockIcon()
    private let timer = MenuBarTimer()
    private let badge = DecisionsBadge()
    private let notifier = Notifier()  // Friday's own events at their alerts, the Inbox's new things (21 Dec)
    private let calendars = CalendarBridge()
    private let reminders = RemindersBridge()
    private let things = ThingsBridge()
    private var whenReady: AnyCancellable?

    func applicationDidFinishLaunching(_ notification: Notification) {
        if TestUser.isTest { dockIcon.ribbon = "TEST" }
        dockIcon.start()
        timer.openFriday = { [weak self] in self?.show(then: nil) }
        whenReady = Server.shared.$state.removeDuplicates().filter { $0 == .ready }.sink { [weak self] _ in self?.serverReady() }
        Task {
            if TestUser.current != nil, TestUser.fresh { await StartOver.forget() }  // before the new user's page loads
            await Server.shared.ensureRunning()
            if !TestUser.isTest {  // Friday Test leaves the keys from any app to your Friday
                ShortcutKeeper.shared.actions = [
                    "open": { [weak self] in self?.toggle() },
                    "new_event": { [weak self] in self?.show(then: .newEvent) },
                    "ask_claude": { [weak self] in self?.show(then: .askClaude) },
                ]
                ShortcutKeeper.shared.start()
            }
            timer.start()
            badge.start()
            notifier.start()
            GlanceWriter.shared.start()  // the widgets on the desktop or in Notification Center (21 Dec)
            calendars.start()
            reminders.start()
            things.start()
            await PhoneLinkService.shared.start()  // Friday on your iPhone, through your iCloud (Friday Test for now)
        }
        if !TestUser.isTest { LoginItem.enableOnFirstLaunch() }
    }

    /// Each time Friday's server is there: what it missed is said again at once (24 Dec, the audit: after a first start
    /// that needed Try again, this Mac's calendars came in up to ten minutes later, the keys from any app up to a minute).
    private func serverReady() {
        calendars.again()
        ShortcutKeeper.shared.again()
    }

    func applicationWillTerminate(_ notification: Notification) {
        Updater.shared.quitting()  // an update set to go in when you quit (H146)
        Server.shared.stop()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    /// iCloud's silent push: the phone changed something; the link makes a round now rather than in 15 seconds.
    func application(_ application: NSApplication, didReceiveRemoteNotification userInfo: [String: Any]) {
        Task { await PhoneLinkService.shared.round() }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !hasVisibleWindows { show(then: nil) }
        return true
    }

    private func toggle() {
        if NSApp.isActive, mainWindow?.isVisible == true {
            NSApp.hide(nil)
        } else {
            show(then: .openDrawer)
        }
    }

    /// Friday's own links (FridayLink.swift): Shortcuts' "Open URLs", a link anywhere (C114).
    func application(_ application: NSApplication, open urls: [URL]) {
        let scheme = TestUser.isTest ? "fridaytest" : "friday"
        for url in urls {
            switch FridayLink.of(url, scheme: scheme) {
            case .add(let text):
                Task { await add(text) }
            case .open(let action):
                show(then: action)
            case nil:
                continue
            }
        }
    }

    /// A to-do from a link, read the way the add box reads it. One that isn't added brings Friday forward, with the
    /// words in the add box and why (AddLink).
    private func add(_ text: String) async {
        let why = await AddLink.send(text, state: { await MainActor.run { Server.shared.state } },
                                     pause: { try? await Task.sleep(for: .seconds(1)) }) { key in
            await Server.send("add", ["text": text], key: key)
        }
        if let why { show(then: .notAdded(text, why: why)) }
    }

    func show(then action: HostAction?) {
        NSApp.unhide(nil)
        NSApp.activate()
        mainWindow?.makeKeyAndOrderFront(nil)
        if let action { Page.shared.send(action) }
    }

    private var mainWindow: NSWindow? {
        NSApp.windows.first { $0.identifier?.rawValue.hasPrefix(FridayShell.windowID) ?? false }
    }
}

@main
enum Friday {
    static func main() {
        if Tryout.asked { exit(Tryout.run()) }  // an update, tried before it goes in: no window (Tryout.swift)
        FridayShell.main()
    }
}

struct FridayShell: App {
    static let windowID = "friday"
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var app

    var body: some Scene {
        Window(TestUser.isTest ? "Friday Test" : "Friday", id: Self.windowID) {
            RootView()
        }
        .defaultSize(width: 1440, height: 900)
        .commands {
            FridayMenus { app.show(then: $0) }
            if TestUser.isTest { TestMenu() }
        }

        Settings {
            MacSettings { app.show(then: .go("/settings/shortcuts")) }
        }
    }
}

/// The menu bar: every action the web app has a key for, as Mac menus with Mac shortcuts. Each brings Friday's window
/// back first (23 Dec, the audit: with it closed they ran in a page nobody saw, as if the menus were dead).
struct FridayMenus: Commands {
    let ask: (HostAction) -> Void

    var body: some Commands {
        CommandGroup(replacing: .newItem) {
            Button("New Event") { ask(.newEvent) }.keyboardShortcut("n")
            Button("New To-do") { ask(.newTodo) }.keyboardShortcut("n", modifiers: [.command, .shift])
        }
        CommandGroup(after: .textEditing) {
            Button("Search") { ask(.search) }.keyboardShortcut("f")
        }
        CommandGroup(before: .toolbar) {  // into the standard View menu, not a second one
            Button("Day") { ask(.view("day")) }.keyboardShortcut("1")
            Button("Week") { ask(.view("week")) }.keyboardShortcut("2")
            Button("Month") { ask(.view("month")) }.keyboardShortcut("3")
            Divider()
            Button("Today") { ask(.today) }.keyboardShortcut("t")
            // no ⌘← / ⌘→: in a text field they go to the start and end of the line ([ and ] step the calendar)
            Button("Previous") { ask(.previous) }
            Button("Next") { ask(.next) }
            Divider()
            Button("To-do Drawer") { ask(.drawer) }.keyboardShortcut("t", modifiers: [.command, .control])
            Divider()
            Button("Reload") { Page.shared.reload() }.keyboardShortcut("r")
        }
        CommandMenu("Go") {
            // ⌃⌘1–6: ⌥⌘1–9 show or hide a hidden calendar (24 Dec, the user's answer: ⌥⌘1–6 were both, whichever page was up)
            Button("Plan") { ask(.go("/")) }.keyboardShortcut("1", modifiers: [.command, .control])
            Button("To-do") { ask(.go("/todo")) }.keyboardShortcut("2", modifiers: [.command, .control])
            Button("Projects & Exams") { ask(.go("/projects")) }.keyboardShortcut("3", modifiers: [.command, .control])
            // No Review (29 Oct): how your day went is in the Inbox
            Button("Inbox") { ask(.go("/inbox")) }.keyboardShortcut("4", modifiers: [.command, .control])
            Button("Insights") { ask(.go("/insights")) }.keyboardShortcut("5", modifiers: [.command, .control])
            Button("Rules") { ask(.go("/rules")) }.keyboardShortcut("6", modifiers: [.command, .control])
            Button("Friday Settings") { ask(.go("/settings")) }.keyboardShortcut(",", modifiers: [.command, .option])
        }
        CommandGroup(replacing: .help) {
            Button("Friday Tour") { ask(.tour) }
            Button("Set Up Friday…") { ask(.setup) }
            Button("Shortcuts") { ask(.go("/settings/shortcuts")) }
        }
        CommandMenu("Plan") {
            Button("Ask the AI…") { ask(.askClaude) }.keyboardShortcut("j")
            Button("Other Ways…") { ask(.otherWays) }
            Button("What Gives…") { ask(.triage) }
            Divider()
            Button("Shove…") { ask(.shove) }
            Button("Pace…") { ask(.pace) }
            Button("Morning Brief") { ask(.brief) }
        }
    }
}

/// The Mac app's own settings: the rest are on the website's Settings page.
struct MacSettings: View {
    let openShortcuts: () -> Void
    @AppStorage("menuBarTimer") private var menuBarTimer = true
    @AppStorage("macCalendars") private var macCalendars = CalendarBridge.sends(stored: nil)
    @AppStorage("fridaydPath") private var fridaydPath = ""
    @State private var opensAtLogin = LoginItem.isEnabled
    @State private var switchedOff = LoginItem.isSwitchedOff
    @State private var whyNot: String?  // what kept it as it was

    var body: some View {
        Form {
            if TestUser.isTest {
                Text("Friday Test leaves the shortcuts from any app and opening at login to your Friday, and never changes a "
                     + "real calendar: this Mac's and Google's are only read. It doesn't read this Mac's calendars "
                     + "unless you switch them on below.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Button("Shortcuts…", action: openShortcuts)
                Text("The keys from any app and Friday's own are changed in Friday's Settings → Shortcuts; those in its menus stay.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            Toggle("The running timer in the menu bar", isOn: $menuBarTimer)
            Toggle("Send this Mac's calendars to Friday", isOn: $macCalendars)
            Text("Choose which ones Friday reads in Settings → Calendars. Takes effect the next time Friday opens.")
                .font(.caption).foregroundStyle(.secondary)
            if !TestUser.isTest {
                Toggle("Open Friday when you log in", isOn: Binding(get: { opensAtLogin }, set: { whyNot = LoginItem.set($0); look() }))
                if switchedOff {
                    HStack {
                        Text(LoginItem.switchedOff).font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        Button("Open Login Items…", action: LoginItem.openSystemSettings)
                    }
                } else if let whyNot {
                    Text(whyNot).font(.caption).foregroundStyle(.secondary)
                }
            }
            HStack {
                TextField("fridayd", text: $fridaydPath, prompt: Text(Server.shared.executable?.path ?? "~/.local/bin/fridayd"))
                Button("Choose…") {
                    let panel = NSOpenPanel()
                    panel.canChooseDirectories = false
                    if panel.runModal() == .OK, let url = panel.url { fridaydPath = url.path }
                }
            }
            Text(Server.pathWords(fridaydPath))
                .font(.caption).foregroundStyle(.secondary)
        }
        .padding(20)
        .frame(width: 560)
        .onAppear(perform: look)
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in look() }
    }

    /// Opening at login as macOS has it now: its note sends you to System Settings to switch it on (24 Dec, the audit:
    /// back from there, it still said macOS had it off).
    private func look() {
        opensAtLogin = LoginItem.isEnabled
        switchedOff = LoginItem.isSwitchedOff
        if opensAtLogin { whyNot = nil }
    }
}
