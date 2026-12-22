import Carbon.HIToolbox
import Foundation

/// A shortcut as Friday keeps it ("ctrl+alt+cmd+KeyF": modifiers in order, then the key's place on the keyboard, as
/// the page records it), as Carbon registers it.
struct KeySpec: Equatable {
    let code: UInt32
    let modifiers: UInt32

    init(code: UInt32, modifiers: UInt32) {
        self.code = code
        self.modifiers = modifiers
    }

    init?(_ kept: String) {
        var parts = kept.split(separator: "+").map(String.init)
        guard let key = parts.popLast(), let code = KeySpec.codes[key] else { return nil }
        var modifiers: UInt32 = 0
        for part in parts {
            guard let modifier = KeySpec.modifierBits[part] else { return nil }
            modifiers |= modifier
        }
        self.init(code: code, modifiers: modifiers)
    }

    static let modifierBits: [String: UInt32] = [
        "ctrl": UInt32(controlKey), "alt": UInt32(optionKey), "shift": UInt32(shiftKey), "cmd": UInt32(cmdKey),
    ]

    /// The keys' places (KeyboardEvent.code) as Carbon's virtual key codes.
    static let codes: [String: UInt32] = {
        var out: [String: UInt32] = [
            "Space": UInt32(kVK_Space), "Enter": UInt32(kVK_Return), "Tab": UInt32(kVK_Tab), "Backspace": UInt32(kVK_Delete),
            "Minus": UInt32(kVK_ANSI_Minus), "Equal": UInt32(kVK_ANSI_Equal), "BracketLeft": UInt32(kVK_ANSI_LeftBracket),
            "BracketRight": UInt32(kVK_ANSI_RightBracket), "Backslash": UInt32(kVK_ANSI_Backslash),
            "Semicolon": UInt32(kVK_ANSI_Semicolon), "Quote": UInt32(kVK_ANSI_Quote), "Comma": UInt32(kVK_ANSI_Comma),
            "Period": UInt32(kVK_ANSI_Period), "Slash": UInt32(kVK_ANSI_Slash), "Backquote": UInt32(kVK_ANSI_Grave),
            "ArrowLeft": UInt32(kVK_LeftArrow), "ArrowRight": UInt32(kVK_RightArrow), "ArrowUp": UInt32(kVK_UpArrow),
            "ArrowDown": UInt32(kVK_DownArrow),
        ]
        let letters: [Int] = [kVK_ANSI_A, kVK_ANSI_B, kVK_ANSI_C, kVK_ANSI_D, kVK_ANSI_E, kVK_ANSI_F, kVK_ANSI_G, kVK_ANSI_H,
                              kVK_ANSI_I, kVK_ANSI_J, kVK_ANSI_K, kVK_ANSI_L, kVK_ANSI_M, kVK_ANSI_N, kVK_ANSI_O, kVK_ANSI_P,
                              kVK_ANSI_Q, kVK_ANSI_R, kVK_ANSI_S, kVK_ANSI_T, kVK_ANSI_U, kVK_ANSI_V, kVK_ANSI_W, kVK_ANSI_X,
                              kVK_ANSI_Y, kVK_ANSI_Z]
        for (i, code) in letters.enumerated() { out["Key\(Character(UnicodeScalar(65 + i)!))"] = UInt32(code) }
        let digits: [Int] = [kVK_ANSI_0, kVK_ANSI_1, kVK_ANSI_2, kVK_ANSI_3, kVK_ANSI_4, kVK_ANSI_5, kVK_ANSI_6, kVK_ANSI_7,
                             kVK_ANSI_8, kVK_ANSI_9]
        for (i, code) in digits.enumerated() { out["Digit\(i)"] = UInt32(code) }
        let functions: [Int] = [kVK_F1, kVK_F2, kVK_F3, kVK_F4, kVK_F5, kVK_F6, kVK_F7, kVK_F8, kVK_F9, kVK_F10, kVK_F11, kVK_F12]
        for (i, code) in functions.enumerated() { out["F\(i + 1)"] = UInt32(code) }
        return out
    }()
}

