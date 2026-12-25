import Foundation

/// `fridayd`, the server the Mac app shows: found running, or started and kept for as long as the
/// app runs. Set up the first time with your time zone and personal's sleep times, which Settings can change.
@MainActor
final class Server: ObservableObject {
    enum State: Equatable {
        case looking
        case starting
        case goingBack(String)  // to the version before, which this one took the place of (Comeback.swift)
        case ready
        case failed(String)
    }

    static let shared = Server()

    init(comeback: Comeback? = Comeback.here(ThisApp.running), made: (() -> Launcher?)? = nil,
         bringBack: @escaping @MainActor (Comeback) -> Bool = { Updater.shared.bring(back: $0) }) {
        self.comeback = comeback
        self.made = made
        self.bringBack = bringBack
    }

    /// Where the server listens: Friday Test's own (TestUser); yours 8765, or the port Friday moved to when another app
    /// had that one (PortChoice, 19 Nov).
    nonisolated static var port: Int {
        if let user = TestUser.current { return user.port }
        let saved = UserDefaults.standard.integer(forKey: PortChoice.defaultsKey)
        return saved > 0 ? saved : PortChoice.standard
    }
    nonisolated static var base: URL { URL(string: "http://127.0.0.1:\(port)/")! }

    @Published private(set) var state: State = .looking
    @Published private(set) var slow = false  // starting for a while: macOS may be asking for access
    private var process: Process?
    private var log = ""
    private var restarts: [Date] = []
    private var watching: Task<Void, Never>?  // a server this app didn't start, looked at now and then
    private let comeback: Comeback?
    private let bringBack: @MainActor (Comeback) -> Bool
    private let made: (() -> Launcher?)?  // a test's own server
    private var stopped: Process?  // the last one this app stopped itself
    private var heldBy: String?  // what held the port when Friday last had to move or couldn't start: "Anki"

    /// Where `fridayd` may be: what you chose in Settings, then the usual places.
    nonisolated static func candidates(chosen: String?, home: URL) -> [URL] {
        var out: [URL] = []
        if let chosen, !chosen.isEmpty { out.append(URL(fileURLWithPath: chosen)) }
        out.append(home.appendingPathComponent(".local/bin/fridayd"))
        out.append(home.appendingPathComponent("venvs/friday2.0/bin/fridayd"))
        out.append(URL(fileURLWithPath: "/opt/homebrew/bin/fridayd"))
        out.append(URL(fileURLWithPath: "/usr/local/bin/fridayd"))
        return out
    }

    /// How `fridayd` is run: its executable, what goes before its own arguments, and what it adds to the environment.
    struct Launcher: Equatable {
        let executable: URL
        var prefix: [String] = []
        var settings: [String: String] = [:]
        var bundled = false

        /// The app's own Python reads nothing of yours: no PYTHONPATH or PYTHONHOME from a shell.
        func environment(_ base: [String: String]) -> [String: String] {
            var env = base
            if bundled { env["PYTHONPATH"] = nil; env["PYTHONHOME"] = nil }
            return env.merging(settings) { _, new in new }
        }
    }

    /// The Python inside the app (Mac/bundle.sh): Friday's server as anyone who downloads Friday has it.
    nonisolated static func bundledPython(resources: URL?, isExecutable: (String) -> Bool) -> URL? {
        guard let python = resources?.appendingPathComponent("friday/python/bin/python3.12"),
              isExecutable(python.path) else { return nil }
        return python
    }

