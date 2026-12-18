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
        // all 24 hours, the room these were written with (17 Dec: the Mac's Waking hours, the phone's default since,
        // end the sample's day at midnight, too near 2pm for a flick's 120 points)
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = #"{"theme": "Light", "accent_hue": 255, "blocks": "Soft", "head_font": "Serif", "head_weight": "Bold", "hours": "All day", "deadlines": "Chips", "todo_rows": "Compact"}"#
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

    // 13 Dec, the user: "the app just sometimes switches the day that i'm looking at"

    func dayShown() -> String { app.staticTexts["calendar.day"].label }

    /// A drag from `start` by (dx, dy) points, as a finger moves: held still first for `hold` seconds.
    func drag(from start: CGVector, dx: CGFloat, dy: CGFloat, hold: TimeInterval = 0.05, velocity: CGFloat = 600) {
        let from = app.coordinate(withNormalizedOffset: start)
        from.press(forDuration: hold, thenDragTo: from.withOffset(CGVector(dx: dx, dy: dy)),
                   withVelocity: XCUIGestureVelocity(velocity),
                   thenHoldForDuration: 0.1)
        sleep(2)
    }

    func blockStart(_ title: String) -> CGVector {
        let block = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", \(title)")).firstMatch
        XCTAssert(block.waitForExistence(timeout: 5))
        let screen = app.windows.firstMatch.frame
        return CGVector(dx: block.frame.midX / screen.width, dy: (block.frame.minY + 12) / screen.height)
    }

    func testABlockMovedWithAFingerDriftingSidewaysStaysOnItsDay() {
        let before = dayShown()
        drag(from: blockStart("Gym"), dx: 70, dy: 20, hold: 0.8)  // held, moved a little down, the finger drifting
        print("DAY after a drifting block drag: \(dayShown())")
        XCTAssertEqual(dayShown(), before, "moving a block never changes the day")
    }

    func testABlockMovedWithAFingerDriftingLeftStaysOnItsDay() {
        // 17 Dec, the gate: drifting right turned the day back once the phone could go back; the other way, on
        let before = dayShown()
        drag(from: blockStart("Gym"), dx: -70, dy: 20, hold: 0.8)
        XCTAssertEqual(dayShown(), before, "moving a block never changes the day")
    }

    func testADiagonalScrollStaysOnItsDay() {
        let before = dayShown()
        drag(from: CGVector(dx: 0.3, dy: 0.7), dx: 80, dy: -60, velocity: 1500)  // a quick flick, more across than up
        print("DAY after a diagonal flick: \(dayShown())")
        XCTAssertEqual(dayShown(), before, "a scroll isn't a swipe to the next day")
    }

    func testAClearSwipeAcrossStillGoesToTheNextDay() {
        let before = dayShown()
        drag(from: CGVector(dx: 0.85, dy: 0.6), dx: -260, dy: 8, velocity: 1500)
        print("DAY after a swipe across: \(dayShown())")
        XCTAssertNotEqual(dayShown(), before, "a swipe across is the next day")
    }

    func testAShortSidewaysNudgeStaysOnItsDay() {
        // a thumb's nudge while reading the day: not a swipe to another day
        let before = dayShown()
        drag(from: CGVector(dx: 0.6, dy: 0.62), dx: 42, dy: 14, velocity: 300)
        print("DAY after a sideways nudge: \(dayShown())")
        XCTAssertEqual(dayShown(), before, "a nudge isn't a swipe")
    }

    func testDraggingABlocksEdgeWithAFingerDriftingSidewaysStaysOnItsDay() {
        let before = dayShown()
        let start = blockStart("Gym")
        app.coordinate(withNormalizedOffset: start).press(forDuration: 0.8)  // held and let go: its edges to drag
        let top = app.descendants(matching: .any)["handle.top"]
        XCTAssert(top.waitForExistence(timeout: 5))
        let from = top.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: 55, dy: 25)), withVelocity: 300,
                   thenHoldForDuration: 0.1)
        sleep(2)
        print("DAY after a drifting edge drag: \(dayShown())")
        XCTAssertEqual(dayShown(), before, "lengthening a block never changes the day")
    }

    func testDraggingABlocksEdgeWithAFingerDriftingLeftStaysOnItsDay() {
        // 17 Dec: either way the finger drifts, as a moved block's
        let before = dayShown()
        let start = blockStart("Gym")
        app.coordinate(withNormalizedOffset: start).press(forDuration: 0.8)
        let bottom = app.descendants(matching: .any)["handle.bottom"]
        XCTAssert(bottom.waitForExistence(timeout: 5))
        let from = bottom.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: -55, dy: 25)), withVelocity: 300,
                   thenHoldForDuration: 0.1)
        sleep(2)
        XCTAssertEqual(dayShown(), before, "lengthening a block never changes the day")
    }
}
