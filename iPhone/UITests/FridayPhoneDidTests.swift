import XCTest

/// What you did beside what you're timing (11 Dec, the user: "i'm timing laundry now and i did some chem prep, then
/// got breakfast, then did more chem prep but none of that shows cuz the current timinig is overshadowwing all of
/// that"). Run by tests/system/test_iphone_app.py once Alex's Friday is timing two things since lunchtime, with a
/// sitting logged and lunch eaten in those hours.
final class FridayPhoneDidTests: XCTestCase {
    let given = ProcessInfo.processInfo.environment
    var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchEnvironment["FRIDAY_STANDIN"] = given["FRIDAY_STANDIN"] ?? "http://127.0.0.1:8790/"
        app.launchEnvironment["FRIDAY_SHIFT_MINUTES"] = given["FRIDAY_SHIFT_MINUTES"] ?? "0"
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"  // never what the test before left
        app.launchHeard()
    }

    func shot(_ name: String) {
        let screenshot = XCUIScreen.main.screenshot()
        if let folder = given["SHOTS"] {
            try? screenshot.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent("\(name).png"))
        }
    }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

    func scrolled(to element: XCUIElement, tries: Int = 12) -> Bool {
        for _ in 0..<tries where !(element.exists && element.isHittable) { app.swipeUp() }
        return element.exists && element.isHittable
    }

    func containing(_ words: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    /// Equals: the same size within a point, side by side on one line (`across`) or one under another at one edge.
    func alike(_ them: [XCUIElement], across: Bool, _ what: String) {
        let frames = them.map(\.frame)
        guard let first = frames.first else { return XCTFail("\(what): none") }
        for f in frames {
            XCTAssert(abs(f.width - first.width) < 1.5 && abs(f.height - first.height) < 1.5, "\(what) alike in size: \(frames)")
            XCTAssert(across ? abs(f.minY - first.minY) < 1 : abs(f.minX - first.minX) < 1, "\(what) lined up: \(frames)")
        }
        for (a, b) in zip(frames, frames.dropFirst()) {
            XCTAssert(across ? a.maxX <= b.minX + 1 : a.maxY <= b.minY + 1, "\(what) in order, apart: \(frames)")
        }
    }

    func looks(_ look: String) -> [XCUIElement] {
        app.descendants(matching: .any).matching(identifier: "block.\(look)").allElementsBoundByIndex
    }

    func testMealsAndSleepAreTappedFromTheirTab() {
        // 11 Dec, the user: "if i have it selected, start and stop meals and sleep from the app so add those two in a
        // single tab": both tracked here, so both, named so
        let tab = app.tabBars.buttons["Meals & sleep"]
        XCTAssert(tab.waitForExistence(timeout: 90), "the tab, named for what's tracked")
        tab.tap()
        XCTAssert(app.descendants(matching: .any)["meals.card"].waitForExistence(timeout: 5))
        XCTAssert(app.descendants(matching: .any)["sleep.card"].exists)
        shot("10-meals-sleep")
        app.buttons["Snack"].tap()
        XCTAssert(app.buttons["Done eating"].waitForExistence(timeout: 2), "eating a snack at once")
        XCTAssert(containing("Eating snack since").exists, "said so")
        app.buttons["Done eating"].tap()
        XCTAssert(containing("Snack").waitForExistence(timeout: 2) && !app.buttons["Done eating"].exists, "on today's list")
        app.buttons["Take a nap"].tap()
        XCTAssert(app.buttons["I'm up"].waitForExistence(timeout: 2) && containing("Napping since").exists, "napping at once")
        app.buttons["I'm up"].tap()
        XCTAssert(app.buttons["Take a nap"].waitForExistence(timeout: 2), "up at once")
        app.tabBars.buttons["Calendar"].tap()
    }

    func testWhatYouDidSitsBesideWhatYoureTimingAndTheOneAlongsideStops() {
        let found = app.descendants(matching: .any).matching(identifier: "block.running").firstMatch.waitForExistence(timeout: 90)
        if !found { shot("debug-did") }  // what showed instead, to look at
        XCTAssert(found)
        let running = looks("running")
        XCTAssertEqual(running.count, 2, "both timers")
        let did = looks("sitting") + looks("meal")
        XCTAssert(!looks("sitting").isEmpty && !looks("meal").isEmpty, "the sitting and the lunch")
        for timer in running {
            for other in did where timer.frame.minY < other.frame.maxY && other.frame.minY < timer.frame.maxY {
                let apart = timer.frame.maxX <= other.frame.minX + 1 || other.frame.maxX <= timer.frame.minX + 1
                XCTAssert(apart, "\(other.label) beside \(timer.label), not under it: \(other.frame) \(timer.frame)")
            }
        }
        // two timed: the Now bar in two equal halves, in the order they were started, neither of them "also" (16 Dec,
        // the user: "if there are concurrent timers for both to look equally as important being timed")
        let parts = { self.app.buttons.matching(identifier: "now.part").allElementsBoundByIndex }
        XCTAssertEqual(parts().count, 2, "a half each")
        alike(parts(), across: true, "the Now bar's halves")
        XCTAssert(parts()[0].label != parts()[1].label && parts().allSatisfy { $0.label.hasPrefix("Timing: ") }, "\(parts().map(\.label))")
        let noon = String(parts()[0].label.dropFirst("Timing: ".count))  // started at noon, the 1pm one beside it
        shot("9-did")
        // tapped, the sheet: a column each, alike, each its own Pause and Done; the slice of the day under them
        parts()[1].tap()
        let sheetTitle = app.staticTexts["now.sheet.title"]
        XCTAssert(sheetTitle.waitForExistence(timeout: 5), "what's on now, opened")
        XCTAssertEqual(sheetTitle.label, "Timing two things")
        let timers = { self.app.descendants(matching: .any).matching(identifier: "now.timer").allElementsBoundByIndex }
        XCTAssertEqual(timers().count, 2)
        alike(timers(), across: true, "the columns")
        XCTAssert(timers()[0].frame.minX < timers()[1].frame.minX && timers()[0].label.contains(noon), "noon's first: \(timers().map(\.label))")
        for verb in ["Pause the timer on", "Done: stop the timer on"] {
            XCTAssertEqual(app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", verb)).count, 2, "\(verb), on each")
        }
        XCTAssert(app.descendants(matching: .any)["now.slice"].exists, "the slice of the day")
        shot("9-now")
        app.buttons["Show on the calendar"].tap()
        let closed = NSPredicate { _, _ in !self.app.staticTexts["now.sheet.title"].exists }
        wait(for: [XCTNSPredicateExpectation(predicate: closed, object: nil)], timeout: 5)
        // a planned block's card, as the Mac's (11 Dec: "all the options as in mac - like alongside, start, etc etc")
        let planned = block("Seminar paper")  // work planned later today (the first run's)
        XCTAssert(planned.waitForExistence(timeout: 10) && scrolled(to: planned), "a planned block to open")
        planned.tap()
        XCTAssert(app.staticTexts["detail.title"].waitForExistence(timeout: 5))
        for option in ["Switch", "Alongside", "Done", "Might not happen", "Pin here", "Delete"] {
            XCTAssert(app.buttons.matching(NSPredicate(format: "label CONTAINS[c] %@", option)).firstMatch.exists, "\(option) on the card")
        }
        // three never share a row: Switch takes the width, Alongside and Done the row under it (11 Dec: "Along- side")
        let switching = app.buttons["Switch: time this instead"]
        let along = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Alongside")).firstMatch
        let tick = app.buttons["Mark it done"]
        XCTAssert(switching.frame.width > along.frame.width * 1.7, "Switch across: \(switching.frame) \(along.frame)")
        XCTAssert(abs(along.frame.midY - tick.frame.midY) < 2 && abs(along.frame.height - tick.frame.height) < 2
                  && along.frame.minY > switching.frame.maxY, "Alongside and Done together under it, alike")
        shot("9-card")
        app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Alongside")).firstMatch.tap()
        XCTAssert(app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Pause")).firstMatch.waitForExistence(timeout: 5),
                  "timed now: the card offers Pause, and stays open")
        app.swipeDown(velocity: .fast)
        // three timed (Friday's most): thirds, alike, at once; the sheet's three rows, alike, the oldest on top
        let three = NSPredicate { _, _ in parts().count == 3 }
        wait(for: [XCTNSPredicateExpectation(predicate: three, object: nil)], timeout: 5)
        alike(parts(), across: true, "the Now bar's thirds")
        XCTAssert(parts()[2].label.hasSuffix("Seminar paper"), "the newest last: \(parts().map(\.label))")
        shot("9-three-bar")
        parts()[0].tap()
        XCTAssert(sheetTitle.waitForExistence(timeout: 5))
        XCTAssertEqual(sheetTitle.label, "Timing three things")
        XCTAssertEqual(timers().count, 3)
        alike(timers(), across: false, "the rows")
        XCTAssert(timers()[0].label.contains(noon), "noon's on top: \(timers().map(\.label))")
        shot("9-three")
        // noon's paused from its own row: the other two go on, the sheet open, in columns again
        app.buttons["Pause the timer on \(noon)"].tap()
        let two = NSPredicate { _, _ in timers().count == 2 && sheetTitle.label == "Timing two things" }
        wait(for: [XCTNSPredicateExpectation(predicate: two, object: nil)], timeout: 5)
        XCTAssert(!timers().contains { $0.label.contains(noon) }, "noon's stopped at once")
        app.swipeDown(velocity: .fast)
        XCTAssertEqual(parts().count, 2)
        // an event's calendar, changed as Calendar changes it (11 Dec: "no way to easily change the clanedar of an
        // event"): Study group, made on the phone and only in Friday, onto Home
        let group = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", Study group")).firstMatch
        XCTAssert(group.waitForExistence(timeout: 10) && scrolled(to: group))
        group.tap()
        let row = app.buttons["calendar.row"]
        XCTAssert(row.waitForExistence(timeout: 5) && row.label.contains("Only Friday"), "its calendar: \(row.label)")
        row.tap()
        XCTAssert(app.navigationBars["Calendar"].waitForExistence(timeout: 5), "the calendars, as Calendar lists them")
        shot("9-calendars")
        let home = app.buttons["calendar.home"]  // On My Mac's Home, under your Google calendars
        XCTAssert(scrolled(to: home), "Home, listed")
        home.tap()
        XCTAssert(row.waitForExistence(timeout: 5))
        let moved = NSPredicate { _, _ in self.app.buttons["calendar.row"].label.contains("Home") }
        wait(for: [XCTNSPredicateExpectation(predicate: moved, object: nil)], timeout: 5)
        shot("9-moved")
    }

    func testYourHandsSkipEditMoveResizeLockAndMakeAsOnTheMac() {
        // 12 Dec, the user: "why does my phone show events that i'm skipping" ... "make it show the same kinds of things
        // as a mac (and also you should be able to do the same kinds of event manipulations as mac (locking, making,
        // moving etc))"
        let advising = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", Advising appointment")).firstMatch
        XCTAssert(advising.waitForExistence(timeout: 60) && scrolled(to: advising))
        advising.tap()
        app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Skip it")).firstMatch.tap()
        app.swipeDown(velocity: .fast)
        let skipped = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@ AND label ENDSWITH %@", "Not going", "Advising appointment")).firstMatch
        XCTAssert(skipped.waitForExistence(timeout: 5), "not going: drawn so, at once")
        shot("11-not-going")
        skipped.tap()  // its details, as the Mac's event editor changes them
        XCTAssert(app.buttons["event.edit"].waitForExistence(timeout: 5))
        app.buttons["event.edit"].tap()
        XCTAssert(app.navigationBars["Edit event"].waitForExistence(timeout: 5))
        let place = app.textFields["Location"]
        place.tap()
        place.typeText("Day Hall 360")
        app.buttons["Save"].tap()
        XCTAssert(containing("Day Hall 360").waitForExistence(timeout: 5), "its place, at once")
        app.swipeDown(velocity: .fast)
        // read in one picture of the screen: asked one by one, a plan landing between two took the next away (22 Dec)
        let papers = { () -> [String] in
            func blocks(_ e: XCUIElementSnapshot) -> [String] {
                (e.identifier == "block" && e.label.hasSuffix("Seminar paper") ? ["\(e.label) \(e.frame)"] : []) + e.children.flatMap(blocks)
            }
            return (try? self.app.snapshot()).map(blocks) ?? []
        }
        // the Mac's plan settled: the paper's blocks the same for 20 seconds. Its last plan lands about 16 seconds after a
        // move, after 11 with nothing new (22 Dec: three still seconds were taken for settled, and the block held was let
        // go as that plan landed)
        let settled = {
            var last = papers(), since = Date()
            let start = since
            while Date().timeIntervalSince(since) < 20 && Date().timeIntervalSince(start) < 120 {
                sleep(1)
                let now = papers()
                if now != last { (last, since) = (now, Date()) }
            }
        }
        // a work block held and dragged an hour later: pinned there, its time said as it moves (18 Dec, task 15: the
        // paper at 11–11:30pm went past midnight, off the day, and wasn't seen pinned: a drag now stops at the day's end)
        // its earliest block, mid-evening: the day's end is a test of its own (testABlockDraggedPastTheDaysEndStaysOnTheDay),
        // and a pin late in the wind-down is the Mac's planner's to move again (18 Dec)
        XCTAssert(block("Seminar paper").waitForExistence(timeout: 10))
        let earliest = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", Seminar paper"))
            .allElementsBoundByIndex.min { $0.frame.minY < $1.frame.minY }?.label ?? ""
        let paper = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label == %@", earliest)).firstMatch
        XCTAssert(paper.waitForExistence(timeout: 10) && scrolled(to: paper))
        let was = paper.label
        let from = paper.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.15))
        from.press(forDuration: 0.8, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 60)))
        let pinned = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@ AND label ENDSWITH %@", "Pinned", "Seminar paper")).firstMatch
        XCTAssert(pinned.waitForExistence(timeout: 5), "moved, pinned there: \(was); now \(papers())")
        shot("11-moved")
        // the Mac's answer, in Friday's words (never its log's "2026-11-12T18:15"), then its plan made again with it
        let answered = app.staticTexts.matching(NSPredicate(format: "label MATCHES %@", "Pinned Seminar paper: [0-9:]+(am|pm)?–[0-9:]+(am|pm)")).firstMatch  // where it was let go (a drag's length varies a little)
        XCTAssert(answered.waitForExistence(timeout: 20), "the Mac's answer, as the Mac's page words it")
        XCTAssert(!app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "T18:")).firstMatch.exists)
        let optimistic = pinned.label
        let replanned = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@ AND label ENDSWITH %@ AND label != %@", "Pinned", "Seminar paper", optimistic)).firstMatch
        _ = replanned.waitForExistence(timeout: 15)
        // the Mac's plan settled: it can pass through another before its last (13 Dec: "Pinned 4:45–7:15pm", then the
        // final one), and a hold whose block a new plan rearranges is let go, never moved to another block
        settled()
        // held and let go: its edges to drag, on that block (13 Dec: on another, and the wrong one was pinned and
        // locked); its start, half an hour later (near its top: the toast is below)
        XCTAssert(pinned.waitForExistence(timeout: 5), "still pinned once the Mac's plan settled: \(papers())")
        let heldFrame = pinned.frame
        pinned.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.08)).press(forDuration: 0.8)
        let top = app.descendants(matching: .any)["handle.top"]
        let shown = top.waitForExistence(timeout: 5)
        shot("11-handles")
        XCTAssert(shown && app.descendants(matching: .any)["handle.bottom"].exists, "its edges, as Calendar's dots")
        XCTAssert(abs(top.frame.midY - heldFrame.minY) < 12, "on the block held: \(top.frame) for \(heldFrame); \(papers())")
        let long = pinned.label
        top.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
            .press(forDuration: 0.05, thenDragTo: top.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).withOffset(CGVector(dx: 0, dy: 30)))
        let shorter = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@ AND label ENDSWITH %@ AND label != %@", "Pinned", "Seminar paper", long)).firstMatch
        XCTAssert(shorter.waitForExistence(timeout: 5), "its start half an hour later: \(long)")
        // locked from its card (a tap on it, selected, opens it, as Calendar's)
        shorter.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.08)).tap()
        XCTAssert(app.buttons["Lock here"].waitForExistence(timeout: 5))
        app.buttons["Lock here"].tap()
        let unlock = app.buttons["Unlock"].waitForExistence(timeout: 3)
        shot("11-locked")
        XCTAssert(unlock, "locked at once, the card open")
        app.swipeDown(velocity: .fast)
        let locked = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@ AND label ENDSWITH %@", "Locked", "Seminar paper")).firstMatch
        XCTAssert(locked.waitForExistence(timeout: 5), "its lock on the calendar")
        // an empty time held: a new event there
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Friday, Nov 13")).firstMatch.tap()
        for _ in 0..<4 { app.swipeDown() }
        // the day's first hour, empty: 4am once; since 17 Dec the Mac's Waking hours start the day at its wake
        let first = ["12am", "1am", "2am", "3am", "4am", "5am", "6am", "7am", "8am", "9am"].lazy
            .map { self.app.staticTexts[$0] }.first { $0.waitForExistence(timeout: 1) }
        XCTAssert(first != nil, "the day's first hour")
        guard let early = first else { return }
        early.tap()  // the swipes' scroll stopped first, as a finger does: a touch on a moving list only stops it
        early.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).withOffset(CGVector(dx: 200, dy: 20)).press(forDuration: 0.9)
        let made = app.navigationBars["New event"].waitForExistence(timeout: 5)
        shot("11-new-at")
        XCTAssert(made, "New event, where it was held")
        XCTAssert(containing("Nov 13, 2026").exists, "on that day")
        app.buttons["Cancel"].tap()
        app.buttons["Today"].tap()
    }
}