    /// The app's own server as it's run: the planner compiled in the build is used (a generic Apple-silicon target,
    /// H111), nothing is written into the app (what more the planner compiles goes to ~/Library/Caches/Friday:
    /// server/planner_cache.py), and the data folder is chosen by `dataPlace`.
    /// It also passes its version, its place and the update feed's address when the build carries one (every build
    /// but Friday Test, H169), so the server can look for a newer Friday (commands/updates.py).
    nonisolated static func bundledLauncher(_ python: URL, home: URL, exists: (String) -> Bool, last: String? = nil,
                                            written: (String) -> Date? = { _ in nil }, app: ThisApp? = nil) -> Launcher {
        let cache = home.appendingPathComponent("Library/Caches/Friday/planner").path
        var settings = ["NUMBA_CPU_NAME": "generic", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
                        "NUMBA_CACHE_DIR": cache]
        if let app {
            settings["FRIDAY_APP_VERSION"] = app.version
            settings["FRIDAY_APP_PATH"] = app.path
            if let build = app.build { settings["FRIDAY_APP_BUILD"] = build }
            if let feed = app.feed { settings["FRIDAY_UPDATE_FEED"] = feed }
        }
        // -P: it's started in your home folder, whose random.py or calendar.py would be taken for Python's (23 Dec)
        return Launcher(executable: python, prefix: ["-P", "-m", "friday.server.main"],
                        settings: settings.merging(dataPlace(home: home, exists: exists, last: last, written: written)) { a, _ in a },
                        bundled: true)
    }

    /// Where Friday keeps its data (H114, H115): a Friday already set up in ~/.local/share/friday stays there (yours);
    /// anyone new gets ~/Library/Application Support/Friday, with its friday.toml beside the data. With data in both, the
    /// one opened last (`last`), or, nothing remembered, the one written to last: `fridayd init` run once made a second
    /// place, empty, and the app opened that from then on (23 Dec, the audit).
    nonisolated static func dataPlace(home: URL, exists: (String) -> Bool, last: String? = nil,
                                      written: (String) -> Date? = { _ in nil }) -> [String: String] {
        let old = home.appendingPathComponent(".local/share/friday")
        let support = home.appendingPathComponent("Library/Application Support/Friday")
        let used = [old, support].filter { exists($0.appendingPathComponent("friday.db").path) }
        func time(_ folder: URL) -> Date { written(folder.path) ?? .distantPast }
        let place = used.first { $0.path == last } ?? used.max { time($0) < time($1) } ?? support
        if place == old { return [:] }  // the server's own default
        return ["FRIDAY_DATA_DIR": support.path, "FRIDAY_CONFIG": support.appendingPathComponent("friday.toml").path]
    }

    nonisolated static let dataKey = "fridayDataPlace"  // the folder this app opened last

    /// When a folder's data was last written: its database, or the changes waiting beside it.
    nonisolated static func written(_ folder: String) -> Date? {
        ["friday.db", "friday.db-wal"].compactMap {
            try? FileManager.default.attributesOfItem(atPath: "\(folder)/\($0)")[.modificationDate] as? Date
        }.max()
    }

    /// The folder a server started this way keeps its data in, to be remembered.
    nonisolated static func dataFolder(_ launcher: Launcher, home: URL) -> String {
        launcher.settings["FRIDAY_DATA_DIR"] ?? home.appendingPathComponent(".local/share/friday").path
    }

    nonisolated static let missing = "This copy of Friday is missing its server. Reinstall Friday from "
        + "friday-scheduler.com, then open it again. If you run your own server, choose it with Settings…"

    /// This app as the updater needs it: its version, where it is, and the update feed if it's a downloaded copy.
    struct ThisApp: Equatable {
        let version: String
        let path: String
        let feed: String?
        var build: String? = nil  // stamped by each build (FridayBuild): its server says so in `status`

        /// The version Friday runs: its whole number (FridayVersion: the last number says whose line it is, 16 Dec);
        /// a build from before that key, macOS's own three-number field.
        static func version(info: [String: Any]) -> String? {
            (info["FridayVersion"] as? String) ?? (info["CFBundleShortVersionString"] as? String)
        }

        static var running: ThisApp? {
            guard let version = version(info: Bundle.main.infoDictionary ?? [:]) else { return nil }
            return ThisApp(version: version, path: Bundle.main.bundlePath,
                           feed: Bundle.main.object(forInfoDictionaryKey: "FridayUpdateFeed") as? String,
                           build: Bundle.main.object(forInfoDictionaryKey: "FridayBuild") as? String)
        }
    }

