import XCTest

/// The App Store's app preview (12 Dec, App Store Connect: 15 to 30 seconds, only the app itself, and it plays muted
/// in search, so its first seconds must make sense without sound): the sample week the app carries, without its
/// banner, at a pace that reads: the day with something being timed, a block dragged to a new time (its time shown as
/// it moves), what's being timed opened, a block locked from its card, the day again. It marks when the app is on
/// screen and when it's done (PREVIEW from/to), so tests/phone/app_preview.py cuts exactly that. Not one of the screen
/// tests' suites.
final class FridayPhonePreviewTour: XCTestCase {
    let app = XCUIApplication()

    override func setUp() {
        continueAfterFailure = false
        app.launchEnvironment["FRIDAY_STANDIN"] = ""  // no Mac: the sample, opened on its own
        app.launchEnvironment["FRIDAY_SAMPLE"] = "quiet"
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"  // never what a run before left
        app.launch()
    }

    func mark(_ what: String) { print("PREVIEW \(what) \(Date().timeIntervalSince1970)") }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

    func testThePreview() {
        let view = app.buttons["View"]
        XCTAssert(view.waitForExistence(timeout: 30))
        if view.value as? String != "Day" {  // the calendar keeps the view last chosen
            view.tap()
            app.buttons["Day"].tap()
            sleep(1)
        }
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 10))
        sleep(1)
        mark("from")
        sleep(2)  // the day at 2pm: classes, meals, work; math homework being timed
        let gym = block("gym")
        XCTAssert(gym.waitForExistence(timeout: 5))
        let from = gym.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.3))
        from.press(forDuration: 0.6, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 90)), withVelocity: 120,
                   thenHoldForDuration: 1.2)  // its new time showing as it moves
        sleep(1)  // pinned there, said so
        app.staticTexts["now.title"].tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        sleep(2)  // what's being timed, opened
        app.swipeDown(velocity: .fast)
        sleep(1)
        let math = block("MATH 1910 WebWork 9")
        XCTAssert(math.waitForExistence(timeout: 5))
        let planned = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label BEGINSWITH %@ AND label ENDSWITH %@", "7:45", "MATH 1910 WebWork 9")).firstMatch
        (planned.exists ? planned : math).coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.3)).tap()
        let lock = app.buttons["Lock here"]
        if lock.waitForExistence(timeout: 5) {
            sleep(1)
            lock.tap()
            sleep(1)  // locked, the card still open
        }
        app.swipeDown(velocity: .fast)
        sleep(2)  // the day again, the homework locked where it is
        mark("to")
    }
}
