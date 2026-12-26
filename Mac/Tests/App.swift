import AppKit
import Foundation
import JavaScriptCore
import ServiceManagement

// The app around the page (23 Dec, the audit): which data it opens, its server started, stopped and moved, links that
// add a to-do, the menu bar's timer, the menus, updates and downloads. Nothing here opens a window, asks macOS for
// anything or reaches your Friday: the servers are made up here, on spare ports.

/// A server of nobody's that answers every request with `status` and `body`, writing each request to `log`.
func answering(_ port: Int, _ status: Int, _ body: String, log: URL) -> Process {
    holding(port, as: "answers", script: """
    #!/usr/bin/env python3
    import sys
    from http.server import BaseHTTPRequestHandler, HTTPServer
    class Answer(BaseHTTPRequestHandler):
        def do_POST(self):
            said = self.rfile.read(int(self.headers["content-length"])).decode()
            with open("\(log.path)", "a") as f:
                f.write(self.path + " " + (self.headers["Idempotency-Key"] or "-") + " " + said + "\\n")
            self.send_response(\(status))
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'\(body)')
        def log_message(self, *a): pass
    HTTPServer(("127.0.0.1", int(sys.argv[1])), Answer).serve_forever()
    """)
}

func appTests() {
    serverTests()
    linkTests()
    menuBarTests()
    windowTests()
    saveTests()
}