    /// The server to run: the one you chose in Settings, else the app's own, else one installed in the usual places. Each
    /// opens the same data: choosing one never changes whose data is shown (23 Dec, the audit).
    nonisolated static func launcher(chosen: String?, bundled: URL?, home: URL, isExecutable: (String) -> Bool,
                                     exists: (String) -> Bool, last: String? = nil,
                                     written: (String) -> Date? = { _ in nil }, app: ThisApp? = nil) -> Launcher? {
        let place = dataPlace(home: home, exists: exists, last: last, written: written)
        if let chosen = typed(chosen), isExecutable(chosen) {
            return Launcher(executable: URL(fileURLWithPath: chosen), settings: place)
        }
        if let bundled { return bundledLauncher(bundled, home: home, exists: exists, last: last, written: written, app: app) }
        return candidates(chosen: nil, home: home).first { isExecutable($0.path) }
            .map { Launcher(executable: $0, settings: place) }
    }

    /// The path of your own server as you typed it, a ~ read as your home folder; nil for none.
    nonisolated static func typed(_ path: String?) -> String? {
        guard let path = path?.trimmingCharacters(in: .whitespacesAndNewlines), !path.isEmpty else { return nil }
        return (path as NSString).expandingTildeInPath
    }

    /// A file that can be run: a folder can be "executable" too.
    nonisolated static func isProgram(_ path: String) -> Bool {
        var folder: ObjCBool = false
        return FileManager.default.fileExists(atPath: path, isDirectory: &folder) && !folder.boolValue
            && FileManager.default.isExecutableFile(atPath: path)
    }

    /// What the Mac app's settings say under that path (24 Dec, the audit: one with nothing there was left aside without
    /// a word, and a right one didn't say when it counts).
    nonisolated static func pathWords(_ path: String?) -> String {
        guard let path = typed(path) else { return "Friday's server. Left empty, the one inside this app." }
        return isProgram(path) ? "Friday's server, from the next time Friday starts it."
                               : "There's no program there, so Friday uses its own."
    }

    var launcher: Launcher? {
        if let made { return made() }
        let files = FileManager.default
        return Self.launcher(chosen: UserDefaults.standard.string(forKey: "fridaydPath"),
                             bundled: Self.bundledPython(resources: Bundle.main.resourceURL, isExecutable: Self.isProgram),
                             home: files.homeDirectoryForCurrentUser, isExecutable: Self.isProgram,
                             exists: { files.fileExists(atPath: $0) },
                             last: UserDefaults.standard.string(forKey: Self.dataKey), written: Self.written, app: ThisApp.running)
    }

    var executable: URL? { launcher?.executable }

    /// A server left over from a Friday that's gone (10 Nov: Friday Test kept talking to its first build's server,
    /// orphaned when that app went away): started by a Friday app, and its app gone. This build's too: after a force quit
    /// it was used, but it went on running when you quit, and nothing started it again if it stopped (23 Dec, the audit).
    /// Its process, to stop; nil for one to use (started by hand, or one whose app is still open).
    nonisolated static func leftover(_ status: [String: Any], mine: String?) -> Int32? {
        guard mine != nil, status["server_build"] is String,
              status["server_orphan"] as? Bool == true, let pid = status["server_pid"] as? Int, pid > 1 else { return nil }
        return Int32(pid)
    }

