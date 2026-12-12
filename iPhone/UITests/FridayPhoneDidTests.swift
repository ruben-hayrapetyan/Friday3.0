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
        app.launch()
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
        XCTAssert(app.descendants(matching: .any).matching(identifier: "block.running").firstMatch.waitForExistence(timeout: 90))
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
        XCTAssert(app.staticTexts["now.detail"].label.contains("+1"), "the Now bar says one more is timed")
        shot("9-did")
        // tapped, the Now bar opens as a player does (11 Dec: "i don't like the 'mark it done' popup"): the dial, and
        // what's timed alongside as a row with Done and Stop
        app.staticTexts["now.title"].tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5), "what's on now, opened")
        let timedRow = app.descendants(matching: .any)["now.alongside"]
        XCTAssert(timedRow.waitForExistence(timeout: 5), "the one timed alongside, a row of its own")
        let stop = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Stop timing")).firstMatch
        let done = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Done: stop it")).firstMatch
        XCTAssert(stop.exists && done.exists, "Done and Stop on its row")
        XCTAssert(abs(stop.frame.maxX - timedRow.frame.maxX) < 20 && abs(stop.frame.midY - done.frame.midY) < 2,
                  "at the row's end, side by side: \(stop.frame) \(done.frame) \(timedRow.frame)")
        shot("9-now")
        stop.tap()
        let one = NSPredicate { _, _ in self.looks("running").count == 1 }
        wait(for: [XCTNSPredicateExpectation(predicate: one, object: nil)], timeout: 10)
        XCTAssert(!app.staticTexts["now.detail"].label.contains("+1"), "stopped at once")
        XCTAssert(app.staticTexts["now.sheet.title"].exists && !timedRow.exists, "the sheet stays open, the row gone")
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
        XCTAssert(app.staticTexts["now.detail"].label.contains("+1"), "timed alongside at once")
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
}
