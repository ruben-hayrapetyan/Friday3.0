import XCTest

/// Settings behind the eye (26 Dec, the user: "Behind the eye, top left. don't show this without a mac"): the Mac's own
/// page in the app, against the screen tests' Friday through the stand-in for iCloud and the Mac app's link. Run by tests/system/test_iphone_app.py, which checks afterwards that Friday on the Mac has
/// what was changed here.
final class FridayPhonePagesTests: XCTestCase {
    let given = ProcessInfo.processInfo.environment
    var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
    }

    func open(sample: Bool = false) {
        if sample {
            app.launchEnvironment["FRIDAY_STANDIN"] = ""
            app.launchEnvironment["FRIDAY_SAMPLE"] = "1"
        } else {
            app.launchEnvironment["FRIDAY_STANDIN"] = given["FRIDAY_STANDIN"] ?? "http://127.0.0.1:8790/"
            app.launchEnvironment["FRIDAY_SHIFT_MINUTES"] = given["FRIDAY_SHIFT_MINUTES"] ?? "0"
        }
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"
        if sample { app.launch() } else { app.launchHeard() }
        XCTAssert(app.buttons["Show"].waitForExistence(timeout: 60))
        app.buttons["Show"].tap()
        XCTAssert(app.switches.firstMatch.waitForExistence(timeout: 10), "the eye open")
    }

    func shot(_ name: String) {
        let screenshot = XCUIScreen.main.screenshot()
        let attachment = XCTAttachment(screenshot: screenshot)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        if let folder = given["SHOTS"] {
            try? screenshot.pngRepresentation.write(to: URL(fileURLWithPath: folder).appendingPathComponent("\(name).png"))
        }
    }

    func row(_ page: String) -> XCUIElement { app.descendants(matching: .any)["eye.\(page)"].firstMatch }

    func saying(_ words: String) -> XCUIElement {
        app.webViews.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    /// A page opened from the eye, once it says `words`.
    func opened(_ page: String, says words: String) {
        XCTAssert(row(page).waitForExistence(timeout: 10), "\(page) behind the eye")
        for _ in 0..<4 where !row(page).isHittable { app.swipeUp() }
        row(page).tap()
        XCTAssert(saying(words).waitForExistence(timeout: 60), "\(page) says \(words)")
    }

    func back() {
        app.navigationBars.buttons.firstMatch.tap()
        XCTAssert(app.switches.firstMatch.waitForExistence(timeout: 10), "back at the eye")
    }

    func test1_settingsIsBehindTheEyeAsOnYourMac() {
        open()
        XCTAssert(app.staticTexts["show.planned"].label.hasPrefix("As your Mac planned it at"), "when it's from, always here")
        XCTAssert(row("settings").waitForExistence(timeout: 10), "Settings behind the eye")
        // 28 Dec, the user: "why are projects rles and insights even on phone ot begin with?"
        for page in ["projects", "rules", "insights"] { XCTAssert(!row(page).exists, "\(page) is on the Mac") }
        shot("9-eye")
        opened("settings", says: "Appearance")
        XCTAssert(!saying("Integrations").firstMatch.exists || saying("in Friday on your Mac").exists, "what connects your Mac is there")
        shot("9-settings")
        back()
    }

    func test2_aSettingChangedHereIsYourMacs() {
        open()
        opened("settings", says: "Appearance")
        // by its name: one that stays pressed isn't a button to iOS
        let clock = app.webViews.descendants(matching: .any).matching(NSPredicate(format: "label == %@", "24-hour")).firstMatch
        XCTAssert(clock.waitForExistence(timeout: 60), "the clock's choices")
        for _ in 0..<8 where !(app.frame.contains(CGPoint(x: clock.frame.midX, y: clock.frame.midY)) && clock.isHittable) { app.swipeUp() }
        clock.tap()
        XCTAssert(saying("Clock saved").waitForExistence(timeout: 60), "your Mac's answer")
        shot("9b-clock")
    }

    func test3_theSampleWeekHasNone() {
        open(sample: true)
        XCTAssert(app.staticTexts["Calendars"].waitForExistence(timeout: 10))
        XCTAssert(!row("settings").exists, "no Mac, no Settings")
        XCTAssert(!app.staticTexts["show.planned"].exists, "nor a Mac's plan's time")
    }
}