    /// Running already (another copy, or `fridayd` started by hand), or start it.
    func ensureRunning(attempt: Int = 0) async {
        // Try again: said at once, not after the port and the server were asked (23 Dec, the audit: up to 14 seconds of
        // nothing, as if the button were dead)
        if case .failed = state { state = .starting }
        if let found = await Self.status() {
            guard let stale = Self.leftover(found, mine: ThisApp.running?.build) else {
                await setUp(found)
                return
            }
            let port = Self.port  // until it's free, a few seconds at most
            await Task.detached { PortChoice.stop(stale) { TestUser.isFree(port) } }.value
        }
        guard let launcher else {
            state = .failed(Self.missing)
            return
        }
        if attempt == 0, await makeRoom() { return await setUp() }  // a Friday that answered after all
        state = .starting
        let started: Process
        if let running = process, running.isRunning {
            // Still starting from before (Try again after a slow first start): waited for, not started twice, which
            // left the first running when Friday quit (audit, 12 Nov).
            started = running
        } else {
            if launcher.bundled, let comeback {  // the first starts of an update: the version before may come back
                switch comeback.next {
                case .back: return await goBack(comeback, launcher)
                case .start(let copy):
                    if copy { await comeback.data("copy", environment: Self.environment(launcher)) }
                    comeback.begun += 1
                case .asEver: break
                }
            }
            started = Process()
            // on the port chosen here: yours, or the one moved to (Friday Test adds its own in TestUser.launch)
            Self.prepare(started, launcher, TestUser.current == nil ? ["serve", "--port", String(Self.port)] : ["serve"])
            started.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser  // not wherever the app was opened from
            let pipe = Pipe()
            started.standardOutput = pipe
            started.standardError = pipe
            pipe.fileHandleForReading.readabilityHandler = Self.reader { [weak self] text in
                Task { @MainActor in self?.keep(text) }
            }
            started.terminationHandler = { [weak self] ended in
                Task { @MainActor in self?.ended(ended) }
            }
            do {
                try started.run()
            } catch {
                if await startsAgain(launcher, after: error.localizedDescription) { return }
                state = .failed(Self.startupWords(started: false, log: error.localizedDescription))
                return
            }
            process = started
            if TestUser.current == nil {  // Friday Test has a folder of its own
                UserDefaults.standard.set(
                    Self.dataFolder(launcher, home: FileManager.default.homeDirectoryForCurrentUser), forKey: Self.dataKey)
            }
        }
        let updated = launcher.bundled && (comeback?.next ?? .asEver) != .asEver  // an update has two minutes before it's given up on
        for tick in 0 ..< (updated ? 240 : 120) {
            slow = tick >= 16  // its first start compiles the scheduler: up to a minute
            if let found = await Self.status() {
                await setUp(found)
                return
            }
            if !started.isRunning {
                if started === stopped { return }  // by this app: quitting, or starting another in its place
                if await startsAgain(launcher, after: log) { return }
                // The Friday you just quit can take a few seconds to let go of the port; wait for it, then start.
                if log.contains("already in use"), attempt < 20 {
                    try? await Task.sleep(for: .seconds(1))
                    if let found = await Self.status() { return await setUp(found) }
                    log = ""
                    return await ensureRunning(attempt: attempt + 1)
                }
                if log.contains("already in use") {
                    let port = Self.port
                    heldBy = await Task.detached { PortChoice.listening(on: port).first.map(PortChoice.name) }.value
                }
                state = .failed(Self.startupWords(started: true, log: log, heldBy: heldBy))
                return
            }
            try? await Task.sleep(for: .milliseconds(500))
        }
        if updated, let comeback {
            comeback.begun = Comeback.allowed
            return await goBack(comeback, launcher)
        }
        state = .failed("Friday's server didn't answer within a minute. Your Mac may be very busy: wait a moment and "
            + "press Try again. If it keeps happening, quit Friday and open it again.\n\nWhat it said last:\n"
            + log.suffix(600))
    }

    /// An update's server stopped while starting: whether it was started again, or the version before is on its way back.
    /// Not when any version would have stopped (its port taken, a full disk), which doesn't count as a start.
    private func startsAgain(_ launcher: Launcher, after log: String) async -> Bool {
        guard launcher.bundled, let comeback, comeback.next != .asEver else { return false }
        guard Comeback.itsOwn(log) else {
            comeback.begun -= 1
            return false
        }
        process = nil
        self.log = ""
        await ensureRunning()
        return true
    }

    /// This version doesn't start: your data as it was before it, then the version before, which opens. Tried once: a
    /// version before that can't be moved back leaves this one, and what it says.
    private func goBack(_ comeback: Comeback, _ launcher: Launcher) async {
        state = .goingBack(comeback.oldShown)
        stop()
        await comeback.data("back", environment: Self.environment(launcher))
        comeback.begun = Comeback.allowed + 1
        if !bringBack(comeback) { await ensureRunning() }
    }