/// Your Mac's own keyboard shortcuts, as you've set them in System Settings → Keyboard → Keyboard Shortcuts: what Friday
/// never takes from you (21 Dec, the user's recording: ⌃Space opened Ask Claude each time they switched input
/// languages). Which are on now is macOS's to say (CopySymbolicHotKeys); their names come from where it keeps them
/// (com.apple.symbolichotkeys), which leaves out those never changed, and the keys of some that are on (22 Dec).
enum MacShortcuts {
    struct Held: Equatable {
        let id: Int  // as com.apple.symbolichotkeys numbers it; 0 when only its keys are known
        let key: KeySpec
    }

    /// The named ones, with the keys a Mac ships them on.
    static let known: [Int: (name: String, key: KeySpec)] = [
        28: ("Save picture of screen as a file", KeySpec("shift+cmd+Digit3")!),
        29: ("Copy picture of screen to the clipboard", KeySpec("ctrl+shift+cmd+Digit3")!),
        30: ("Save picture of selected area as a file", KeySpec("shift+cmd+Digit4")!),
        31: ("Copy picture of selected area to the clipboard", KeySpec("ctrl+shift+cmd+Digit4")!),
        32: ("Mission Control", KeySpec("ctrl+ArrowUp")!),
        33: ("Application windows", KeySpec("ctrl+ArrowDown")!),
        36: ("Show Desktop", KeySpec("F11")!),
        52: ("Turn Dock hiding on/off", KeySpec("alt+cmd+KeyD")!),
        60: ("Select the previous input source", KeySpec("ctrl+Space")!),
        61: ("Select next source in Input menu", KeySpec("ctrl+alt+Space")!),
        64: ("Show Spotlight search", KeySpec("cmd+Space")!),
        65: ("Show Finder search window", KeySpec("alt+cmd+Space")!),
        79: ("Move left a space", KeySpec("ctrl+ArrowLeft")!),
        81: ("Move right a space", KeySpec("ctrl+ArrowRight")!),
        184: ("Screenshot and recording options", KeySpec("shift+cmd+Digit5")!),
    ]

    /// This Mac's, now.
    static func current() -> [Held] {
        var said: Unmanaged<CFArray>?
        let entries = CopySymbolicHotKeys(&said) == noErr ? said?.takeRetainedValue() as? [[String: Any]] : nil
        let kept = UserDefaults(suiteName: "com.apple.symbolichotkeys")?.dictionary(forKey: "AppleSymbolicHotKeys")
        return held(live: live(entries ?? []), kept: kept ?? [:])
    }

    /// The ones on now, each by its name where it has one; as kept, should macOS not say.
    static func held(live: [KeySpec], kept: [String: Any]) -> [Held] {
        let named = read(kept)
        return live.isEmpty ? named : live.map { key in named.first { $0.key == key } ?? Held(id: 0, key: key) }
    }

    /// CopySymbolicHotKeys' entries that are on and that keys of Friday's could be.
    static func live(_ entries: [[String: Any]]) -> [KeySpec] {
        entries.compactMap { entry in
            guard entry["kHISymbolicHotKeyEnabled"] as? Bool == true, let code = entry["kHISymbolicHotKeyCode"] as? Int,
                  let modifiers = entry["kHISymbolicHotKeyModifiers"] as? Int else { return nil }
            return key(code, UInt32(modifiers), globe: modifiers & (1 << 17) != 0)  // kEventKeyModifierFnMask
        }
    }

