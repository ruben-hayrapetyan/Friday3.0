import Foundation

/// How Friday's window looks and is laid out (its glow, its Now bar, the drawer's width, where its splits sit) is kept by
/// WebKit at Friday's address. When another program had Friday's port, as can happen around an update, Friday moved to
/// the next one and the window opened there with none of it (24 Dec, the user's answer: keep a copy). The page tells the
/// app each time one changes (web/src/lib/windowKeeps.ts); the copy is put back when the window opens at another port.
enum WindowKeeps {
    static let defaultsKey = "windowKeeps"

    /// The names the page keeps them under: nothing else it stores is copied, so a key or a half-done Setup never is.
    static func mine(_ name: String) -> Bool {
        ["friday-look-v8", "friday-drawer-width", "friday-drawer-view", "friday-ui"].contains(name) || name.hasPrefix("friday-split-")
    }

    /// The page saying all it keeps, from the port it was opened at. False: not about that.
    static func heard(_ body: [String: Any], port: Int, defaults: UserDefaults = .standard) -> Bool {
        guard let said = body["window"] as? [String: Any] else { return false }
        let kept = said.compactMapValues { $0 as? String }.filter { mine($0.key) && $0.value.utf8.count < 20_000 }
        defaults.set(["port": port, "kept": kept] as [String: Any], forKey: defaultsKey)
        return true
    }

    /// What the page runs before it starts, at a port the copy isn't from: the window as it was, whatever that port kept
    /// from an earlier time. nil when there's nothing to put back, or the page has it already.
    static func script(port: Int, defaults: UserDefaults = .standard) -> String? {
        guard let copy = defaults.dictionary(forKey: defaultsKey), copy["port"] as? Int != port,
              let kept = copy["kept"] as? [String: String], !kept.isEmpty,
              let data = try? JSONSerialization.data(withJSONObject: kept, options: .sortedKeys),
              let json = String(data: data, encoding: .utf8) else { return nil }
        return """
        try {
          const kept = \(json);
          for (const name of Object.keys(localStorage)) if (/^friday-(look-v8|drawer-width|drawer-view|ui|split-.+)$/.test(name) && !(name in kept)) localStorage.removeItem(name);
          for (const name of Object.keys(kept)) localStorage.setItem(name, kept[name]);
        } catch (e) {}
        """
    }

    /// A new test user starts with the window as it comes.
    static func forget(_ defaults: UserDefaults = .standard) { defaults.removeObject(forKey: defaultsKey) }
}