    /// What the server has around it, for what's run on your data in its stead.
    nonisolated static func environment(_ launcher: Launcher, user: TestUser? = TestUser.current,
                                        base: [String: String] = ProcessInfo.processInfo.environment) -> [String: String] {
        let own = launcher.environment(base)
        return user.map { $0.launch([], environment: own).environment } ?? own
    }

    /// The server this app started stopped. Once Friday was running, it's started again (audit, 12 Nov: nothing did,
    /// and the window asked a server that wasn't there for ever); while starting, `ensureRunning` says what happened.
    /// Stopped on purpose, it's let go of first (`stop`), so nothing happens here.
    private func ended(_ ended: Process) {
        guard ended === process, state == .ready else { return }
        process = nil
        guard Self.restartAgain(after: restarts, now: Date()) else {
            state = .failed(Self.startupWords(started: true, log: log))
            return
        }
        restarts = restarts.filter { $0.timeIntervalSinceNow > -Self.restartWindow } + [Date()]
        log = ""
        state = .starting
        Task { await ensureRunning() }
    }

    /// A server this app didn't start (another copy of Friday's, or `fridayd` run by hand) can't tell it that it has
    /// stopped, so it's looked at while Friday uses it, and one is started when it's gone (24 Dec, the audit: opened from
    /// the disk image and from Applications too, quitting the first left the other at "Reconnecting to Friday…").
    private func watch() {
        guard process == nil, watching == nil else { return }
        watching = Task {
            let gone = await Self.gone(using: { self.state == .ready && self.process == nil },
                                       answers: { await Self.status() != nil }, isFree: { TestUser.isFree(Self.port) },
                                       pause: { try? await Task.sleep(for: .seconds(5)) })
            watching = nil
            guard gone else { return }
            state = .starting
            await ensureRunning()
        }
    }

    /// Whether the server stopped, two looks in a row, while it was in use. Its port has to be free too: one only slow
    /// to answer still has it, and would be stopped to make room.
    nonisolated static func gone(using: () async -> Bool, answers: () async -> Bool, isFree: () -> Bool,
                                 pause: () async -> Void) async -> Bool {
        var missed = 0
        while await using() {
            await pause()
            missed = await answers() || !isFree() ? 0 : missed + 1
            if missed == 2 { return await using() }
        }
        return false
    }

    nonisolated static let restartWindow: TimeInterval = 300

    /// Whether to start the server again after it stopped by itself: not a fourth time within five minutes, when
    /// something is wrong that starting again won't fix, and what it said is shown instead.
    nonisolated static func restartAgain(after restarts: [Date], now: Date) -> Bool {
        restarts.filter { now.timeIntervalSince($0) < restartWindow }.count < 3
    }

    /// What reads the server's output, a piece at a time, to `keep`. At its end (the server stopped) it stops reading:
    /// an empty read at the end comes back at once, for ever, and kept the main thread busy at 100% (audit, 12 Nov).
    nonisolated static func reader(_ keep: @escaping @Sendable (String) -> Void) -> @Sendable (FileHandle) -> Void {
        { handle in
            let data = handle.availableData
            if data.isEmpty {
                handle.readabilityHandler = nil
                return
            }
            keep(String(data: data, encoding: .utf8) ?? "")
        }
    }

    /// Why the server stopped while starting, in words with what to do (8 Nov: "make all errors and warnings very
    /// user friendly so that they can debug it on the spot"), then what it said, for anyone who wants the detail.
    nonisolated static func startupWords(started: Bool, log: String, heldBy: String? = nil) -> String {
        let said = log.lowercased()
        let detail = log.trimmingCharacters(in: .whitespacesAndNewlines)
        let what: String
        if said.contains("already in use"), let heldBy, heldBy != "Another app" {
            what = "\(heldBy) is using Friday's port, and no other port was free. Quit \(heldBy), then press Try again; "
                + "if that doesn't free it, restart your Mac."
        } else if said.contains("already in use") {
            what = "Another app is using Friday's port. Quit any other copy of Friday (or Friday Test), then press Try "
                + "again; if that doesn't free it, restart your Mac."
        } else if said.contains("database is locked") {
            what = "Friday's data is in use by another copy of Friday. Quit it, then press Try again."
        } else if said.contains("no space left") {
            what = "Your Mac's disk is full, so Friday can't save anything. Free some space, then press Try again."
        } else if said.contains("permission denied") || said.contains("operation not permitted") {
            what = "Friday isn't allowed to open its own files. In System Settings → Privacy & Security → Files and "
                + "Folders, let Friday in, then press Try again."
        } else if !started {
            what = "Friday's server couldn't be opened. Reinstall Friday from friday-scheduler.com, then open it again."
        } else {
            what = "Friday's server stopped while starting. Press Try again; if it happens again, write to "
                + "friday_support@friday-scheduler.com with \(detail.isEmpty ? "what happened" : "what's below")."
        }
        return detail.isEmpty ? what : what + "\n\nWhat it said:\n" + detail.suffix(600)
    }

