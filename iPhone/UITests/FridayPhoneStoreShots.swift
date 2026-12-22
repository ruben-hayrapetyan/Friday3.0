import XCTest

/// The App Store's screenshots (12 Dec, App Store Connect): the app on the sample week it carries (Alex's made-up
/// Thursday at 2pm), without the sample's banner, at 6.3" or 6.9" (iPhone/store-shots.sh runs it on an iPhone 17 Pro or Pro Max).
/// Not one of the screen tests' suites: they name theirs.
final class FridayPhoneStoreShots: XCTestCase {
    let app = XCUIApplication()

    override func setUp() {
        continueAfterFailure = false
        app.launchEnvironment["FRIDAY_STANDIN"] = ""  // no Mac: the sample opens on its own
        app.launchEnvironment["FRIDAY_SAMPLE"] = "quiet"
        app.launchEnvironment["FRIDAY_HOLD_CLOCK"] = "1"  // the now line at the status bar's minute
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"  // never what a run before left
        app.launch()
    }

    func shot(_ name: String) {
        let screenshot = XCUIScreen.main.screenshot()
        if let folder = ProcessInfo.processInfo.environment["SHOTS"] {
            try? screenshot.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent("\(name).png"))
        }
    }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

    /// The calendar as a day: it keeps the view you last chose, from one launch to the next.
    func dayView() {
        let view = app.buttons["View"]
        XCTAssert(view.waitForExistence(timeout: 20))
        if view.value as? String != "Day" {
            view.tap()
            app.buttons["Day"].tap()
        }
        let day = NSPredicate(format: "value == %@", "Day")
        wait(for: [XCTNSPredicateExpectation(predicate: day, object: view)], timeout: 5)
    }

    func testTheSixShots() {
        dayView()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 20))
        XCTAssert(!app.descendants(matching: .any)["sample.banner"].exists, "no banner in the App Store's")
        sleep(1)
        shot("1-day")  // the day, at 2pm: what's on, the timer, the hours after
        app.staticTexts["now.title"].tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        sleep(1)
        // its now line at the status bar's minute, however long the tour has taken (16 Dec: 2:09 over a 2:10pm line)
        // (the minute from the script, off the sample itself: 22 Dec, the sample was remade at 2pm, and 2:09 stood here)
        let slice = app.descendants(matching: .any)["now.slice"].label
        let minute = ProcessInfo.processInfo.environment["MINUTE"] ?? "?"
        XCTAssert(slice.components(separatedBy: ", ").contains(minute), "\(minute), the status bar's minute: \(slice)")
        shot("2-now")  // the Now bar, opened
        app.swipeDown(velocity: .fast)
        let closed = NSPredicate(format: "exists == false")
        wait(for: [XCTNSPredicateExpectation(predicate: closed, object: app.staticTexts["now.sheet.title"])], timeout: 5)
        // an assignment's card, Friday evening: what's left, its due, pin, lock, might not happen
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Friday, Nov 13")).firstMatch.tap()
        let friday = NSPredicate(format: "label == %@", "Friday, Nov 13")
        wait(for: [XCTNSPredicateExpectation(predicate: friday, object: app.staticTexts["calendar.day"])], timeout: 5)
        let physics = block("Physics problem set 9")
        XCTAssert(physics.waitForExistence(timeout: 5),
                  "Friday's blocks: \(app.descendants(matching: .any).matching(identifier: "block").allElementsBoundByIndex.map(\.label))")
        for _ in 0..<6 where !physics.isHittable { app.swipeUp(velocity: .slow) }
        physics.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)).tap()
        XCTAssert(app.buttons["Lock here"].waitForExistence(timeout: 5))
        sleep(1)
        // on a smaller phone the card's last buttons run under the screen's edge (14 Dec, 6.3"): pulled up, whole
        if app.buttons["Lock here"].frame.maxY > app.windows.firstMatch.frame.maxY - 30 {
            app.staticTexts["detail.title"].coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
                .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.1)))
            sleep(1)
        }
        shot("3-card")
        app.swipeDown(velocity: .fast)
        app.buttons["Today"].tap()
        app.tabBars.buttons["To-do"].tap()
        sleep(1)
        shot("4-todo")
        app.tabBars.buttons["Calendar"].tap()
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        XCTAssert(app.descendants(matching: .any)["day.list"].waitForExistence(timeout: 5))
        sleep(1)
        shot("5-month")
        dayView()  // back to the day, as it was
        let meals = app.tabBars.buttons.matching(NSPredicate(format: "label CONTAINS %@", "Meals")).firstMatch
        XCTAssert(meals.waitForExistence(timeout: 5))
        meals.tap()
        XCTAssert(app.descendants(matching: .any)["meals.card"].waitForExistence(timeout: 5), "the Meals & sleep tab")
        sleep(1)
        shot("6-meals-sleep")
    }
}
