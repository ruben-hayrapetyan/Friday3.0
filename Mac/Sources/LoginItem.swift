import ServiceManagement

/// "Open Friday when you log in", via the system's login item service: on once for the copy in Applications.
enum LoginItem {
    static var isEnabled: Bool { SMAppService.mainApp.status == .enabled }

    /// macOS has it off, in System Settings: only there is it switched on again.
    static var isSwitchedOff: Bool { SMAppService.mainApp.status == .requiresApproval }
    static let switchedOff = "macOS has Friday switched off. Switch it on under Login Items."

    /// System Settings at Login Items (24 Dec, the user's answer: the note gets a button that opens it).
    static func openSystemSettings() { SMAppService.openSystemSettingsLoginItems() }

    /// Switched on or off; why it stayed as it was, when it did.
    static func set(_ enabled: Bool) -> String? {
        var refused: Error?
        do { try enabled ? SMAppService.mainApp.register() : SMAppService.mainApp.unregister() } catch { refused = error }
        return why(wanted: enabled, status: SMAppService.mainApp.status, error: refused)
    }

    /// Why it isn't as you asked, for the line under the switch (23 Dec, the audit: it snapped back with no word).
    static func why(wanted: Bool, status: SMAppService.Status, error: Error?) -> String? {
        if (status == .enabled) == wanted { return nil }
        if status == .requiresApproval { return switchedOff }
        let said = error.map { ": \($0.localizedDescription)" } ?? "."
        return "macOS didn't switch this \(wanted ? "on" : "off")\(said)"
    }

    static func enableOnFirstLaunch() {
        let key = "loginItemConfigured"
        guard !UserDefaults.standard.bool(forKey: key), Bundle.main.bundleURL.path.hasPrefix("/Applications/") else { return }
        UserDefaults.standard.set(true, forKey: key)
        if !isEnabled { try? SMAppService.mainApp.register() }
    }
}