    /// The port taken by something that doesn't answer as Friday (19 Nov, a client's screenshot: "Another app is using
    /// Friday's port"). Asked a few seconds more first: a busy Friday answers, and is used (true). A Friday server that
    /// still doesn't is stopped, so a fresh one starts on the same port; another app (Anki's AnkiConnect listens on
    /// 8765 too) keeps it, and Friday moves to the next free port, kept for next time and told to the `friday` command.
    /// Friday Test never moves: its port is its own, picked free.
    private func makeRoom() async -> Bool {
        let room = await PortChoice.room(on: Self.port, answers: { await Self.status() != nil },
                                         pause: { try? await Task.sleep(for: .seconds(2)) })
        guard case .taken(let holder) = room, TestUser.current == nil else { return room == .answers }
        let moved = PortChoice.next(after: Self.port, isFree: TestUser.isFree)
        guard moved != Self.port else { return false }
        heldBy = holder.map(PortChoice.name)
        UserDefaults.standard.set(moved, forKey: PortChoice.defaultsKey)
        PortChoice.tellCommand(port: moved)
        return false
    }

    /// The server's own setting for its port, as the app runs it: the AI's connection (`fridayd mcp`) and pairing your
    /// phone read it there.
    private func tellServerItsPort() async {
        guard TestUser.current == nil, let settings = await Self.get("api/q/settings") as? [String: Any],
              var server = settings["server"] as? [String: Any], server["port"] as? Int != Self.port else { return }
        server["port"] = Self.port
        await Self.post("settings_set", ["key": "server", "value": server])
    }

    /// Friday opens on its server, set up first when it's new; `found`, what it last answered. A setup that didn't take
    /// says so with Try again, rather than opening onto a Friday with no user.
    private func setUp(_ found: [String: Any]? = nil) async {
        let failed = await Self.firstStart(found, ask: { await Self.status() },
                                           pause: { try? await Task.sleep(for: .seconds(1)) }, begin: { await self.begin() })
        slow = false
        if let failed {
            state = .failed("Friday couldn't set itself up for its first start. Press Try again; if it keeps "
                + "happening, write to friday_support@friday-scheduler.com (it ended with code \(failed)).")
            return
        }
        state = .ready
        if process != nil, let launcher, launcher.bundled, let comeback {  // its own server answered: this version came up
            Task { await comeback.cameUp(python: launcher.executable, environment: Self.environment(launcher)) }
        }
        watch()
        await tellServerItsPort()
    }

    /// Whether the server is new, and then set up (`begin`, its exit code): the code of a setup that didn't take. One
    /// that doesn't say is asked for some seconds more (24 Dec, the audit: a single look unanswered on a busy Mac left a
    /// first start at "Friday is getting ready…", with no button). Never answered, it isn't taken for new: its page opens
    /// and asks for itself.
    nonisolated static func firstStart(_ found: [String: Any]?, ask: () async -> [String: Any]?, pause: () async -> Void,
                                       begin: () async -> Int32) async -> Int32? {
        func ready() async -> Bool? {
            for _ in 0 ..< 5 {
                if let said = await ask() { return said["ready"] as? Bool }
                await pause()
            }
            return nil
        }
        let known = found?["ready"] as? Bool
        let isReady = known == nil ? await ready() : known
        guard isReady == false else { return nil }
        let code = await begin()
        if code == 0 { return nil }
        return await ready() == true ? nil : code
    }

