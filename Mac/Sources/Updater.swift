import AppKit
import WebKit

/// Friday's own updater, the Mac half. The server downloads a
/// new version, checks it and unpacks it into ~/Library/Caches/Friday/updates (commands/updates.py); the page then
/// tells the app here (`window.webkit.messageHandlers.friday`) to swap it in: right away, quitting and reopening, or
/// when you next quit, as Settings → Updates says. A small shell script does the swap once Friday has quit, since an
/// app can't replace itself while it runs; if the new one can't be moved in, the old one is put back.
@MainActor
final class Updater: NSObject, WKScriptMessageHandler {
    static let shared = Updater()
    private var atQuit: URL?

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        // Quit on Friday's terms page: not accepting closes Friday, your data untouched.
        if let body = message.body as? [String: Any], body["quit"] as? Bool == true {
            NSApp.terminate(nil)
            return
        }
        // the window's own look changed: a copy, for when Friday's port moves
        if let body = message.body as? [String: Any], message.frameInfo.isMainFrame,
           WindowKeeps.heard(body, port: message.frameInfo.securityOrigin.port) {
            controller.removeAllUserScripts()  // the page has it now: read again, it isn't put back over what you change
            return
        }
        // Settings → Shortcuts: the keys from any app changed, or it waits for new ones
        if let body = message.body as? [String: Any], ShortcutKeeper.shared.heard(body) { return }
        guard let body = message.body as? [String: Any], let asked = Updater.asked(body, cache: Updater.cache) else { return }
        switch asked {
        case .install(let staged): install(staged, reopen: true)
        case .atQuit(let staged): atQuit = staged
        case .drop: atQuit = nil
        }
    }

    /// When you quit: an update waiting for it goes in now and opens next time (H146).
    func quitting() {
        if let staged = atQuit { install(staged, reopen: false) }
    }

    private func install(_ staged: URL, reopen: Bool) {
        atQuit = nil
        if TestUser.isTest { UserDefaults.standard.set(true, forKey: TestUser.updatedKey) }  // the same test user after
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/sh")
        process.arguments = Updater.swapArguments(pid: getpid(), app: Bundle.main.bundleURL, staged: staged, reopen: reopen)
        do { try process.run() } catch { return }
        if reopen { NSApp.terminate(nil) }
    }

    nonisolated static var cache: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Caches/Friday/updates")
    }

    /// Only a Friday.app the server unpacked into the updates folder is ever swapped in, whatever the page sends.
    nonisolated static func accepted(_ path: String, cache: URL) -> URL? {
        let url = URL(fileURLWithPath: path).standardizedFileURL
        let folder = cache.standardizedFileURL.path + "/"
        guard url.lastPathComponent == "Friday.app", url.path.hasPrefix(folder) else { return nil }
        return url
    }

    /// What the page asks of an update: in now, in when you quit, or not at all after all (you stopped being a test user
    /// with a test version waiting: it still went in, 23 Dec, the audit). nil for anything Friday doesn't know.
    enum Asked: Equatable { case install(URL), atQuit(URL), drop }

    nonisolated static func asked(_ body: [String: Any], cache: URL) -> Asked? {
        guard let action = body["update"] as? String else { return nil }
        if action == "none" { return .drop }
        guard let path = body["app"] as? String, let staged = accepted(path, cache: cache) else { return nil }
        switch action {
        case "install": return .install(staged)
        case "atQuit": return .atQuit(staged)
        default: return nil
        }
    }

    nonisolated static func swapArguments(pid: Int32, app: URL, staged: URL, reopen: Bool) -> [String] {
        ["-c", swapScript, "friday-swap", String(pid), app.path, staged.path, reopen ? "1" : "0"]
    }

    /// Waits for Friday to quit, brings the new app beside the old one, then moves the old aside, the new in, and drops
    /// the old; reopens if asked, the old one too when it couldn't be moved (audit, 12 Nov: Friday had quit and never
    /// came back). Beside it first, since from another disk that's a copy, which a full disk cuts short: made in the old
    /// one's place, half a Friday stayed there with the old one inside it (24 Dec, the audit). The rest are renames.
    nonisolated static let swapScript = """
    pid="$1" app="$2" staged="$3" reopen="$4"
    while kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
    finish() { if [ "$reopen" = 1 ]; then open "$app"; fi; exit "$1"; }
    new="$app.new-$$" aside="$app.replaced-$$"
    if ! mv "$staged" "$new"; then rm -rf "$new"; finish 1; fi
    if ! mv "$app" "$aside"; then mv "$new" "$staged"; finish 1; fi
    if ! mv "$new" "$app"; then mv "$aside" "$app"; rm -rf "$new"; finish 1; fi
    rm -r "$aside"
    finish 0
    """
}
