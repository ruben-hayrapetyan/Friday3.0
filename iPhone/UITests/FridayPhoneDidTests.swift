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

    func looks(_ look: String) -> [XCUIElement] {
        app.descendants(matching: .any).matching(identifier: "block.\(look)").allElementsBoundByIndex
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
        app.staticTexts["now.title"].press(forDuration: 1.2)  // its menu: what's timed alongside, with Done and Stop
        let stop = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Stop timing")).firstMatch
        XCTAssert(stop.waitForExistence(timeout: 5))
        shot("9-alongside-menu")
        stop.tap()
        let one = NSPredicate { _, _ in self.looks("running").count == 1 }
        wait(for: [XCTNSPredicateExpectation(predicate: one, object: nil)], timeout: 10)
        XCTAssert(!app.staticTexts["now.detail"].label.contains("+1"), "stopped at once")
        // a planned block's card, as the Mac's (11 Dec: "all the options as in mac - like alongside, start, etc etc")
        let planned = block("Seminar paper")  // work planned later today (the first run's)
        XCTAssert(planned.waitForExistence(timeout: 10) && scrolled(to: planned), "a planned block to open")
        planned.tap()
        XCTAssert(app.staticTexts["detail.title"].waitForExistence(timeout: 5))
        for option in ["Switch", "Alongside", "Done", "Might not happen", "Pin here", "Delete"] {
            XCTAssert(app.buttons.matching(NSPredicate(format: "label CONTAINS[c] %@", option)).firstMatch.exists, "\(option) on the card")
        }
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
