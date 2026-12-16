import XCTest

/// The App Store's app preview (12 Dec, App Store Connect: 15 to 30 seconds, only the app itself, and it plays muted
/// in search, so it must make sense without sound): the sample week the app carries, without its banner. Every page,
/// one after another at a pace that keeps moving (14 Dec, the user: "it only shows the first page. make it show all of
/// the pages", "you don't have to wait like 3 seconds between actions"): the day with something being timed, a block
/// dragged to a new time (its time shown as it moves), what's being timed opened, To-do with one ticked off, the
/// month, Meals & sleep, and the Inbox's question (a card's lock left to the screenshots: the tour ran past 30
/// seconds with it). It marks when the app is on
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

    /// A beat for the eye: long enough to see what just changed, never a wait.
    func beat(_ seconds: Double = 0.8) { Thread.sleep(forTimeInterval: seconds) }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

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
        // 1.0.1 (16 Dec): the timer is what's new, so it leads. What's being timed, opened from the Now bar: a slice of
        // the day, the time on the now line, what's left under it (its clock ticking keeps the app busy: each step
        // takes a moment of its own, so few beats; 14 Dec, the first all-pages cut ran past 30 seconds)
        app.staticTexts["now.title"].tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        beat(1.5)
        app.swipeDown(velocity: .fast)
        // something else timed alongside, from its card: two timers, as equals, side by side
        let paper = block("Research paper")
        XCTAssert(paper.waitForExistence(timeout: 5))
        paper.tap()
        let along = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Alongside")).firstMatch
        XCTAssert(along.waitForExistence(timeout: 5))
        along.tap()
        app.swipeDown(velocity: .fast)
        let part = app.buttons.matching(identifier: "now.part").firstMatch
        XCTAssert(part.waitForExistence(timeout: 5), "the Now bar in halves")
        part.tap()
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        beat(1.5)
        app.swipeDown(velocity: .fast)
        // To-do: the list, and its first ticked off
        tab("To-do").tap()
        let first = app.descendants(matching: .any).matching(identifier: "todo.row").firstMatch
        if first.waitForExistence(timeout: 2) {
            first.coordinate(withNormalizedOffset: CGVector(dx: 0.06, dy: 0.5)).tap()  // its box
            beat(0.6)
        }
        // the month, each day's dots
        tab("Calendar").tap()
        view.tap()
        app.buttons["Month"].tap()
        XCTAssert(app.descendants(matching: .any)["day.list"].waitForExistence(timeout: 5))
        beat(0.6)
        // the Inbox: what only you can decide
        tab("Inbox").tap()
        beat(1.2)
        mark("to")
    }
}
