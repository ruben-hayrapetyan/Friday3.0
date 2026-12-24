import Foundation

/// The Friday from before an update, kept until the new one has come up (25 Dec, the user: "if a new version doesn't
/// start on the Mac, should Friday bring back the old version and your data"; "yes it should"). A version is tried before
/// it goes in (Tryout.swift), so this is for what that couldn't see: it was tried on another day, or on a copy.
///
/// The swap (Updater.swift) moves the old app into ~/Library/Caches/Friday/updates/before instead of dropping it, with a
/// `note` of the version it made way for. Before that version's server first starts, the old one's own Python copies your
/// data (src/friday/core/data_copy.py). Once the server has answered, the copy and the old app go. Two starts that don't
/// come up, and the copy and the old app go back, `put-back` beside the folder saying so for Settings → Updates. It's as
/// Friday for Linux does it (Linux/start.sh), with the app itself in start.sh's place.
struct Comeback {
    let folder: URL  // …/updates/before
    let version: String  // this app's
    let app: String  // where it is

    static let allowed = 2  // starts before the old one comes back
    static let kept = "Friday.app", putBack = "put-back"
    static let python = "Contents/Resources/friday/python/bin/python3.12"
    /// What a version that knows of this has in it: one from before would leave the old app there for good.
    static let knows = "Contents/Resources/friday/python/lib/python3.12/site-packages/friday/server/tryout.py"

    static func folder(in updates: URL) -> URL { updates.appendingPathComponent("before") }

    static func here(_ app: Server.ThisApp?, updates: URL = Updater.cache) -> Comeback? {
        app.map { Comeback(folder: folder(in: updates), version: $0.version, app: $0.path) }
    }

    private func said(_ name: String) -> [String] {
        ((try? String(contentsOf: folder.appendingPathComponent(name), encoding: .utf8)) ?? "")
            .split(separator: "\n").map(String.init)
    }

    /// The app from before this version, whole; nil once this one has come up, or when it never made way for this one.
    var old: URL? {
        let note = said("note"), old = folder.appendingPathComponent(Self.kept)
        guard note.first == version, note.dropFirst().first == app,
              FileManager.default.isExecutableFile(atPath: old.appendingPathComponent(Self.python).path) else { return nil }
        return old
    }

    /// The starts this version has begun without coming up.
    var begun: Int {
        get { said("tries").first.flatMap(Int.init) ?? 0 }
        nonmutating set {
            try? "\(max(newValue, 0))\n".write(to: folder.appendingPathComponent("tries"), atomically: true, encoding: .utf8)
        }
    }

    enum Next: Equatable {
        case asEver  // there's nothing to come back to, or it was tried and couldn't be
        case start(copy: Bool)  // the first of them copies your data: a second copy would be of what this one changed
        case back
    }

    var next: Next {
        guard old != nil, begun <= Self.allowed else { return .asEver }
        return begun == Self.allowed ? .back : .start(copy: said("copied").isEmpty)
    }

    /// Whether a server that stopped while starting did so of itself: not for what any version would stop at, which
    /// going back wouldn't help (the words after them say what does: `Server.startupWords`).
    static func itsOwn(_ log: String) -> Bool {
        let said = log.lowercased()
        return !["already in use", "database is locked", "no space left", "disk is full", "permission denied",
                 "operation not permitted"].contains { said.contains($0) }
    }

    /// Your data copied (`copy`) or put back (`back`) by the old app's Python, while no Friday runs; one that can't be is
    /// said in Settings → Updates once it's back. `environment`: the server's own.
    func data(_ what: String, environment: [String: String]) async {
        guard let old else { return }
        if what == "copy" { try? "yes\n".write(to: folder.appendingPathComponent("copied"), atomically: true, encoding: .utf8) }
        await Self.python(old.appendingPathComponent(Self.python), [what, version], environment: environment)
    }

    /// This version has come up: nothing goes back any more. The old app goes, one kept for a version you have put another
    /// in the place of since too, and the copy of your data; and in time what an update that did go back had left of it.
    func cameUp(python: URL, environment: [String: String]) async {
        let data = URL(fileURLWithPath: environment["FRIDAY_DATA_DIR"] ?? "/nonexistent")
        if ["before-update", "put-back/newer"].contains(where: {
            FileManager.default.fileExists(atPath: data.appendingPathComponent($0).path)
        }) { await Self.python(python, ["drop", version], environment: environment) }
        guard said("note").dropFirst().first == app else { return }
        let gone = folder.deletingLastPathComponent().appendingPathComponent(".before.gone")
        try? FileManager.default.removeItem(at: gone)
        try? FileManager.default.moveItem(at: folder, to: gone)  // at once, for whoever looks; then half a gigabyte
        try? FileManager.default.removeItem(at: gone)
    }

    private static func python(_ python: URL, _ arguments: [String], environment: [String: String]) async {
        let process = Process()
        process.executableURL = python
        process.arguments = ["-P", "-m", "friday.core.data_copy"] + arguments
        process.environment = environment
        process.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            process.terminationHandler = { _ in done.resume() }
            do { try process.run() } catch {
                process.terminationHandler = nil
                done.resume()
            }
        }
    }

    /// The old app's version as people see it (16 Dec): never its last number, a test users' one saying so.
    static func shown(_ version: String) -> String {
        let parts = version.split(separator: ".")
        guard parts.count == 4 else { return version }
        return parts.prefix(3).joined(separator: ".") + (parts[3] == "1" ? " (test)" : "")
    }

    var oldShown: String {
        let info = old.flatMap { NSDictionary(contentsOf: $0.appendingPathComponent("Contents/Info.plist")) as? [String: Any] }
        return info.flatMap(Server.ThisApp.version(info:)).map(Self.shown) ?? ""
    }
}
