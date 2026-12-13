import XCTest

/// Friday on your iPhone through your real iCloud (step 3), in the simulator signed into your Apple ID: the Mac's side
/// is the Mac app's own link (Mac/tools/PhoneLinkRound as PhoneLink.app, Friday Test's identity) against the screen
/// tests' demo Friday, in a zone of the test's own in CloudKit's Development environment (FRIDAY_ZONE), deleted after.
/// Run by tests/system/test_iphone_icloud.py.
final class FridayPhoneICloudTests: XCTestCase {
    let given = ProcessInfo.processInfo.environment
    var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchEnvironment["FRIDAY_ZONE"] = given["FRIDAY_ZONE"] ?? "FridayLink"
        app.launchEnvironment["FRIDAY_SHIFT_MINUTES"] = given["FRIDAY_SHIFT_MINUTES"] ?? "0"
        app.launchEnvironment["FRIDAY_POLL_SECONDS"] = "3"
        app.launch()
    }

    func shot(_ name: String) {
        let screenshot = XCUIScreen.main.screenshot()
        if let folder = given["SHOTS"] {
            try? screenshot.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent("\(name).png"))
        }
    }

    func containing(_ words: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    func test1_theMacsDayArrivesThroughYourICloud() {
        XCTAssert(!app.staticTexts["icloud.unavailable"].waitForExistence(timeout: 5), "signed into iCloud")
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 180), "the Mac's snapshot, through iCloud")
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Thursday, Nov 12")
        XCTAssert(containing("CHEM 2090 Lab").exists, "Alex's lab, as the Mac planned it")
        shot("icloud-1-calendar")
    }

    func test2_aToDoAddedHereIsMadeOnTheMacThroughYourICloud() {
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 180))
        app.tabBars.buttons["To-do"].tap()
        XCTAssert(app.buttons["Add a to-do"].waitForExistence(timeout: 30))
        app.buttons["Add a to-do"].tap()
        let field = app.textFields["todo.add"]
        XCTAssert(field.waitForExistence(timeout: 5))
        field.typeText("Pick up the dry cleaning ~15m")
        app.buttons["Add"].tap()
        XCTAssert(containing("Pick up the dry cleaning ~15m").waitForExistence(timeout: 5), "shown at once")
        XCTAssert(containing("Added").waitForExistence(timeout: 180), "the Mac's answer, back through iCloud")
        let made = app.descendants(matching: .any).matching(NSPredicate(
            format: "label BEGINSWITH %@ AND NOT (label CONTAINS %@)", "Pick up the dry cleaning", "~15m")).firstMatch
        XCTAssert(made.waitForExistence(timeout: 180), "and the Mac's next snapshot shows it")
        shot("icloud-2-todo")
    }
}