    /// `fridayd init` with your time zone and personal's sleep times. Waited for off the main thread (the window kept
    /// drawing).
    private func begin() async -> Int32 {
        guard let launcher else { return 0 }
        let init_ = Process()
        init_.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
        Self.prepare(init_, launcher, ["init", "--timezone", TimeZone.current.identifier, "--bedtime", "23:30", "--wake", "07:30"])
        return await withCheckedContinuation { done in
            init_.terminationHandler = { done.resume(returning: $0.terminationStatus) }
            do { try init_.run() } catch {
                init_.terminationHandler = nil
                done.resume(returning: -1)
            }
        }
    }

    /// `fridayd` with `subcommand`, run as `launcher` says: as it is for you; for Friday Test, in its user's folder
    /// on its port (its folder wins over the data folder `launcher` chose).
    nonisolated static func prepare(_ process: Process, _ launcher: Launcher, _ subcommand: [String],
                                    user: TestUser? = TestUser.current,
                                    base: [String: String] = ProcessInfo.processInfo.environment) {
        process.executableURL = launcher.executable
        var arguments = subcommand, environment = launcher.environment(base)
        if let user { (arguments, environment) = user.launch(subcommand, environment: environment) }
        process.arguments = launcher.prefix + arguments
        if user != nil || environment != base { process.environment = environment }
    }

    private func keep(_ text: String) {
        log = String((log + text).suffix(4000))
    }

    /// Stops the server only if this app started it.
    /// On quit: ask fridayd to stop, and wait only until it has (about a quarter of a second since it ends its live
    /// streams at once), at most a second and a half before insisting, so a Friday opened straight after finds the
    /// port free rather than "Friday's server isn't running" (28 Oct: quitting took about three seconds).
    func stop() {
        guard let running = process else { return }
        if state == .starting, let comeback, comeback.next != .asEver { comeback.begun -= 1 }  // you quit: no fault of its
        process = nil
        stopped = running
        running.terminate()
        let deadline = Date().addingTimeInterval(1.5)
        while running.isRunning, Date() < deadline { usleep(50_000) }
        if running.isRunning { kill(running.processIdentifier, SIGKILL) }
    }

    /// `/api/q/status`, or nil when nothing answers.
    nonisolated static func status() async -> [String: Any]? {
        await get("api/q/status") as? [String: Any]
    }

    nonisolated static func get(_ path: String) async -> Any? {
        guard let url = URL(string: path, relativeTo: base) else { return nil }  // keeps a ?query, unlike appendingPathComponent
        var request = URLRequest(url: url)
        request.timeoutInterval = 2
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }

    /// A command run, its answer read whatever it is: a refusal's words too.
    @discardableResult
    nonisolated static func post(_ command: String, _ body: [String: Any] = [:]) async -> Any? {
        await send(command, body)?.said
    }

    /// Whether a command was taken: answered 200. A reading refused, or one the server failed on, answers too, and
    /// counted as sent, so the change in it could be missing for an hour (23 Dec, the audit).
    @discardableResult
    nonisolated static func took(_ command: String, _ body: [String: Any] = [:], base: URL = base) async -> Bool {
        await send(command, body, base: base)?.status == 200
    }

    /// `key`: the same for every try of one thing, so the server does it once.
    nonisolated static func send(_ command: String, _ body: [String: Any], key: String? = nil,
                                 base: URL = base) async -> (status: Int, said: Any?)? {
        var request = URLRequest(url: base.appendingPathComponent("api/c/\(command)"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "content-type")
        request.setValue("mac", forHTTPHeaderField: "X-Friday-Client")
        if let key { request.setValue(key, forHTTPHeaderField: "Idempotency-Key") }
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.timeoutInterval = 10
        guard let (data, response) = try? await URLSession.shared.data(for: request) else { return nil }
        return ((response as? HTTPURLResponse)?.statusCode ?? 0, try? JSONSerialization.jsonObject(with: data))
    }
}
