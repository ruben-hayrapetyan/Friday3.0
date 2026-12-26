import XCTest

/// Projects & exams, Rules, Insights and Settings behind the eye (26 Dec, the user: "Behind the eye, top left. don't show
/// this without a mac"): the Mac's own pages in the app, against the screen tests' Friday through the stand-in for iCloud
/// and the Mac app's link. Run by tests/system/test_iphone_app.py, which checks afterwards that Friday on the Mac has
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

    func test1_eachPageIsBehindTheEyeAsOnYourMac() {
        open()
        XCTAssert(app.staticTexts["show.planned"].label.hasPrefix("As your Mac planned it at"), "when it's from, always here")
        shot("9-eye")
        opened("projects", says: "PHYS 1112 Prelim 2")
        shot("9-projects")
        back()
        opened("rules", says: "Rules and notes")
        shot("9-rules")
        back()
        opened("insights", says: "Trends")
        shot("9-insights")
        back()
        opened("settings", says: "Appearance")
        XCTAssert(!saying("Integrations").firstMatch.exists || saying("in Friday on your Mac").exists, "what connects your Mac is there")
        shot("9-settings")
    }

    func test2_aRuleAddedHereIsYourMacs() {
        open()
        opened("rules", says: "Rules and notes")
        let box = app.webViews.textFields.firstMatch
        XCTAssert(box.waitForExistence(timeout: 10), "the box a rule is typed in")
        box.tap()
        box.typeText("no work after 8pm on Sundays")
        XCTAssert(saying("Friday read this as").waitForExistence(timeout: 60), "your Mac read it")
        shot("9b-rule-read")
        app.webViews.buttons["Add rule"].tap()
        let empty = expectation(for: NSPredicate(format: "NOT (value CONTAINS 'work after')"), evaluatedWith: box)
        wait(for: [empty], timeout: 60)  // added: the box is for the next one
        XCTAssert(saying("No work after 8pm on Sun").waitForExistence(timeout: 60), "among your rules")
        shot("9b-rule-added")
        // one you have already: said as it's read, and again if you press Add all the same
        box.tap()
        box.typeText("no work after 8pm on Sundays")
        XCTAssert(saying("You have this one already").waitForExistence(timeout: 60), "your Mac read it")
        app.webViews.buttons["Add rule"].tap()
        XCTAssert(saying("Friday already has this rule").waitForExistence(timeout: 60), "your Mac's answer")
        shot("9b-rule-had")
    }

    func test3_theSampleWeekHasNone() {
        open(sample: true)
        XCTAssert(app.staticTexts["Calendars"].waitForExistence(timeout: 10))
        XCTAssert(!row("projects").exists && !app.staticTexts["Elsewhere in Friday"].exists, "no Mac, no pages")
        XCTAssert(!app.staticTexts["show.planned"].exists, "nor a Mac's plan's time")
    }
}