    /// The named and the changed ones that are on, as com.apple.symbolichotkeys keeps them; one it doesn't list, or
    /// lists without its keys, has those it ships with.
    static func read(_ kept: [String: Any]) -> [Held] {
        var out = known.filter { kept[String($0.key)] == nil }.map { Held(id: $0.key, key: $0.value.key) }
        for (key, value) in kept {
            guard let id = Int(key), let entry = value as? [String: Any], entry["enabled"] as? Bool == true else { continue }
            if let params = (entry["value"] as? [String: Any])?["parameters"] as? [Int], params.count >= 3 {
                if let keys = self.key(params[1], carbon(params[2]), globe: params[2] & (1 << 23) != 0) {  // NSEvent's .function
                    out.append(Held(id: id, key: keys))
                }
            } else if let shipped = known[id] {
                out.append(Held(id: id, key: shipped.key))
            }
        }
        return out.sorted { $0.id < $1.id }
    }

    /// Its keys; nil for none (65535), or for one held with 🌐, which Friday's never are. Arrows and F keys say 🌐
    /// whether it's held or not.
    private static func key(_ code: Int, _ modifiers: UInt32, globe: Bool) -> KeySpec? {
        guard code < 128, !globe || sayGlobe.contains(code) else { return nil }
        return KeySpec(code: UInt32(code), modifiers: modifiers & UInt32(controlKey | optionKey | shiftKey | cmdKey))
    }

    private static let sayGlobe: Set<Int> = [
        kVK_LeftArrow, kVK_RightArrow, kVK_UpArrow, kVK_DownArrow, kVK_F1, kVK_F2, kVK_F3, kVK_F4, kVK_F5, kVK_F6,
        kVK_F7, kVK_F8, kVK_F9, kVK_F10, kVK_F11, kVK_F12,
    ]

    /// NSEvent's modifier flags (as the preferences keep them) as Carbon's.
    private static func carbon(_ flags: Int) -> UInt32 {
        [(17, shiftKey), (18, controlKey), (19, optionKey), (20, cmdKey)].reduce(0) { out, bit in
            flags & (1 << bit.0) != 0 ? out | UInt32(bit.1) : out
        }
    }

    static let unnamed = "one of your Mac's keyboard shortcuts"

    /// Which of yours it is, in System Settings' words; nil when it's none.
    static func name(of key: KeySpec, in held: [Held]) -> String? {
        held.first { $0.key == key }.map { known[$0.id]?.name ?? unnamed }
    }

    /// Why Friday leaves it to you: "your Mac's “Select the previous input source”".
    static func reason(_ name: String) -> String { name == unnamed ? name : "your Mac's “\(name)”" }
}

/// Friday's keys from any app (21 Dec, approved: UI/shortcuts/index.html): read from Friday's settings, each
/// registered unless your Mac or another app has it, again whenever Settings → Shortcuts changes them (the page tells
/// the app) and at a look each minute, which also sees your Mac's own change; which it couldn't take, and why, it says
/// to Friday for that page.
@MainActor
final class ShortcutKeeper {
    static let shared = ShortcutKeeper()

    /// What it asks of Friday and of the Mac; the tests answer both themselves.
    struct Ways {
        var settings: @MainActor () async -> [String: Any]? = { await Server.get("api/q/settings") as? [String: Any] }
        var send: @MainActor (String, [String: Any]) async -> Bool = { name, body in
            (await Server.post(name, body) as? [String: Any])?["result"] != nil  // a refusal answers without one
        }
        var macs: @MainActor () -> [MacShortcuts.Held] = { MacShortcuts.current() }
        /// What holds the keys until it's let go of; nil when another app has them.
        var register: @MainActor (KeySpec, @escaping () -> Void) -> AnyObject? = { key, action in
            GlobalHotKey.heldElsewhere(keyCode: key.code, modifiers: key.modifiers) ? nil
                : GlobalHotKey(keyCode: key.code, modifiers: key.modifiers, action: action)
        }
        var defaults = UserDefaults.standard
    }

    var actions: [String: () -> Void] = [:]  // what each does: the app's
    private let ways: Ways
    private var held: [AnyObject] = []
    private var registered: [String: String]?
    private var seen: [MacShortcuts.Held] = []
    private var taken: [String: [String: String]] = [:]
    private var reported: [String: [String: String]]?
    private var recordingUntil: Date?
    private var poll: Timer?