func serverTests() {
    let home = URL(fileURLWithPath: "/Users/someone")
    let old = "/Users/someone/.local/share/friday", support = "/Users/someone/Library/Application Support/Friday"
    let both: (String) -> Bool = { [old + "/friday.db", support + "/friday.db"].contains($0) }
    let place = { (last: String?, written: [String: Double], exists: @escaping (String) -> Bool) -> String in
        let launcher = Server.Launcher(executable: home, settings: Server.dataPlace(
            home: home, exists: exists, last: last, written: { written[$0].map { Date(timeIntervalSince1970: $0) } }))
        return Server.dataFolder(launcher, home: home)
    }

    test("Friday opens the data it opened last, whatever else is made beside it (23 Dec)") {
        // running `fridayd init` once, or choosing a fridayd, made a second, empty place, and it won from then on
        check(place(support, [old: 200, support: 100], both) == support, "last used Application Support: still there")
        check(place(old, [old: 100, support: 200], both) == old, "last used ~/.local/share: still there")
        check(place(nil, [old: 100, support: 200], both) == support, "nothing remembered: the one written to last")
        check(place(nil, [old: 200, support: 100], both) == old, "either way round")
        check(place(nil, [:], both) == old, "neither says when: where it was before")
        let onlyOld: (String) -> Bool = { $0 == old + "/friday.db" }
        check(place(support, [:], onlyOld) == old, "the last one's gone and the other holds data: never opened empty")
        check(place(support, [:], { _ in false }) == support, "none yet: Application Support")
        check(place("/somewhere/else", [old: 100, support: 200], both) == support, "a folder that isn't one of the two: not taken")
        check(Server.dataPlace(home: home, exists: both, last: support)["FRIDAY_CONFIG"] == support + "/friday.toml",
              "its friday.toml beside it")
    }

    test("a fridayd of your own opens the same data as the app's (23 Dec)") {
        let run = { (chosen: String?, bundled: URL?) in
            Server.launcher(chosen: chosen, bundled: bundled, home: home, isExecutable: { _ in true }, exists: both, last: support)
        }
        let own = run(nil, URL(fileURLWithPath: "/app/python3.12")), chosen = run("/opt/fridayd", nil), found = run(nil, nil)
        check(own?.settings["FRIDAY_DATA_DIR"] == support, "the app's own")
        check(chosen?.executable.path == "/opt/fridayd" && chosen?.settings["FRIDAY_DATA_DIR"] == support
              && chosen?.settings["FRIDAY_CONFIG"] == support + "/friday.toml", "the one you chose: \(String(describing: chosen))")
        check(found?.settings["FRIDAY_DATA_DIR"] == support, "one in the usual places")
        check(chosen?.bundled == false && chosen?.settings.count == 2, "and nothing else of the app's own Python")
    }

    test("a server left running after Friday was force quit is stopped too, this build's as another's (23 Dec)") {
        // it was used, but not Friday's to stop on Quit or to start again when it stopped
        let left: [String: Any] = ["server_build": "mine", "server_orphan": true, "server_pid": 4242]
        check(Server.leftover(left, mine: "mine") == 4242, "stopped, and a fresh one started")
        check(Server.leftover(left.merging(["server_orphan": false]) { $1 }, mine: "mine") == nil, "its app still open: used")
        check(Server.leftover(["server_orphan": true, "server_pid": 4242], mine: "mine") == nil, "started by hand: used")
    }

    test("an app without its server says to reinstall it, and names no page that isn't there (23 Dec)") {
        check(!Server.missing.contains("Mac app") && Server.missing.contains("Reinstall Friday from friday-scheduler.com"),
              Server.missing)
        check(Server.missing.contains("Settings…"), "and for your own server, the button below it")
    }

    test("a port held by something this Mac won't show is waited for, then left to it (23 Dec)") {
        // a system service or another account's program: lsof lists none of it, so Friday tried the same port for ever
        var asked = 0, paused = 0
        let taken = waited {
            await PortChoice.room(on: 8765, answers: { asked += 1; return false }, pause: { paused += 1 },
                                  isFree: { _ in false }, holders: { _ in [] }, arguments: { _ in "" }, stop: { _, _ in })
        }
        check(taken == .taken(nil), "someone else's: \(taken)")
        check(asked >= 3 && paused >= 3, "after a few seconds, in case it's a Friday just quit: \(asked) \(paused)")
        var tries = 0
        let quit = waited {
            await PortChoice.room(on: 8765, answers: { false }, pause: { tries += 1 }, isFree: { _ in tries >= 2 },
                                  holders: { _ in [] }, arguments: { _ in "" }, stop: { _, _ in })
        }
        check(quit == .free && tries == 2, "a Friday just quit lets go of it: \(quit) after \(tries)")
    }

    test("a taken port, otherwise as before: Friday's own answer, a stuck Friday stopped, another app left alone") {
        let anki = PortChoice.Holder(pid: 7, command: "AnkiConnect"), stuck = PortChoice.Holder(pid: 9, command: "python3.12")
        var stopped: [Int32] = []
        let room = { (holders: [PortChoice.Holder], answers: Bool) in
            waited {
                await PortChoice.room(on: 8765, answers: { answers }, pause: {}, isFree: { _ in stopped == [9] },
                                      holders: { _ in holders }, arguments: { $0 == 9 ? "python3.12 -m friday.server.main serve" : "anki" },
                                      stop: { pid, _ in stopped.append(pid) })
            }
        }
        check(room([anki], true) == .answers, "Friday after all")
        check(room([anki], false) == .taken(anki) && stopped.isEmpty, "Anki's: named, never stopped")
        check(room([stuck], false) == .free && stopped == [9], "a Friday that doesn't answer: stopped")
        check(room([stuck], false) == .free && stopped == [9], "free: nothing to do")
    }

    test("Try again shows at once that it's trying, and asks the Mac about the port beside the window (23 Dec)") {
        let source = (try? String(contentsOfFile: "Sources/Server.swift", encoding: .utf8)) ?? ""
        let run = source.components(separatedBy: "func ensureRunning(").last ?? ""
        let says = run.range(of: "state = .starting")?.lowerBound, asks = run.range(of: "await ")?.lowerBound
        check(says != nil && asks != nil && says! < asks!, "before anything is waited for")
        // a stuck server is stopped by PortChoice.room; one left over is made to stop, not only asked: one slow to go
        // answered as it went, was used, and left Friday with no server of its own
        let stops = source.components(separatedBy: "PortChoice.stop(")
        check(stops.count == 2 && stops[0].hasSuffix("Task.detached { "), "waited for off the main thread")
    }

    test("a server Friday didn't start is started again once it's gone, and never for being slow (24 Dec)") {
        // Friday opened from the disk image and from Applications: the first quit, its server with it, and the other said
        // "Reconnecting to Friday…" until it was quit too
        /// What each look finds, one after another, the last again and again: does it answer, is its port free. Left
        /// alone (`using` false) after 9 looks.
        func watched(_ looks: [(answers: Bool, free: Bool)]) -> (gone: Bool, looks: Int) {
            var at = -1
            let gone = waited {
                await Server.gone(using: { at < 8 }, answers: { looks[min(at, looks.count - 1)].answers },
                                  isFree: { looks[min(at, looks.count - 1)].free }, pause: { at += 1 })
            }
            return (gone, at + 1)
        }
        let there = (answers: true, free: false), gone = (answers: false, free: true), slow = (answers: false, free: false)
        check(watched([there, there, gone]) == (true, 4), "gone two looks in a row: \(watched([there, there, gone]))")
        check(watched([there]) == (false, 9), "there: left alone")
        check(watched([slow]) == (false, 9), "slow to answer, its port still taken: never stopped to make room")
        check(watched([gone, there]) == (false, 9), "back by the next look: one restarted by hand")
        check(watched([gone, slow, gone, there]) == (false, 9), "not two in a row")
        let stopped = waited {
            var asked = 0
            return await Server.gone(using: { asked += 1; return asked < 3 }, answers: { false }, isFree: { true }, pause: {})
        }
        check(!stopped, "Friday quit, or started one, meanwhile: nothing to do")
        let source = (try? String(contentsOfFile: "Sources/Server.swift", encoding: .utf8)) ?? ""
        let opened = source.components(separatedBy: "private func setUp(").last?.components(separatedBy: "\n    }\n").first ?? ""
        check(opened.contains("watch()"), "looked at from when Friday opens on it, however it came to")
    }

    test("a server that stops is waited for until it's gone, not only off the port (24 Dec)") {
        // Try again on a server too busy to answer stopped it, then took the one on its way out for one starting:
        // "Friday's server stopped while starting"
        let port = sparePort()
        let leaving = holding(port, as: "fridayd", script: """
        #!/usr/bin/env python3
        import signal, socket, sys, time
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        def stop(*_):
            s.close(); time.sleep(0.8); sys.exit(0)
        signal.signal(signal.SIGTERM, stop)
        s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen(5)
        while True: time.sleep(1)
        """)
        defer { if leaving.isRunning { kill(leaving.processIdentifier, SIGKILL) } }
        PortChoice.stop(leaving.processIdentifier) { TestUser.isFree(port) }
        check(TestUser.isFree(port) && !leaving.isRunning, "gone: a new one can start on the same data")
        check(!leaving.isRunning && leaving.terminationReason == .exit, "by itself, not made to")
        let began = Date()
        PortChoice.stop(leaving.processIdentifier) { true }
        check(Date().timeIntervalSince(began) < 0.5, "one that's gone already isn't waited for")
    }

    test("a first start is set up though one look goes unanswered, and says so when it isn't (24 Dec)") {
        // the look just before the first set-up went unanswered on a busy Mac: "Friday is getting ready…", with no button
        /// Answers in turn, the last again and again; what set-up ends with; its code when it failed, and how often each.
        func start(_ found: [String: Any]?, _ answers: [[String: Any]?], ends: Int32 = 0) -> (failed: Int32?, asked: Int, begun: Int) {
            var asked = 0, begun = 0
            let failed = waited {
                await Server.firstStart(found, ask: { asked += 1; return answers[min(asked, answers.count) - 1] }, pause: {},
                                        begin: { begun += 1; return ends })
            }
            return (failed, asked, begun)
        }
        let new: [String: Any] = ["ready": false], used: [String: Any] = ["ready": true]
        check(start(new, [nil]) == (nil, 0, 1), "what it answered just now is enough: \(start(new, [nil]))")
        check(start(used, [nil]) == (nil, 0, 0), "set up already: opened")
        check(start(nil, [nil, nil, new]) == (nil, 3, 1), "asked again until it says: \(start(nil, [nil, nil, new]))")
        check(start(nil, [nil, used]) == (nil, 2, 0), "set up already, slow to say so")
        let never = start(nil, [nil])
        check(never.failed == nil && never.begun == 0 && (3 ... 10).contains(never.asked), "never said: not taken for new: \(never)")
        check(start(new, [new], ends: 2).failed == 2, "a set-up that didn't take is said, with Try again")
        check(start(new, [nil], ends: 2).failed == 2, "and when the server doesn't say either")
        check(start(new, [nil, used], ends: 2).failed == nil, "someone else set it up meanwhile")
    }

    test("a path to your own fridayd: a ~ is your home, and one with nothing there is said (24 Dec)") {
        let folder = scratch(), mine = folder.appendingPathComponent("fridayd"), text = folder.appendingPathComponent("notes")
        try? "#!/bin/sh\n".write(to: mine, atomically: true, encoding: .utf8)
        try? "x".write(to: text, atomically: true, encoding: .utf8)
        chmod(mine.path, 0o755)
        let own = URL(fileURLWithPath: "/app/python3.12")
        let run = { (chosen: String) in
            Server.launcher(chosen: chosen, bundled: own, home: home, isExecutable: { $0 == NSHomeDirectory() + "/bin/fridayd" },
                            exists: { _ in false })?.executable.path
        }
        check(run("~/bin/fridayd") == NSHomeDirectory() + "/bin/fridayd" && run(" ~/bin/fridayd ") == run("~/bin/fridayd"),
              "\(run("~/bin/fridayd") ?? "none")")
        check(run("~/bin/fridayyd") == own.path && run("") == own.path && run("  ") == own.path, "a typo: Friday's own")
        check(Server.isProgram(mine.path) && !Server.isProgram(text.path) && !Server.isProgram(folder.path)
              && !Server.isProgram(folder.path + "/none"), "a program, not a folder or a note")
        check(Server.pathWords("").contains("the one inside this app") && Server.pathWords(nil) == Server.pathWords(" "), "none")
        check(Server.pathWords(mine.path) == "Friday's server, from the next time Friday starts it.", Server.pathWords(mine.path))
        for wrong in [text.path, folder.path, "~/no/such/fridayd"] {
            check(Server.pathWords(wrong) == "There's no program there, so Friday uses its own.", Server.pathWords(wrong))
        }
        let settings = (try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? ""
        check(settings.contains("Text(Server.pathWords(fridaydPath))"), "said under its field")
    }

    test("the iPhone's link asks Friday where it is now, not where it was when it began (24 Dec)") {
        let was = sparePort(), log = scratch().appendingPathComponent("log")
        var port = was
        let friday = LocalFriday(base: URL(string: "http://127.0.0.1:\(port)/")!)
        check(!waited { await friday.tell("phone_link_report", ["state": "linked"]) }, "nobody there")
        port = PortChoice.next(after: was, isFree: TestUser.isFree)
        let moved = answering(port, 200, "{}", log: log)
        defer { moved.terminate(); moved.waitUntilExit() }
        check(waited { await friday.tell("phone_link_report", ["state": "linked"]) }, "Friday moved to another port: found")
        let page = (try? String(contentsOfFile: "Sources/WebView.swift", encoding: .utf8)) ?? ""
        check(page.contains("guard loaded != Server.base else { return }"), "and the page is loaded again from there")
    }

    test("a command counts as taken only when it's answered 200 (23 Dec)") {
        for (status, body, taken) in [(200, #"{"result": {}}"#, true), (422, #"{"message": "no"}"#, false), (500, "oops", false)] {
            let port = sparePort(), log = scratch().appendingPathComponent("log")
            let server = answering(port, status, body, log: log)
            defer { server.terminate(); server.waitUntilExit() }
            let base = URL(string: "http://127.0.0.1:\(port)/")!
            check(waited { await Server.took("mac_sync", ["a": 1], base: base) } == taken, "\(status)")
            let answer = waited { await Server.send("add", ["text": "x"], key: "once", base: base) }
            check(answer?.status == status, "its status is told: \(String(describing: answer?.status))")
            let said = (try? String(contentsOf: log, encoding: .utf8)) ?? ""
            check(said.contains("/api/c/mac_sync - ") && said.contains("/api/c/add once "), "the key goes with it: \(said)")
        }
        let nobody = URL(string: "http://127.0.0.1:\(sparePort())/")!
        check(!waited { await Server.took("mac_sync", [:], base: nobody) }, "no answer")
    }

    test("a change to your calendar is asked about again just before it's made (24 Dec)") {
        // Undo just after the changes were fetched: the event was deleted from the Mac's calendar all the same
        for (status, made, said) in [(200, [7, 8], ["mac_write_start", "mac_written", "mac_write_start", "mac_written"]),
                                     (422, [], ["mac_write_start", "mac_write_start"])] {
            let port = sparePort(), log = scratch().appendingPathComponent("log")
            let server = answering(port, status, "{}", log: log)
            defer { server.terminate(); server.waitUntilExit() }
            var done: [Int] = []
            onMain {
                await CalendarBridge.make([["id": 7, "op": "delete"], ["id": 8, "op": "save"]],
                                          base: URL(string: "http://127.0.0.1:\(port)/")!) { job in
                    done.append(job["id"] as? Int ?? 0)
                    return ["id": job["id"] ?? 0, "ok": true]
                }
            }
            let asked = ((try? String(contentsOf: log, encoding: .utf8)) ?? "").split(separator: "\n")
                .map { $0.split(separator: " ")[0].replacingOccurrences(of: "/api/c/", with: "") }
            check(done == made, "made when it's still wanted, left alone when not: \(done)")
            check(asked == said, "asked, made and answered for, one at a time: \(asked)")
        }
    }
}

func linkTests() {
    /// A link's to-do sent to a server that answers so, one after another (the last again and again).
    func add(_ states: [Server.State], _ answers: [(Int, [String: Any])?]) -> (why: String?, keys: [String], waited: Int) {
        var states = states, answers = answers, keys: [String] = [], pauses = 0
        let why = waited {
            await AddLink.send("read ch. 4", state: { states.count > 1 ? states.removeFirst() : states[0] },
                               pause: { pauses += 1 }) { key in
                keys.append(key)
                return (answers.count > 1 ? answers.removeFirst() : answers[0]).map { ($0.0, $0.1) }
            }
        }
        return (why, keys, pauses)
    }
    let added: (Int, [String: Any]) = (200, ["result": ["id": 7]])

    test("a link's to-do waits as long as Friday takes to start (23 Dec)") {
        let slow = add(Array(repeating: .starting, count: 100) + [.ready], [added])
        check(slow.why == nil && slow.keys.count == 1, "sent once it's ready, however long: \(slow.keys.count)")
        let never = add([.starting, .starting, .failed("no")], [added])
        check(never.keys.isEmpty && never.why?.contains("read ch. 4") == true, "never started: said, not dropped: \(never.why ?? "nil")")
    }

    test("a link's to-do Friday refuses is said, with the reason (23 Dec: it was lost without a word)") {
        let refused = add([.ready], [(422, ["field": "after", "message": "after: no item called 'nothing'"])])
        check(refused.why == "“read ch. 4” wasn't added. No item called 'nothing'", refused.why ?? "nothing said")
        check(refused.keys.count == 1, "a refusal is an answer: not asked again")
        let broken = add([.ready], [(500, ["message": "Something went wrong inside Friday"]), added])
        check(broken.why == nil && broken.keys.count == 2, "a failure is tried again")
        let gone = add([.ready], [nil])
        check(gone.why?.contains("read ch. 4") == true && (2 ... 20).contains(gone.keys.count), "never answered: said, after a few tries")
        check(add([.ready], [(200, [:]), added]).keys.count == 2, "an answer without a result isn't one")
    }

    test("a link's to-do can be as long as you like, and is said by how it begins (24 Dec)") {
        // over 500 letters, a pasted paragraph, it was left without a word
        let long = String(repeating: "read the chapter and ", count: 60) + "send notes"
        let link = URL(string: "friday://add?text=" + long.addingPercentEncoding(withAllowedCharacters: .alphanumerics)!)!
        check(FridayLink.of(link, scheme: "friday") == .add(long), "added like any other")
        let why = waited { await AddLink.send(long, state: { .failed("no") }, pause: {}, post: { _ in nil }) } ?? ""
        check(why.hasPrefix("“read the chapter and ") && why.contains("…” wasn't added.") && why.count < 130, why)
    }

    test("a link's to-do is added once, however slow the answer (23 Dec: up to twenty copies)") {
        let slow = add([.ready], [nil, nil, added])
        check(slow.why == nil && slow.keys.count == 3 && Set(slow.keys).count == 1, "every try is the same one: \(slow.keys)")
        check(add([.ready], [added]).keys != add([.ready], [added]).keys, "another link is another to-do")
    }

    test("the to-do that wasn't added goes back to the add box, with the reason (23 Dec)") {
        check(detail(.notAdded("due fri", why: "“due fri” wasn't added. Give it a title"))
              == ["action": "newTodo", "argument": "due fri", "why": "“due fri” wasn't added. Give it a title"],
              String(describing: detail(.notAdded("due fri", why: "x"))))
    }
}

func menuBarTests() {
    let timer: [String: Any] = ["item_id": 7, "title": "Essay", "elapsed_s": 60]
    let essay: [String: Any] = ["title": "Essay", "amount": "estimate", "done_min": 30, "remaining_min": 90]
    let was = MenuBarTimer.Shown(id: 7, title: "Essay", elapsed: 55, before: 30, length: 120)
    let look = { (status: [String: Any]?, item: [String: Any]?, was: MenuBarTimer.Shown?) in
        MenuBarTimer.look(on: true, status: status, item: item, was: was)
    }

    test("the menu bar's timer stays while the server is slow to answer, and goes when nothing is timed (23 Dec)") {
        check(look(nil, nil, was) == .keep, "no answer: as it is, its menu open or not")
        check(look(["timer": NSNull()], nil, was) == .hide && look([:], nil, was) == .hide, "nothing timed")
        check(MenuBarTimer.look(on: false, status: nil, item: nil, was: was) == .hide, "switched off in Settings, answer or none")
        check(look(["timer": timer], essay, nil) == .show(.init(id: 7, title: "Essay", elapsed: 60, before: 30, length: 120)), "shown")
        check(look(["timer": timer], nil, was) == .show(.init(id: 7, title: "Essay", elapsed: 60, before: 30, length: 120)),
              "only its item slow: its title from the timer, its ring as it was")
        check(look(["timer": timer.merging(["item_id": 8, "title": "Reading"]) { $1 }], nil, was)
              == .show(.init(id: 8, title: "Reading", elapsed: 60)), "another item: not the last one's ring")
    }

    test("Pause and Done in the menu bar are for the timer it names (23 Dec)") {
        // you switch to Reading on your phone; for five seconds the menu still says Essay, and Done marked Reading done
        check(MenuBarTimer.stopping(7, done: true) as NSDictionary == ["id": 7, "done": true], "done")
        check(MenuBarTimer.stopping(7, done: false) as NSDictionary == ["id": 7], "pause")
        check(MenuBarTimer.stopping(nil, done: false).isEmpty, "none known: the last started, as before")
        check(MenuBarTimer.rows(was) == [.pause(7), .done(7), .line, .open], "one alone: the menu as it was")
        check(MenuBarTimer.rows(was) != MenuBarTimer.rows(.init(id: 8, title: "Essay", elapsed: 55)), "another of that name: built again")
    }

    test("several timed at once: each under its own name, with its own Pause and Done (27 Dec)") {
        // a user: "you should be able to choose which task to "pause" or check off "done" for when timing multiple at once"
        let status: [String: Any] = ["timer": ["item_id": 7, "title": "Problem set 4", "elapsed_s": 737], "alongside": [
            ["item_id": 9, "title": "Listen to the lecture", "elapsed_s": 3737], ["item_id": 8, "title": "Laundry", "elapsed_s": 1482]]]
        guard case .show(let now) = look(status, nil, nil) else { return check(false, "shown") }
        check(MenuBarTimer.rows(now) == [.named(7), .pause(7), .done(7), .line, .named(8), .pause(8), .done(8), .line,
                                         .named(9), .pause(9), .done(9), .line, .open], "the one started last first: \(MenuBarTimer.rows(now))")
        onMain {
            let timer = MenuBarTimer()
            let menu = NSMenu()
            timer.fill(menu, now, after: 3)
            let said = menu.items.filter { !$0.isSeparatorItem }.map { ($0.attributedTitle?.string ?? $0.title).replacingOccurrences(of: "\t", with: " ") }
            check(said == ["Problem set 4 12:20", "Pause", "Done", "Laundry 24:45", "Pause", "Done", "Listen to the lecture 1:02:20", "Pause", "Done",
                           "Open Friday"], "\(said)")
            let ids = menu.items.filter { $0.title == "Done" }.map { $0.representedObject as? Int }
            check(ids == [7, 8, 9], "each is for the one it's under: \(ids)")
            let heard = menu.items.filter { $0.title == "Pause" }.map { $0.accessibilityLabel() ?? "" }
            check(heard == ["Pause Problem set 4", "Pause Laundry", "Pause Listen to the lecture"], "and VoiceOver says which: \(heard)")
            check(menu.items.filter { $0.attributedTitle != nil }.allSatisfy { $0.action == nil }, "a name isn't pressed")

            let first = menu.items[4]
            timer.fill(menu, now, after: 4)
            check(menu.items[4] === first && first.attributedTitle?.string == "Laundry\t24:46", "a second on: the same items, so an open menu stays as it is")
            guard case .show(let two) = look(["timer": status["timer"]!, "alongside": [["item_id": 8, "title": "Laundry", "elapsed_s": 1490]]], nil, now)
            else { return check(false, "shown") }
            timer.fill(menu, two, after: 0)
            check(menu.items.filter { $0.title == "Done" }.map { $0.representedObject as? Int } == [7, 8], "one stopped: the rest")
            guard case .show(let one) = look(["timer": status["timer"]!, "alongside": []], nil, two) else { return check(false, "shown") }
            timer.fill(menu, one, after: 0)
            check(menu.items.map(\.title) == ["Pause", "Done", "", "Open Friday"], "one left: as it always was \(menu.items.map(\.title))")
        }
    }

    test("Open Friday in the menu bar brings the window back however it went (24 Dec)") {
        // it looked for a window that could be the main one: a closed or minimized one can't, so none came
        onMain {
            let timer = MenuBarTimer()
            var opened = 0
            timer.openFriday = { opened += 1 }
            timer.perform(NSSelectorFromString("open"))
            check(opened == 1, "by the app's own way in")
        }
        let shell = (try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? ""
        check(shell.contains("timer.openFriday = { [weak self] in self?.show(then: nil) }"), "which is Shell's `show`")
        for file in (try? FileManager.default.contentsOfDirectory(atPath: "Sources")) ?? [] where file.hasSuffix(".swift") {
            let source = (try? String(contentsOfFile: "Sources/\(file)", encoding: .utf8)) ?? ""
            check(!source.contains("canBecomeMain"), "\(file): Friday's window is found by its name")
        }
    }

    test("the menu bar says when more is timed beside it (23 Dec)") {
        let two = look(["timer": timer, "alongside": [["item_id": 8], ["item_id": 9]]], essay, nil)
        let others = [MenuBarTimer.Other(id: 9, title: "Timing", elapsed: 0), .init(id: 8, title: "Timing", elapsed: 0)]
        check(two == .show(.init(id: 7, title: "Essay", elapsed: 60, before: 30, length: 120, others: others)), "\(two)")
        check(MenuBarTimer.label(title: "Essay", seconds: 62, more: 2) == "● Essay 1:02 +2", MenuBarTimer.label(title: "Essay", seconds: 62, more: 2))
        check(MenuBarTimer.words(title: "Essay", seconds: 62, more: 1) == "Essay 1:02 +1", "beside the ring")
        check(MenuBarTimer.label(title: "Essay", seconds: 62, more: 0) == "● Essay 1:02", "alone: as before")
    }
}

func windowTests() {
    test("the Mac's widgets are redrawn when what they show changes, not each minute of a timer (23 Dec)") {
        let timer: [String: Any] = ["item_id": 7, "title": "Essay", "started": "2026-12-09T14:59", "minutes": 1, "elapsed_s": 60]
        let snapshot: [String: Any] = ["made": "2026-12-09T15:00", "now": ["timer_minutes": 1, "gap_minutes": 30], "badge": 2,
                                       "timer": timer, "alongside": [timer.merging(["item_id": 8]) { $1 }]]
        let later = { (timer: [String: Any], change: [String: Any]) in
            snapshot.merging(["made": "2026-12-09T15:01", "now": ["timer_minutes": 2, "gap_minutes": 29], "timer": timer,
                              "alongside": [timer.merging(["item_id": 8]) { $1 }]]) { $1 }.merging(change) { $1 }
        }
        let ticked = timer.merging(["minutes": 2, "elapsed_s": 120]) { $1 }
        guard let first = GlanceWriter.packed(snapshot, after: nil) else { return check(false, "the first: left") }
        check(GlanceWriter.packed(later(ticked, [:]), after: first.steady) == nil, "a minute on, timing: nothing to redraw")
        check(GlanceWriter.packed(later(ticked, ["timer": NSNull()]), after: first.steady) != nil, "stopped: redrawn")
        check(GlanceWriter.packed(later(ticked.merging(["started": "2026-12-09T14:30"]) { $1 }, [:]), after: first.steady) != nil,
              "started earlier, you said: redrawn")
        check(GlanceWriter.packed(later(ticked, ["alongside": []]), after: first.steady) != nil, "one less beside it: redrawn")
        check(GlanceWriter.packed(later(ticked, ["plan": ["blocks": [1]]]), after: first.steady) != nil, "a new plan: redrawn")
        let unsaid: [String: Any] = ["timer": ["item_id": 7, "elapsed_s": 60]]
        check(GlanceWriter.drawn(unsaid) != GlanceWriter.drawn(["timer": ["item_id": 7, "elapsed_s": 600]]),
              "with no start said, its count is all there is to draw it from")
    }

    test("the window says Friday is starting whenever its server isn't there, not only the first time (23 Dec)") {
        check(LaunchView.covers(opened: true, state: .starting) && LaunchView.covers(opened: true, state: .looking),
              "the server stopped and is started again: said, not an empty window")
        check(LaunchView.covers(opened: false, state: .ready), "ready, the page still drawing")
        check(!LaunchView.covers(opened: true, state: .ready), "open: the page")
        let source = (try? String(contentsOfFile: "Sources/WebView.swift", encoding: .utf8)) ?? ""
        check(source.contains("LaunchView.covers(opened: opened") && source.contains("if now != .ready { opened = false }"),
              "and it opens again as it did the first time")
    }

    test("a server that stops as the window opens shows the start again, not an empty window (24 Dec)") {
        // the icon had begun to fade; the server stopped within that second, and nothing brought it back
        let began = Date(timeIntervalSince1970: 1_800_000_000)
        let at = { (s: Double) in began.addingTimeInterval(s) }
        var opening = Opening()
        opening.heard(ready: false, at: began)
        check(opening.readyAt == nil && opening.frame(at: at(0.5)).open == 0, "starting")
        opening.heard(ready: true, at: at(1))
        let first = opening
        opening.heard(ready: true, at: at(1.2))
        check(opening == first, "heard twice: the same opening")
        check(opening.frame(at: at(1.1 + LaunchCurve.total)).open == 1, "opened out")
        opening.heard(ready: false, at: at(1.5))
        check(opening != first && opening.readyAt == nil, "stopped again: that opening is off, so it can't say it opened")
        let waiting = opening.frame(at: at(60))
        check(waiting.open == 0 && waiting.gold == 0 && waiting.fill > 0.5, "the icon, filling, however long: \(waiting)")
        opening.heard(ready: true, at: at(61))
        check(opening.frame(at: at(61.1 + LaunchCurve.total)).open == 1 && opening != first, "then opens as the first time")
    }

    test("what Friday's server missed is said again as soon as it's there (24 Dec)") {
        // a first start that needed Try again: this Mac's calendars came in up to ten minutes later
        let shell = (try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? ""
        check(shell.contains("Server.shared.$state.removeDuplicates().filter { $0 == .ready }.sink"), "each time it's ready")
        let missed = shell.components(separatedBy: "private func serverReady()").last?.components(separatedBy: "\n    }").first ?? ""
        check(missed.contains("calendars.again()") && missed.contains("ShortcutKeeper.shared.again()"), "the calendars and the keys: \(missed)")
        onMain { CalendarBridge().again() }  // calendars not allowed, or not sent: nothing to say (and nothing asked)
    }

    test("opening at login is looked at again as you come back from System Settings (24 Dec)") {
        let shell = (try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? ""
        let settings = shell.components(separatedBy: "struct MacSettings").last ?? ""
        check(settings.contains(".onAppear(perform: look)") && settings.contains("NSApplication.didBecomeActiveNotification)) { _ in look() }"),
              "its note sends you there to switch it on, then went on saying it was off")
        let look = settings.components(separatedBy: "private func look()").last?.components(separatedBy: "\n    }").first ?? ""
        check(look.contains("opensAtLogin = LoginItem.isEnabled") && look.contains("whyNot = nil"), look)
    }

    test("the menus bring Friday's window back, and name no AI you may not have (23 Dec)") {
        let source = (try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? ""
        let menus = source.components(separatedBy: "struct FridayMenus").last?.components(separatedBy: "struct MacSettings").first ?? ""
        check(!menus.isEmpty && !menus.contains("Page.shared.send"), "every page action goes through the window being shown")
        check(source.contains("FridayMenus { app.show(then: $0) }"), "by the app's own show")
        check(menus.contains(#""Ask the AI…""#) && !menus.contains("Claude…"), "the AI you chose, whichever")
    }

    test("the window's look comes along when Friday's port moves (24 Dec, the user's answer)") {
        let defaults = UserDefaults(suiteName: "friday-tests-window")!
        defaults.removePersistentDomain(forName: "friday-tests-window")
        // a page's storage at one address, and what the app's script leaves in it
        let after = { (script: String?, before: [String: String]) -> [String: String] in
            guard let script, let js = JSContext() else { return before }
            js.setObject(before, forKeyedSubscript: "localStorage" as NSString)
            js.evaluateScript("""
            Object.defineProperty(localStorage, "setItem", { value: function (k, v) { this[k] = String(v) } });
            Object.defineProperty(localStorage, "removeItem", { value: function (k) { delete this[k] } });
            """)
            js.evaluateScript(script)
            return js.objectForKeyedSubscript("localStorage")?.toDictionary() as? [String: String] ?? [:]
        }
        let look = #"{"glow":"Today","dockStyle":"Minimal","said":"it's \"so\" </script>"}"#
        check(WindowKeeps.script(port: 8765, defaults: defaults) == nil, "nothing kept yet")
        check(!WindowKeeps.heard(["update": "none"], port: 8765, defaults: defaults), "something else the page says")
        check(WindowKeeps.heard(["window": ["friday-look-v8": look, "friday-drawer-width": "512", "friday-split-break": "0.31",
                                            "friday.googleTasksKey": "secret", "friday-ui": 7] as [String: Any]], port: 8765, defaults: defaults), "told")
        check(WindowKeeps.script(port: 8765, defaults: defaults) == nil, "the same port: the page has them, never put back over what you change")
        let moved = WindowKeeps.script(port: 8766, defaults: defaults)
        check(moved?.contains("secret") == false && defaults.dictionary(forKey: WindowKeeps.defaultsKey)?.description.contains("secret") == false, "only its look is copied")
        check(after(moved, [:]) == ["friday-look-v8": look, "friday-drawer-width": "512", "friday-split-break": "0.31"], "a new port: all of it")
        let old = after(moved, ["friday-look-v8": "{}", "friday-split-day": "0.5", "friday-setup": "half", "friday-clock": "24h"])
        check(old == ["friday-look-v8": look, "friday-drawer-width": "512", "friday-split-break": "0.31", "friday-setup": "half", "friday-clock": "24h"],
              "a port opened long ago: the newest look, and what else that page keeps left alone: \(old)")
        check(WindowKeeps.heard(["window": ["friday-drawer-width": "400"]], port: 8766, defaults: defaults), "and it goes on from there")
        check(after(WindowKeeps.script(port: 8765, defaults: defaults), ["friday-drawer-width": "512", "friday-look-v8": look]) == ["friday-drawer-width": "400"], "back at the first port: as you left it at the second")
        WindowKeeps.forget(defaults)
        check(WindowKeeps.script(port: 8770, defaults: defaults) == nil, "a new test user starts afresh")
        let page = (try? String(contentsOfFile: "Sources/WebView.swift", encoding: .utf8)) ?? "", ear = (try? String(contentsOfFile: "Sources/Updater.swift", encoding: .utf8)) ?? ""
        check(page.contains("WindowKeeps.script(port: Server.port)") && page.contains(".atDocumentStart"), "put back before the page starts")
        check(ear.contains("controller.removeAllUserScripts()") && ear.contains("message.frameInfo.securityOrigin.port"), "once, and by the port the page was at")
        let web = (try? String(contentsOfFile: "../web/src/lib/windowKeeps.ts", encoding: .utf8)) ?? ""
        check(web.contains("^friday-(look-v8|drawer-width|drawer-view|ui|split-.+)$"), "the page keeps them under the names known here")
    }

    test("opening at login says why it stayed as it was (23 Dec: the switch snapped back with no word)") {
        let denied = NSError(domain: "SMAppServiceErrorDomain", code: 1, userInfo: [NSLocalizedDescriptionKey: "Operation not permitted"])
        check(LoginItem.why(wanted: true, status: .enabled, error: nil) == nil, "on: nothing to say")
        check(LoginItem.why(wanted: false, status: .notRegistered, error: nil) == nil, "off")
        let off = LoginItem.why(wanted: true, status: .requiresApproval, error: denied) ?? ""
        check(off == "macOS has Friday switched off. Switch it on under Login Items.", "switched off there: where: \(off)")
        let refused = LoginItem.why(wanted: true, status: .notFound, error: denied) ?? ""
        check(refused.contains("Operation not permitted"), "anything else, in macOS's words: \(refused)")
        check(LoginItem.why(wanted: false, status: .enabled, error: denied)?.isEmpty == false, "and when it won't go off")
    }

    test("switched off by macOS, a button opens Login Items (24 Dec, the user's answer: the note only said where it was)") {
        let settings = ((try? String(contentsOfFile: "Sources/Shell.swift", encoding: .utf8)) ?? "").components(separatedBy: "struct MacSettings").last ?? ""
        let note = settings.components(separatedBy: "if switchedOff {").dropFirst().first?.components(separatedBy: "} else if let whyNot").first ?? ""
        check(note.contains(#"Button("Open Login Items…", action: LoginItem.openSystemSettings)"#), "beside the note, only then: \(note)")
        check(note.contains("LoginItem.switchedOff"), "the same words as after a press")
        let login = (try? String(contentsOfFile: "Sources/LoginItem.swift", encoding: .utf8)) ?? ""
        check(login.contains("SMAppService.openSystemSettingsLoginItems()"), "System Settings, at that page")
        // also when Settings opens, and back from there: switched off while Friday was closed, it said nothing till a press
        let look = settings.components(separatedBy: "private func look()").last?.components(separatedBy: "\n    }").first ?? ""
        check(look.contains("switchedOff = LoginItem.isSwitchedOff"), look)
        check(settings.contains(#"Toggle("Open Friday when you log in""#), "in the words drawn")
        let test = settings.components(separatedBy: "if !TestUser.isTest {").last?.components(separatedBy: "HStack {\n                TextField").first ?? ""
        check(test.contains("Open Login Items…"), "never in Friday Test, which leaves opening at login to your Friday")
    }
}

func saveTests() {
    test("an update waiting for you to quit is dropped when the page says none is (23 Dec)") {
        let cache = URL(fileURLWithPath: "/Users/someone/Library/Caches/Friday/updates")
        let app = URL(fileURLWithPath: "/Users/someone/Library/Caches/Friday/updates/Friday.app")
        check(Updater.asked(["update": "none"], cache: cache) == .drop, "no longer a test user: it doesn't go in")
        check(Updater.asked(["update": "atQuit", "app": app.path], cache: cache) == .atQuit(app), "when you quit")
        check(Updater.asked(["update": "install", "app": app.path], cache: cache) == .install(app), "now")
        check(Updater.asked(["update": "install", "app": "/tmp/Friday.app"], cache: cache) == nil, "never another app")
        check(Updater.asked(["update": "install"], cache: cache) == nil && Updater.asked([:], cache: cache) == nil, "nothing said")
        let source = (try? String(contentsOfFile: "Sources/Updater.swift", encoding: .utf8)) ?? ""
        check(source.contains("case .drop: atQuit = nil"), "and forgotten")
    }

    test("a backup that couldn't be made isn't saved as one, and yours stays (23 Dec)") {
        let answered = { (status: Int) in
            HTTPURLResponse(url: URL(string: "http://127.0.0.1:1/api/backup")!, statusCode: status, httpVersion: nil, headerFields: nil)!
        }
        check(Downloads.refused(answered(500)) && Downloads.refused(answered(422)), "the server's error is no backup")
        check(!Downloads.refused(answered(200)), "a backup is")

        let folder = scratch(), chosen = folder.appendingPathComponent("friday.db")
        try? "yesterday's".write(to: chosen, atomically: true, encoding: .utf8)
        guard let beside = try? Downloads.folder(for: chosen) else { return check(false, "somewhere to write it") }
        check(beside.path != folder.path, "written apart from it while it comes: \(beside.path)")
        try? Downloads.keep(beside.appendingPathComponent("never came"), at: chosen)
        check((try? String(contentsOf: chosen, encoding: .utf8)) == "yesterday's", "broken off: yesterday's is still there")
        let came = beside.appendingPathComponent("friday.db.part")
        try? "today's".write(to: came, atomically: true, encoding: .utf8)
        try? Downloads.keep(came, at: chosen)
        check((try? String(contentsOf: chosen, encoding: .utf8)) == "today's", "whole: in its place")
        check(!FileManager.default.fileExists(atPath: came.path), "and moved, not copied")
        let fresh = folder.appendingPathComponent("new.db"), again = beside.appendingPathComponent("again")
        try? "new".write(to: again, atomically: true, encoding: .utf8)
        try? Downloads.keep(again, at: fresh)
        check((try? String(contentsOf: fresh, encoding: .utf8)) == "new", "a name that wasn't there")
        Downloads.clear(again)
        check(!FileManager.default.fileExists(atPath: beside.path), "nothing left beside it")
    }

    test("a backup that has nowhere to come to says so; only Cancel says nothing (24 Dec)") {
        // the disk refused Friday's folder there: the panel closed, no file came, and nothing was said
        do {
            _ = try Downloads.folder(for: URL(fileURLWithPath: "/Volumes/not a disk \(UUID().uuidString)/friday.db"))
            check(false, "no such disk: refused")
        } catch { check(!error.localizedDescription.isEmpty, "why, in macOS's words") }
        let page = (try? String(contentsOfFile: "Sources/WebView.swift", encoding: .utf8)) ?? ""
        let answer = page.components(separatedBy: "panel.begin { answer in").dropFirst().first?.components(separatedBy: "func downloadDidFinish").first ?? ""
        check(answer.contains("try Downloads.folder(for: chosen)") && answer.contains("self.say(error.localizedDescription)"), answer)
    }

    test("an update from another disk, cut short, leaves the old Friday as it was (24 Dec)") {
        // moved in from another disk it's copied, and the disk filled: half a Friday stayed, the old one inside it
        for reopen in [true, false] {
            let files = FileManager.default, root = scratch()
            let app = root.appendingPathComponent("Applications/Friday.app"), staged = root.appendingPathComponent("updates/0.2.0/Friday.app")
            let bin = root.appendingPathComponent("bin"), opened = root.appendingPathComponent("opened")
            for (place, version) in [(app, "old"), (staged, "new")] {
                try? files.createDirectory(at: place.appendingPathComponent("Contents"), withIntermediateDirectories: true)
                try? version.write(to: place.appendingPathComponent("Contents/version"), atomically: true, encoding: .utf8)
                try? "more".write(to: place.appendingPathComponent("Contents/more"), atomically: true, encoding: .utf8)
            }
            try? files.createDirectory(at: bin, withIntermediateDirectories: true)
            // `mv` stood in for, as between two disks once one is full: what it's moving out of updates stops half-way
            for (name, script) in [("mv", """
                #!/bin/sh
                case "$1" in
                  */updates/*) mkdir -p "$2/Contents" && cp "$1/Contents/version" "$2/Contents/"; echo "No space left on device" >&2; exit 1;;
                  *) exec /bin/mv "$@";;
                esac
                """), ("open", "#!/bin/sh\necho \"$1\" > '\(opened.path)'\n")] {
                let file = bin.appendingPathComponent(name)
                try? script.write(to: file, atomically: true, encoding: .utf8)
                chmod(file.path, 0o755)
            }
            let gone = Process()
            gone.executableURL = URL(fileURLWithPath: "/usr/bin/true")
            try? gone.run()
            gone.waitUntilExit()
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/bin/sh")
            process.arguments = Updater.swapArguments(pid: gone.processIdentifier, app: app, staged: staged, reopen: reopen, updates: root.appendingPathComponent("updates"))
            process.environment = ["PATH": "\(bin.path):/usr/bin:/bin"]
            process.standardError = FileHandle.nullDevice
            try? process.run()
            process.waitUntilExit()
            let now = try? String(contentsOf: app.appendingPathComponent("Contents/version"), encoding: .utf8)
            check(now == "old" && files.fileExists(atPath: app.appendingPathComponent("Contents/more").path), "the old one, whole: \(now ?? "none")")
            let beside = (try? files.contentsOfDirectory(atPath: app.deletingLastPathComponent().path)) ?? []
            check(beside == ["Friday.app"], "nothing half-made beside it: \(beside)")
            check((try? files.contentsOfDirectory(atPath: app.path)) == ["Contents"], "nor inside it")
            check(files.fileExists(atPath: opened.path) == reopen, "opened again if it was to be")
            check(process.terminationStatus == 1, "it says it failed")
        }
    }
}
