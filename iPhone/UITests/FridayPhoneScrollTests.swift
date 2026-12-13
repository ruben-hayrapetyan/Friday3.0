import XCTest

/// The calendar's day scrolls, wherever the finger starts, and smoothly (12 Dec, the user: "the scrolling is a little
/// buggy either it doesn't work or its not smooth", "on the main calendar page"): on the sample week the app carries,
/// a swipe started on a block, on empty time and on the hours each moves the day (a block's hold-and-drag kept the
/// touch: a swipe begun on any block didn't scroll). Held still, a block is still picked up (FridayPhoneDidTests).
final class FridayPhoneScrollTests: XCTestCase {
    let app = XCUIApplication()

    override func setUp() {
        continueAfterFailure = true
        app.launchEnvironment["FRIDAY_STANDIN"] = ""
        app.launchEnvironment["FRIDAY_SAMPLE"] = "quiet"
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        sleep(1)
    }

    static let hours = ["5am", "6am", "7am", "8am", "9am", "10am", "11am", "12pm", "1pm", "2pm", "3pm", "4pm", "5pm",
                        "6pm", "7pm", "8pm", "9pm", "10pm", "11pm"]

    /// An hour's label in the middle of the screen, and where it is: the day's scroll, as the finger sees it.
    func visibleHour() -> (String, CGFloat)? {
        for label in Self.hours {
            let hour = app.staticTexts[label]
            if hour.exists && hour.isHittable && (250...750).contains(hour.frame.minY) { return (label, hour.frame.minY) }
        }
        return nil
    }

    /// A swipe up from `start` (a fraction of the screen), as a finger flicks: how far the day moved.
    func flick(from start: CGVector) -> CGFloat {
        guard let (label, before) = visibleHour() else {
            XCTFail("no hour on the screen")
            return 0
        }
        let from = app.coordinate(withNormalizedOffset: start)
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 0, dy: -220)), withVelocity: 1500,
                   thenHoldForDuration: 0)
        sleep(2)  // its deceleration done
        return before - app.staticTexts[label].frame.minY
    }

    func scrolls(from start: CGVector, _ place: String) {
        let moved = flick(from: start)
        print("SCROLL \(place) moved \(Int(moved))")
        XCTAssertGreaterThan(moved, 120, "a swipe started \(place) moves the day")
    }

    func testASwipeStartedOnABlockMovesTheDay() {
        let block = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", Chemistry Lab")).firstMatch
        XCTAssert(block.waitForExistence(timeout: 5))
        let screen = app.windows.firstMatch.frame
        scrolls(from: CGVector(dx: block.frame.midX / screen.width, dy: (block.frame.minY + 60) / screen.height),
                "on a block")
    }

    func testASwipeStartedOnEmptyTimeMovesTheDay() { scrolls(from: CGVector(dx: 0.8, dy: 0.66), "on empty time") }

    func testASwipeStartedOnTheHoursMovesTheDay() { scrolls(from: CGVector(dx: 0.06, dy: 0.6), "on the hours") }
}
