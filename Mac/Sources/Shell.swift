import AppKit
import Carbon.HIToolbox
import ServiceManagement
import SwiftUI

/// The Mac app around Friday's website: one window showing the website, and what a browser can't
/// do — personal's global hotkeys, the live Dock icon (with the count of decisions waiting in the Inbox), opening at
/// login, the menus and the timer in the menu bar. It starts `fridayd` when nothing answers, and stays running with its window closed, so the
/// hotkeys still work.
enum Hotkeys {
    /// Bring Friday up with the to-do drawer open, or tuck it away.
    static let summon = (key: UInt32(kVK_Space), modifiers: UInt32(controlKey | optionKey))
    /// A new event.
    static let newEvent = (key: UInt32(kVK_Space), modifiers: UInt32(optionKey))
    /// Ask Claude.
    static let askClaude = (key: UInt32(kVK_Space), modifiers: UInt32(controlKey))
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    private let dockIcon = DockIcon()
    private let timer = MenuBarTimer()
    private let badge = DecisionsBadge()
    private let notifier = Notifier()  // Friday's own events at their alerts, the Inbox's new things (21 Dec)
    private let calendars = CalendarBridge()
    private let reminders = RemindersBridge()
    private let things = ThingsBridge()
    private var hotKeys: [GlobalHotKey] = []

    func applicationDidFinishLaunching(_ notification: Notification) {
        if TestUser.isTest { dockIcon.ribbon = "TEST" }
        dockIcon.start()
        if !TestUser.isTest, UserDefaults.standard.object(forKey: "hotkeys") as? Bool ?? true {  // yours keeps them
            register(Hotkeys.summon) { [weak self] in self?.toggle() }
            register(Hotkeys.newEvent) { [weak self] in self?.show(then: .newEvent) }
            register(Hotkeys.askClaude) { [weak self] in self?.show(then: .askClaude) }
        }
        Task {
            if TestUser.current != nil, TestUser.fresh { await StartOver.forget() }  // before the new user's page loads
            await Server.shared.ensureRunning()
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

    private func register(_ hotkey: (key: UInt32, modifiers: UInt32), action: @escaping () -> Void) {
        if let made = GlobalHotKey(keyCode: hotkey.key, modifiers: hotkey.modifiers, action: action) {
            hotKeys.append(made)
        }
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
                Task { await Self.add(text) }
            case .open(let action):
                show(then: action)
            case nil:
                continue
            }
        }
    }

