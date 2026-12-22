import XCTest

/// The tour App Review watches (12 Dec, App Store Connect: a reviewer without a Mac sees how the app works with one):
/// Friday on your iPhone linked to a Mac's Friday (the screen tests' demo, Alex's Thursday at 2pm, through the stand-in
/// for iCloud), at a watchable pace: the day, the Now bar, a block moved and locked, an event made where it's held, a
/// to-do added, then the other tabs. iPhone/review-video.sh records it. Not one of the screen tests' suites.
final class FridayPhoneReviewTour: XCTestCase {
    let app = XCUIApplication()
    let given = ProcessInfo.processInfo.environment

    override func setUp() {
        continueAfterFailure = false
        app.launchEnvironment["FRIDAY_STANDIN"] = given["FRIDAY_STANDIN"] ?? ""
        app.launchEnvironment["FRIDAY_SHIFT_MINUTES"] = given["FRIDAY_SHIFT_MINUTES"] ?? "0"
        if let sample = given["FRIDAY_SAMPLE"] { app.launchEnvironment["FRIDAY_SAMPLE"] = sample }
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"  // never what a run before left
        app.launch()
    }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

    func pause(_ seconds: UInt32 = 2) { sleep(seconds) }

    func testTheTour() {
        let view = app.buttons["View"]
        XCTAssert(view.waitForExistence(timeout: 90), "the Mac's plan on the phone")
        if view.value as? String != "Day" {  // the calendar keeps the view last chosen
            view.tap()
            app.buttons["Day"].tap()
        }
        pause(4)  // the day: classes, work, meals; the timer docked over the tabs
        app.staticTexts["now.title"].tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        pause(3)  // what's on now, opened: a slice of the day, the time on the now line
        app.swipeDown(velocity: .fast)
        pause()
        // 1.0.1 (16 Dec): something else timed alongside, from its card: two timers as equals, each its own Pause and
        // Done
        let paper = block("Research paper")
        XCTAssert(paper.waitForExistence(timeout: 5))
        paper.tap()
        let along = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Alongside")).firstMatch
        XCTAssert(along.waitForExistence(timeout: 5))
        pause()
        along.tap()
        pause()
        app.swipeDown(velocity: .fast)
        let part = app.buttons.matching(identifier: "now.part").firstMatch
        XCTAssert(part.waitForExistence(timeout: 5), "the Now bar in halves")
        pause(2)
        part.tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        pause(3)
        app.buttons["Pause the timer on Research paper"].tap()  // one paused from its own column; the other goes on
        pause(2)
        app.swipeDown(velocity: .fast)
        pause()
        // hold a block and drag it: pinned where it's let go, the Mac told
        let gym = block("Gym")
        XCTAssert(gym.waitForExistence(timeout: 5))
        let from = gym.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.3))
        from.press(forDuration: 0.8, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 75)), withVelocity: .slow,
                   thenHoldForDuration: 0.6)
        XCTAssert(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Pinned Gym")).firstMatch
            .waitForExistence(timeout: 20), "the Mac's answer")
        pause(3)
        // its card: lock it there
        let pinned = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH %@ AND label ENDSWITH %@", "Pinned", "Gym")).firstMatch
        XCTAssert(pinned.waitForExistence(timeout: 10))
        pinned.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.3)).tap()
        XCTAssert(app.buttons["Lock here"].waitForExistence(timeout: 5))
        pause()
        app.buttons["Lock here"].tap()
        XCTAssert(app.buttons["Unlock"].waitForExistence(timeout: 5))
        pause(3)
        app.swipeDown(velocity: .fast)
        pause()
        // hold an empty time: a new event there
        app.swipeUp(velocity: .slow)
        let hour = app.staticTexts["10pm"]
        XCTAssert(hour.waitForExistence(timeout: 5))
        hour.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).withOffset(CGVector(dx: 200, dy: 20))
            .press(forDuration: 0.9)
        let title = app.textFields["event.title"]
        XCTAssert(title.waitForExistence(timeout: 5), "New event, where it was held")
        title.typeText("Call home")
        pause()
        app.buttons["Add"].tap()
        XCTAssert(block("Call home").waitForExistence(timeout: 5))
        pause(3)
        // a to-do, the way you'd say it
        app.tabBars.buttons["To-do"].tap()
        pause()
        app.buttons["Add a to-do"].tap()
        let field = app.textFields["todo.add"]
        XCTAssert(field.waitForExistence(timeout: 5))
        field.typeText("Read chapter 7 ~45m due Mon")
        pause()
        app.buttons["Add"].tap()
        pause(4)
        // the rest: Meals & sleep, the Inbox, the month
        let meals = app.tabBars.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Meals")).firstMatch
        if meals.exists {
            meals.tap()
            pause(3)
        }
        app.tabBars.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Inbox")).firstMatch.tap()
        pause(3)
        app.tabBars.buttons["Calendar"].tap()
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        pause(4)
        app.buttons["View"].tap()
        app.buttons["Day"].tap()
        pause(2)
    }
}