    init(ways: Ways = Ways()) { self.ways = ways }

    func start() {
        poll = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in
            Task { @MainActor in await ShortcutKeeper.shared.refresh() }
        }
        Task { await refresh() }
    }

    /// The page's word for the app, when it's this one's: `shortcuts` (they changed), or `recording` (Settings waits
    /// for new keys, or no longer does). Friday's own are let go of meanwhile: pressed there, ⌃⌥⌘F would tuck Friday
    /// away rather than reach the page.
    func heard(_ body: [String: Any]) -> Bool {
        if let recording = body["recording"] as? Bool {
            recordingUntil = recording ? Date().addingTimeInterval(60) : nil  // a page that went away can't say it's done
            if recording { letGo() } else { again() }
            return true
        }
        guard body["shortcuts"] as? Bool == true else { return false }
        again()
        return true
    }

    /// Looked at now, once started: Friday Test never is, and whatever its page says, your Friday has the keys.
    private func again() {
        if poll != nil { Task { await refresh() } }
    }

    func refresh(now: Date = Date()) async {
        guard await movedOff(), let kept = await ways.settings()?["shortcuts"] as? [String: Any] else { return }
        if let recordingUntil, now < recordingUntil { return }
        let wanted = ShortcutKeeper.wanted(kept), macs = ways.macs()
        if wanted != registered || macs != seen || !taken.isEmpty {  // one not taken may be free by now
            letGo()
            let refused = ShortcutKeeper.take(wanted, macs: macs) { action, key in
                guard let made = ways.register(key, { [weak self] in self?.actions[action]?() }) else { return false }
                held.append(made)
                return true
            }
            taken = refused.reduce(into: [:]) { out, why in out[why.key] = ["key": wanted[why.key] ?? "", "why": why.value] }
            (registered, seen) = (wanted, macs)
        }
        let said = taken
        if said != reported, await ways.send("shortcuts_report", ["taken": said]) { reported = said }
    }

    private func letGo() {
        held = []  // each unregistered as it goes
        registered = nil
    }

    /// Hotkeys switched off in the app's own settings, where their switch was before 21 Dec, stay off: said to Friday's
    /// settings once. False while that couldn't be said, so none is taken before it's known.
    private func movedOff() async -> Bool {
        guard ways.defaults.object(forKey: "hotkeys") as? Bool == false, !ways.defaults.bool(forKey: "hotkeysMoved") else { return true }
        guard var kept = await ways.settings()?["shortcuts"] as? [String: Any] else { return false }
        kept["anywhere"] = false
        guard await ways.send("settings_set", ["key": "shortcuts", "value": kept]) else { return false }
        ways.defaults.set(true, forKey: "hotkeysMoved")
        return true
    }

    /// The keys to register, by action: none while they're switched off.
    nonisolated static func wanted(_ kept: [String: Any]) -> [String: String] {
        guard kept["anywhere"] as? Bool ?? true else { return [:] }
        return ["open", "new_event", "ask_claude"].reduce(into: [:]) { out, action in out[action] = kept[action] as? String }
    }

    /// Each registered (`register` says whether it could be) unless your Mac uses it; what wasn't taken, and why.
    nonisolated static func take(_ wanted: [String: String], macs: [MacShortcuts.Held],
                                 register: (String, KeySpec) -> Bool) -> [String: String] {
        var refused: [String: String] = [:]
        for (action, kept) in wanted.sorted(by: { $0.key < $1.key }) {
            guard let key = KeySpec(kept) else {
                refused[action] = "it doesn't work from any app"
                continue
            }
            if let mine = MacShortcuts.name(of: key, in: macs) {
                refused[action] = MacShortcuts.reason(mine)
            } else if !register(action, key) {
                refused[action] = "another app uses it"
            }
        }
        return refused
    }
}
