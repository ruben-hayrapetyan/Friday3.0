import ServiceManagement

/// "Open at Login", via the system's login item service: on once for the copy in Applications.
enum LoginItem {
    static var isEnabled: Bool { SMAppService.mainApp.status == .enabled }

    /// Switched on or off; why it stayed as it was, when it did.
    static func set(_ enabled: Bool) -> String? {
        var refused: Error?
        do { try enabled ? SMAppService.mainApp.register() : SMAppService.mainApp.unregister() } catch { refused = error }
        return why(wanted: enabled, status: SMAppService.mainApp.status, error: refused)
    }

    /// Why it isn't as you asked, for the line under the switch (23 Dec, the audit: it snapped back with no word).
    static func why(wanted: Bool, status: SMAppService.Status, error: Error?) -> String? {
        if (status == .enabled) == wanted { return nil }
        if status == .requiresApproval {
            return "macOS has Friday switched off: switch it on in System Settings → General → Login Items."
        }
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
