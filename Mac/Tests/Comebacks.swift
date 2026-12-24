import Foundation

// An update that doesn't start makes way for the version before it (25 Dec, the user: "yes it should"), and one is tried
// before it goes in ("there shouldn't be a version that doesn't start on a mac"). Stand-in apps in folders of their own:
// each a small script in the place of its Python, which notes what it's asked. No window, and never your Friday.

/// Apps, updates and your data in a folder of their own, and what the apps' Pythons were asked.
final class Place {
    let root = scratch()
    let port: Int
    var updates: URL { root.appendingPathComponent("updates") }
    var app: URL { root.appendingPathComponent("Applications/Friday.app") }
    var staged: URL { updates.appendingPathComponent("0.9.4.1/Friday.app") }
    var before: URL { Comeback.folder(in: updates) }
    var opened: [String] { lines("opened") }
    var asked: [String] { lines("asked") }
    var version: String? {
        NSDictionary(contentsOf: app.appendingPathComponent("Contents/Info.plist"))?["FridayVersion"] as? String
    }

    init(old: String = "0.9.3.1", new: String = "0.9.4.1", knows: Bool = true) {
        port = (47_000 ..< 48_000).first { TestUser.isFree($0) } ?? 47_000
        make(app, old)
        make(staged, new, knows: knows)
        script(root.appendingPathComponent("bin/open"), "echo \"$1\" >> '\(root.path)/opened'; [ ! -e '\(root.path)/refused' ] || { "
            + "unlink '\(root.path)/refused'; exit 1; }")
    }

    deinit { try? FileManager.default.removeItem(at: root) }

    func lines(_ name: String) -> [String] {
        ((try? String(contentsOf: root.appendingPathComponent(name), encoding: .utf8)) ?? "").split(separator: "\n").map(String.init)
    }

    func script(_ file: URL, _ body: String) {
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? ("#!/bin/bash\n" + body + "\n").write(to: file, atomically: true, encoding: .utf8)
        chmod(file.path, 0o755)
    }

