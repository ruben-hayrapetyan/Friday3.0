import XCTest

/// The App Store's app preview (12 Dec, App Store Connect: 15 to 30 seconds, only the app itself, and it plays muted
/// in search, so it must make sense without sound): the sample week the app carries, without its banner. Every page,
/// one after another at a pace that keeps moving (14 Dec, the user: "it only shows the first page. make it show all of
/// the pages", "you don't have to wait like 3 seconds between actions"): the day with something being timed, what's
/// being timed opened, the month slid to the next, To-do with one ticked off, Meals & sleep, and the Inbox's question
/// (a card's lock and a second timer are left out: with them the tour ran past 30 seconds). It marks when the app is on
/// screen, when it's done and when it closes the app (PREVIEW from/to/gone), so tests/phone/app_preview.py cuts exactly
/// that. Not one of the screen tests' suites.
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

    /// A beat for the eye: long enough to see what just changed, never a wait.
    func beat(_ seconds: Double = 0.8) { Thread.sleep(forTimeInterval: seconds) }

    func tab(_ words: String) -> XCUIElement {
        app.tabBars.buttons.matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    func testThePreview() {
        let view = app.buttons["View"]
        XCTAssert(view.waitForExistence(timeout: 30))
        if view.value as? String != "Day" {  // the calendar keeps the view last chosen
            view.tap()
            app.buttons["Day"].tap()
        }
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 10))
        beat(1)
        mark("from")
        beat(1)  // the day at 2pm: classes, meals, work; math homework being timed
        // what's being timed, opened from the Now bar: a slice of the day, the time on the now line, what's left under
        // it (its clock ticking keeps the app busy: each step takes a moment of its own, so few beats; 14 Dec, the
        // first all-pages cut ran past 30 seconds). Two timers side by side led 1.0.1's; out, to make room (22 Dec)
        app.staticTexts["now.title"].tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        beat(1)
        app.swipeDown(velocity: .fast)
        // 1.0.7 (22 Dec): the month, each day's dots, slid under the finger to the next one
        view.tap()
        app.buttons["Month"].tap()
        XCTAssert(app.descendants(matching: .any)["day.list"].waitForExistence(timeout: 5))
        beat(0.8)
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.42))
            .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)))
        XCTAssert(app.staticTexts["month.title"].label.hasPrefix("December"), "the month slid on")
        beat(1)
        // To-do: the list, and its first ticked off
        tab("To-do").tap()
        let first = app.descendants(matching: .any).matching(identifier: "todo.row").firstMatch
        if first.waitForExistence(timeout: 2) {
            first.coordinate(withNormalizedOffset: CGVector(dx: 0.06, dy: 0.5)).tap()  // its box
            beat(1.2)
        }
        tab("Meals").tap()
        XCTAssert(app.descendants(matching: .any)["meals.card"].waitForExistence(timeout: 5), "the Meals & sleep tab")
        beat(0.6)
        // the Inbox: what only you can decide
        tab("Inbox").tap()
        beat(1.5)
        mark("to")
        beat(1)
        app.terminate()  // the Home Screen, by which app_preview.py finds the tour in the video
        mark("gone")
        beat(3)
    }
}