    /// A to-do from a link, read the way the add box reads it; tried for a while if Friday is still starting.
    private static func add(_ text: String) async {
        for _ in 0 ..< 20 {
            if await Server.post("add", ["text": text]) != nil { return }
            try? await Task.sleep(for: .seconds(1))
        }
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

/// "Open at Login", via the system's login item service: on once for the copy in Applications.
enum LoginItem {
    static var isEnabled: Bool { SMAppService.mainApp.status == .enabled }

    static func set(_ enabled: Bool) {
        try? enabled ? SMAppService.mainApp.register() : SMAppService.mainApp.unregister()
    }

    static func enableOnFirstLaunch() {
        let key = "loginItemConfigured"
        guard !UserDefaults.standard.bool(forKey: key), Bundle.main.bundleURL.path.hasPrefix("/Applications/") else { return }
        UserDefaults.standard.set(true, forKey: key)
        if !isEnabled { try? SMAppService.mainApp.register() }
    }
}

@main
struct FridayShell: App {
    static let windowID = "friday"
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var app

    var body: some Scene {
        Window(TestUser.isTest ? "Friday Test" : "Friday", id: Self.windowID) {
            RootView()
        }
        .defaultSize(width: 1440, height: 900)
        .commands {
            FridayMenus()
            if TestUser.isTest { TestMenu() }
        }

        Settings {
            MacSettings()
        }
    }
}

/// The menu bar: every action the web app has a key for, as Mac menus with Mac shortcuts.
struct FridayMenus: Commands {
    var body: some Commands {
        CommandGroup(replacing: .newItem) {
            Button("New Event") { Page.shared.send(.newEvent) }.keyboardShortcut("n")
            Button("New To-do") { Page.shared.send(.newTodo) }.keyboardShortcut("n", modifiers: [.command, .shift])
        }
        CommandGroup(after: .textEditing) {
            Button("Search") { Page.shared.send(.search) }.keyboardShortcut("f")
        }
        CommandGroup(before: .toolbar) {  // into the standard View menu, not a second one
            Button("Day") { Page.shared.send(.view("day")) }.keyboardShortcut("1")
            Button("Week") { Page.shared.send(.view("week")) }.keyboardShortcut("2")
            Button("Month") { Page.shared.send(.view("month")) }.keyboardShortcut("3")
            Divider()
            Button("Today") { Page.shared.send(.today) }.keyboardShortcut("t")
            // no ⌘← / ⌘→: in a text field they go to the start and end of the line ([ and ] step the calendar)
            Button("Previous") { Page.shared.send(.previous) }
            Button("Next") { Page.shared.send(.next) }
            Divider()
            Button("To-do Drawer") { Page.shared.send(.drawer) }.keyboardShortcut("t", modifiers: [.command, .control])
            Divider()
            Button("Reload") { Page.shared.reload() }.keyboardShortcut("r")
        }
        CommandMenu("Go") {
            Button("Plan") { Page.shared.send(.go("/")) }.keyboardShortcut("1", modifiers: [.command, .option])
            Button("To-do") { Page.shared.send(.go("/todo")) }.keyboardShortcut("2", modifiers: [.command, .option])
            Button("Projects & Exams") { Page.shared.send(.go("/projects")) }.keyboardShortcut("3", modifiers: [.command, .option])
            // No Review (29 Oct): how your day went is in the Inbox
            Button("Inbox") { Page.shared.send(.go("/inbox")) }.keyboardShortcut("4", modifiers: [.command, .option])
            Button("Insights") { Page.shared.send(.go("/insights")) }.keyboardShortcut("5", modifiers: [.command, .option])
            Button("Rules") { Page.shared.send(.go("/rules")) }.keyboardShortcut("6", modifiers: [.command, .option])
            Button("Friday Settings") { Page.shared.send(.go("/settings")) }.keyboardShortcut(",", modifiers: [.command, .option])
        }
        CommandGroup(replacing: .help) {
            Button("Friday Tour") { Page.shared.send(.tour) }
            Button("Set Up Friday…") { Page.shared.send(.setup) }
            Button("Shortcuts") { Page.shared.send(.go("/settings/shortcuts")) }
        }
        CommandMenu("Plan") {
            Button("Ask Claude…") { Page.shared.send(.askClaude) }.keyboardShortcut("j")
            Button("Other Ways…") { Page.shared.send(.otherWays) }
            Button("What Gives…") { Page.shared.send(.triage) }
            Divider()
            Button("Shove…") { Page.shared.send(.shove) }
            Button("Pace…") { Page.shared.send(.pace) }
            Button("Morning Brief") { Page.shared.send(.brief) }
        }
    }
}

/// The Mac app's own settings: the rest are on the website's Settings page.
struct MacSettings: View {
    @AppStorage("hotkeys") private var hotkeys = true
    @AppStorage("menuBarTimer") private var menuBarTimer = true
    @AppStorage("macCalendars") private var macCalendars = CalendarBridge.sends(stored: nil)
    @AppStorage("fridaydPath") private var fridaydPath = ""
    @State private var opensAtLogin = LoginItem.isEnabled

    var body: some View {
        Form {
            if TestUser.isTest {
                Text("Friday Test leaves the global shortcuts and opening at login to your Friday, and never changes a "
                     + "real calendar: this Mac's and Google's are only read. It doesn't read this Mac's calendars "
                     + "unless you switch them on below.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Toggle("Global shortcuts: ⌃⌥Space Friday, ⌥Space new event, ⌃Space Ask Claude", isOn: $hotkeys)
                Text("Takes effect the next time Friday opens.").font(.caption).foregroundStyle(.secondary)
            }
            Toggle("The running timer in the menu bar", isOn: $menuBarTimer)
            Toggle("Send this Mac's calendars to Friday", isOn: $macCalendars)
            Text("Choose which ones Friday reads in Settings → Calendars. Takes effect the next time Friday opens.")
                .font(.caption).foregroundStyle(.secondary)
            if !TestUser.isTest {
                Toggle("Open at login", isOn: Binding(get: { opensAtLogin }, set: { LoginItem.set($0); opensAtLogin = LoginItem.isEnabled }))
            }
            HStack {
                TextField("fridayd", text: $fridaydPath, prompt: Text(Server.shared.executable?.path ?? "~/.local/bin/fridayd"))
                Button("Choose…") {
                    let panel = NSOpenPanel()
                    panel.canChooseDirectories = false
                    if panel.runModal() == .OK, let url = panel.url { fridaydPath = url.path }
                }
            }
            Text("Friday's server. Left empty, the one inside this app.")
                .font(.caption).foregroundStyle(.secondary)
        }
        .padding(20)
        .frame(width: 560)
    }
}