    /// An app whose server does as `root/VERSION` says in turn: a line for each start, the last one again after that.
    func make(_ place: URL, _ version: String, knows: Bool = true) {
        script(place.appendingPathComponent(Comeback.python), """
        shift; [ "$1" = -m ] && shift
        echo "\(version) $* data=$FRIDAY_DATA_DIR" >> '\(root.path)/asked'
        kept="${FRIDAY_DATA_DIR:?}/before-update"
        case "$2" in copy) mkdir -p "$kept"; exit 0;; drop) rmdir "$kept"; exit 0;; back) exit 0;; esac
        n=$(grep -c "^\(version) friday.server.main" '\(root.path)/asked')
        does="$(sed -n "${n}p" '\(root.path)/\(version)')"; [ -n "$does" ] || does="$(tail -1 '\(root.path)/\(version)')"
        case "$does" in
          answers) exec /usr/bin/python3 -c '
        import sys
        from http.server import BaseHTTPRequestHandler, HTTPServer
        class Answer(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers(); self.wfile.write(b"{\\"ready\\": true}")
            def log_message(self, *a): pass
        HTTPServer(("127.0.0.1", \(port)), Answer).serve_forever()' ;;
          silent) sleep 60 ;;
          *) echo "$does"; exit 1 ;;
        esac
        """)
        try? FileManager.default.createDirectory(at: place.appendingPathComponent("Contents/MacOS"), withIntermediateDirectories: true)
        NSDictionary(dictionary: ["FridayVersion": version]).write(to: place.appendingPathComponent("Contents/Info.plist"), atomically: true)
        guard knows else { return }
        let marker = place.appendingPathComponent(Comeback.knows)
        try? FileManager.default.createDirectory(at: marker.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? "".write(to: marker, atomically: true, encoding: .utf8)
    }

    func does(_ version: String, _ each: String...) {
        try? (each.joined(separator: "\n") + "\n").write(to: root.appendingPathComponent(version), atomically: true, encoding: .utf8)
    }

    /// The swap, as Friday leaves it to run once it has quit.
    @discardableResult
    func swap(reopen: Bool = true, back: Comeback? = nil, path: String? = nil) -> Int32 {
        let gone = Process()
        gone.executableURL = URL(fileURLWithPath: "/usr/bin/true")
        try? gone.run()
        gone.waitUntilExit()
        let process = Process(), from = back?.old ?? staged
        process.executableURL = URL(fileURLWithPath: "/bin/sh")
        process.arguments = Updater.swapArguments(
            pid: gone.processIdentifier, app: app, staged: from, reopen: reopen, updates: updates,
            version: back?.version ?? Updater.version(comingBackTo: staged), back: back != nil)
        process.environment = ["PATH": path ?? "\(root.path)/bin:/usr/bin:/bin"]
        process.standardError = FileHandle.nullDevice
        try? process.run()
        process.waitUntilExit()
        return process.terminationStatus
    }

    /// What the app in place has to come back to.
    var comeback: Comeback { Comeback.here(Server.ThisApp(version: version ?? "", path: app.path, feed: nil), updates: updates)! }

    /// The app in place opened: its server started as the window starts it, until it's ready or has failed, or the version
    /// before goes in. What it came to.
    @MainActor
    func open() async -> Server.State {
        let launcher = Server.Launcher(executable: app.appendingPathComponent(Comeback.python), prefix: ["-P", "-m", "friday.server.main"],
                                       settings: ["FRIDAY_DATA_DIR": root.path + "/data"], bundled: true)
        server = Server(comeback: comeback, made: { launcher }, bringBack: { [unowned self] in self.brought = $0; return self.canGoBack })
        await server?.ensureRunning()
        return server!.state
    }
    var server: Server?
    var brought: Comeback?
    var canGoBack = true
}

/// Work on the main actor, which these tests run on: the loop goes round until it's done.
@MainActor
func onMain<T>(_ work: @escaping @MainActor () async -> T) -> T {
    var done: T?
    Task { @MainActor in done = await work() }
    let until = Date().addingTimeInterval(60)
    while done == nil {
        if Date() > until { print("  ✘ still going after a minute"); exit(1) }
        RunLoop.main.run(until: Date().addingTimeInterval(0.02))
    }
    return done!
}

@MainActor
func comebackTests() {
    swapsThatKeepTests()
    startsOfAnUpdateTests()
    tryoutTests()
}

@MainActor
func swapsThatKeepTests() {
    test("an update keeps the version before it until it has come up (25 Dec)") {
        let place = Place()
        check(place.swap() == 0 && place.version == "0.9.4.1", "the new one's in: \(place.version ?? "none")")
        check(place.opened == [place.app.path], "and opened: \(place.opened)")
        check(place.comeback.old != nil && place.comeback.next == .start(copy: true), "with something to come back to")
        check(place.comeback.oldShown == "0.9.3 (test)", "as people see it: \(place.comeback.oldShown)")
        let beside = (try? FileManager.default.contentsOfDirectory(atPath: place.app.deletingLastPathComponent().path)) ?? []
        check(beside == ["Friday.app"], "only Friday in Applications: \(beside)")
    }

    test("going back puts the one before in its place, says which didn't start, and leaves nothing behind") {
        let place = Place()
        place.swap()
        check(place.swap(back: place.comeback) == 0 && place.version == "0.9.3.1", "the old one: \(place.version ?? "none")")
        check(place.lines("updates/put-back") == ["0.9.4.1"], "\(place.lines("updates/put-back"))")
        check(place.opened.count == 2, "opened again")
        check(!FileManager.default.fileExists(atPath: place.before.path), "nothing kept")
        check(place.comeback.next == .asEver, "and it starts as ever")
        place.make(place.staged, "0.9.5.1")
        place.swap()
        check(place.version == "0.9.5.1" && place.lines("updates/put-back").isEmpty, "the next one's in: nothing said any more")
    }

    test("one macOS won't open makes way at once") {
        let place = Place()
        try? "".write(to: place.root.appendingPathComponent("refused"), atomically: true, encoding: .utf8)
        check(place.swap() == 1 && place.version == "0.9.3.1", "the old one: \(place.version ?? "none")")
        check(place.lines("updates/put-back") == ["0.9.4.1"] && place.opened.count == 2, "said, and opened")
        let beside = (try? FileManager.default.contentsOfDirectory(atPath: place.app.deletingLastPathComponent().path)) ?? []
        check(beside == ["Friday.app"], "nothing beside it: \(beside)")
    }

    test("put in as you quit, it isn't opened, and can still go back") {
        let place = Place()
        check(place.swap(reopen: false) == 0 && place.version == "0.9.4.1" && place.opened.isEmpty, "\(place.opened)")
        check(place.comeback.next == .start(copy: true), "\(place.comeback.next)")
    }

    test("a version from before this isn't given an old one to keep for good") {
        let place = Place(knows: false)
        place.swap()
        check(place.version == "0.9.4.1" && !FileManager.default.fileExists(atPath: place.before.path), "in, and the old one gone")
        check(place.comeback.next == .asEver, "nothing to come back to")
    }

    test("no room to keep the old one: the update goes in all the same") {
        let place = Place()
        // `mv` stood in for: into the updates folder it fails half-way, as on another disk that's full
        place.script(place.root.appendingPathComponent("bin/mv"), """
        case "$2" in */updates/before/*) mkdir -p "$2/Contents"; exit 1;; *) exec /bin/mv "$@";; esac
        """)
        check(place.swap() == 0 && place.version == "0.9.4.1", "in: \(place.version ?? "none")")
        check(place.comeback.next == .asEver && !FileManager.default.fileExists(atPath: place.before.path), "nothing half-kept")
        let beside = (try? FileManager.default.contentsOfDirectory(atPath: place.app.deletingLastPathComponent().path)) ?? []
        check(beside == ["Friday.app"], "the old one gone: \(beside)")
    }

    test("an old one that can't be moved back leaves the new one, and is still kept") {
        let place = Place()
        place.swap()
        place.script(place.root.appendingPathComponent("bin/mv"), """
        case "$1" in */Applications/Friday.app) exit 1;; *) exec /bin/mv "$@";; esac
        """)
        check(place.swap(back: place.comeback) == 1 && place.version == "0.9.4.1", "\(place.version ?? "none")")
        check(place.comeback.old != nil && place.lines("updates/put-back").isEmpty, "not said to have gone back")
    }

    test("what's kept is another app's, or half gone: there's nothing to come back to") {
        let place = Place()
        place.swap()
        let elsewhere = Server.ThisApp(version: "0.9.4.1", path: "/Applications/Friday Test.app", feed: nil)
        check(Comeback.here(elsewhere, updates: place.updates)?.next == .asEver, "another app's")
        let later = Server.ThisApp(version: "0.9.5.1", path: place.app.path, feed: nil)
        check(Comeback.here(later, updates: place.updates)?.next == .asEver, "a version you put in yourself since")
        try? FileManager.default.removeItem(at: place.before.appendingPathComponent("Friday.app/Contents/Resources"))
        check(place.comeback.next == .asEver, "cleared away with the caches")
    }
}

@MainActor
func startsOfAnUpdateTests() {
    let key = PortChoice.defaultsKey, place = { (does: [String]) -> Place in
        let made = Place()
        made.does("0.9.4.1", does.joined(separator: "\n"))
        made.does("0.9.3.1", "answers")
        UserDefaults.standard.set(made.port, forKey: PortChoice.defaultsKey)
        made.swap()
        return made
    }
    let served = "friday.server.main serve --port"
    defer { UserDefaults.standard.removeObject(forKey: key); UserDefaults.standard.removeObject(forKey: Server.dataKey) }

    test("an update that comes up: your data copied first, then nothing kept") {
        let place = place(["answers"])
        check(onMain { await place.open() } == .ready, "it's ready")
        check(place.asked.first == "0.9.3.1 friday.core.data_copy copy 0.9.4.1 data=\(place.root.path)/data", "by the one before: \(place.asked)")
        for _ in 0 ..< 100 where FileManager.default.fileExists(atPath: place.before.path) || place.asked.count < 3 {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
        }
        check(place.asked.last == "0.9.4.1 friday.core.data_copy drop 0.9.4.1 data=\(place.root.path)/data", "\(place.asked)")
        check(!FileManager.default.fileExists(atPath: place.before.path), "the old one's gone")
        place.server?.stop()
        check(onMain { await place.open() } == .ready && place.asked.count == 4, "the next start is as ever: \(place.asked)")
        place.server?.stop()
    }

    test("what an update that went back had left of your data goes in time, at a start since") {
        let place = Place()
        UserDefaults.standard.set(place.port, forKey: key)
        place.does("0.9.3.1", "answers")
        try? FileManager.default.createDirectory(atPath: place.root.path + "/data/put-back/newer", withIntermediateDirectories: true)
        check(onMain { await place.open() } == .ready, "ready")
        for _ in 0 ..< 100 where place.asked.count < 2 { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
        check(place.asked.last?.hasPrefix("0.9.3.1 friday.core.data_copy drop") == true, "asked to, two weeks on: \(place.asked)")
        place.server?.stop()
    }

    test("one that stops twice while starting goes back, your data first") {
        let place = place(["Traceback: no such column: due_day"])
        let state = onMain { await place.open() }
        check(state == .goingBack("0.9.3 (test)"), "\(state)")
        check(place.brought?.version == "0.9.4.1", "the one before is asked for")
        let asked = place.asked.map { $0.components(separatedBy: " data=")[0] }
        check(asked == ["0.9.3.1 friday.core.data_copy copy 0.9.4.1", "0.9.4.1 \(served) \(place.port)", "0.9.4.1 \(served) \(place.port)",
                        "0.9.3.1 friday.core.data_copy back 0.9.4.1"], "\(asked)")
        check(TestUser.isFree(place.port), "nothing of it still runs")
    }

    test("one that starts the second time stays") {
        let place = place(["Killed", "answers"])
        check(onMain { await place.open() } == .ready && place.brought == nil, "ready")
        check(place.asked.filter { $0.contains(" copy ") }.count == 1, "copied once: \(place.asked)")
        place.server?.stop()
    }

    test("what any version would stop at isn't the update's fault") {
        for said in ["OSError: [Errno 28] No space left on device", "sqlite3.OperationalError: database is locked",
                     "PermissionError: [Errno 1] Operation not permitted"] {
            let place = place([said, said, said, "answers"])
            for _ in 0 ..< 3 {
                let state = onMain { await place.open() }
                guard case .failed(let why) = state else { check(false, "\(said): \(state)"); continue }
                check(why.contains(said), "it says why, with Try again: \(why)")
            }
            check(place.brought == nil && place.comeback.next == .start(copy: false), "\(place.comeback.next)")
            check(onMain { await place.open() } == .ready, "and then it starts")
            check(place.asked.filter { $0.contains(" copy ") }.count == 1, "copied once, before it changed anything: \(place.asked)")
            place.server?.stop()
        }
        check(!Comeback.itsOwn("[Errno 48] error while attempting to bind: address already in use"), "nor a port that's taken")
        check(Comeback.itsOwn("ImportError: dlopen(…): Symbol not found") && Comeback.itsOwn(""), "anything else is")
    }

    test("quit while it starts: not counted against it") {
        let place = place(["silent"])
        for _ in 0 ..< 3 {
            Task { @MainActor in _ = await place.open() }
            for _ in 0 ..< 200 where place.comeback.begun == 0 { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
            RunLoop.main.run(until: Date().addingTimeInterval(0.2))
            check(place.server?.state == .starting, "starting")
            place.server?.stop()
            check(place.comeback.begun == 0, "\(place.comeback.begun)")
            RunLoop.main.run(until: Date().addingTimeInterval(0.7))  // it sees its server gone
        }
    }

    test("two starts cut off by a crash or the power count, though nothing said so") {
        let place = place(["answers"])
        place.comeback.begun = Comeback.allowed
        check(onMain { await place.open() } == .goingBack("0.9.3 (test)"), "back")
        check(!place.asked.contains { $0.contains("0.9.4.1 \(served)") }, "not started a third time: \(place.asked)")
    }

    test("one before that can't be brought back is asked for once, and this one says what's wrong") {
        let place = place(["ImportError: numpy"])
        place.canGoBack = false
        let state = onMain { await place.open() }
        guard case .failed(let why) = state else { return check(false, "\(state)") }
        check(why.contains("ImportError: numpy"), why)
        check(place.asked.filter { $0.contains(" back ") }.count == 1, "\(place.asked)")
        guard case .failed = onMain({ await place.open() }) else { return check(false, "opened again") }
        check(place.asked.filter { $0.contains(" back ") }.count == 1, "nor again when it's opened again")
    }

    test("an app that was never updated starts as ever, and fails as ever") {
        let place = Place()
        UserDefaults.standard.set(place.port, forKey: key)
        place.does("0.9.3.1", "ImportError: numpy")
        guard case .failed = onMain({ await place.open() }) else { return check(false, "failed") }
        check(place.asked.count == 1 && place.brought == nil, "\(place.asked)")
    }
}

@MainActor
func tryoutTests() {
    test("the app's own program tries its own server on the data it's told, with no window (25 Dec)") {
        let place = Place(), resources = place.app.appendingPathComponent("Contents/Resources")
        let app = Server.ThisApp(version: "0.9.3.1", path: place.app.path, feed: "https://site.example/updates.json")
        let base = ["PATH": "/usr/bin:/bin", "FRIDAY_DATA_DIR": "/your/data", "PYTHONPATH": "/yours"]
        for (does, code) in [("", Int32(1)), ("no such column", 1)] {
            place.does("0.9.3.1", does)
            check(Tryout.run(resources: resources, app: app, base: base) == code, "as its server ends: \(does)")
        }
        check(place.asked.first == "0.9.3.1 friday.server.main try data=/your/data", "\(place.asked)")
        check(Tryout.run(resources: place.root, app: app, base: base) == 1, "a server that isn't there")
        let python = resources.appendingPathComponent("friday/python/bin/python3.12")
        for (says, code) in [("exit 0", Int32(0)), ("exit 3", 3), ("kill -9 $$", 1)] {
            place.script(python, says)
            check(Tryout.run(resources: resources, app: app, base: base) == code, "\(says)")
        }
    }

    test("tried by hand, it's on your own data's copy, as the app finds it") {
        let python = URL(fileURLWithPath: "/a/python3.12"), home = URL(fileURLWithPath: "/Users/someone")
        let own = Tryout.launcher(python, home: home, base: [:], exists: { _ in false }, app: nil)
        check(own.settings["FRIDAY_DATA_DIR"] == "/Users/someone/Library/Application Support/Friday", "\(own.settings)")
        let told = Tryout.launcher(python, home: home, base: ["FRIDAY_DATA_DIR": "/x"], exists: { _ in false }, app: nil)
        check(told.environment(["FRIDAY_DATA_DIR": "/x"])["FRIDAY_DATA_DIR"] == "/x", "told where")
    }

    test("the window never begins when it's only tried") {
        let shell = (try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? ""
        let main = shell.components(separatedBy: "@main").dropFirst().first ?? ""
        let tried = main.range(of: "if Tryout.asked { exit(Tryout.run()) }"), begins = main.range(of: "FridayShell.main()")
        check(tried != nil && begins != nil && tried!.lowerBound < begins!.lowerBound, "asked first")
        check(shell.components(separatedBy: "@main").count == 2, "one way in")
    }
}
