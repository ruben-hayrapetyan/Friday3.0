import XCTest

/// Friday on your iPhone's screens in the simulator, against the screen tests' Friday (tests/phone/demo.py --screen:
/// Alex's Thursday 12 Nov 2026 at 2pm), reached through the stand-in for iCloud and the Mac app's own link. Run by
/// tests/system/test_iphone_app.py, which starts all that, adds work that will be late (so the Inbox asks), and checks
/// afterwards that Friday on the Mac made what the phone changed, once. In order: each builds on the one before.
final class FridayPhoneUITests: XCTestCase {
    let given = ProcessInfo.processInfo.environment
    var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchEnvironment["FRIDAY_STANDIN"] = given["FRIDAY_STANDIN"] ?? "http://127.0.0.1:8790/"
        app.launchEnvironment["FRIDAY_SHIFT_MINUTES"] = given["FRIDAY_SHIFT_MINUTES"] ?? "0"
        app.launch()
    }

    /// The stand-in keeps the phone's commands back from the Mac while held (tests/phone/standin.py), so what the phone
    /// shows before the Mac answers is seen however quick the Mac is.
    func hold(_ on: Bool) {
        let base = URL(string: app.launchEnvironment["FRIDAY_STANDIN"] ?? "")!
        var request = URLRequest(url: base.appendingPathComponent("hold"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "content-type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["on": on])
        let answered = expectation(description: "hold \(on)")
        URLSession.shared.dataTask(with: request) { _, _, _ in answered.fulfill() }.resume()
        wait(for: [answered], timeout: 10)
    }

    /// The screen as it is, for looking at (SHOTS: a folder on this Mac), and in the test's results.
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

    func text(_ words: String) -> XCUIElement { app.staticTexts[words] }

    /// Anything showing these words: a row reads as one ("1:25–4:25pm, CHEM 2090 Lab"), as VoiceOver reads it.
    func containing(_ words: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    /// Scrolls the list until `element` shows, as you'd look for it.
    func scrolled(to element: XCUIElement, tries: Int = 12) -> Bool {
        for _ in 0..<tries where !(element.exists && element.isHittable) {
            app.swipeUp()
        }
        return element.exists && element.isHittable
    }

    func test1_todayShowsWhatYourMacPlans() {
        XCTAssert(text("Thu 12 Nov").waitForExistence(timeout: 60), "today, as the Mac's day")
        XCTAssert(text("Now · 1:25–4:25pm").exists, "now, on a 12-hour clock")
        XCTAssert(app.staticTexts["now.title"].label == "CHEM 2090 Lab", "the lab Alex is in")
        XCTAssert(containing("4:40–5:10pm, Advising appointment").exists, "later today, its time first")
        XCTAssert(!app.buttons["Start the timer"].exists, "an event is no work to time")
        shot("1-today")
    }

    func test2_theWeekShowsSevenDaysFromToday() {
        XCTAssert(app.tabBars.buttons["Week"].waitForExistence(timeout: 60))
        app.tabBars.buttons["Week"].tap()
        XCTAssert(text("Today · Thu 12 Nov").waitForExistence(timeout: 10))
        shot("2-week")
        XCTAssert(scrolled(to: text("Wed 18 Nov")), "the seventh day")
        XCTAssert(!text("Thu 19 Nov").exists, "and no eighth")
        shot("2-week-end")
    }

    func test3_aToDoAddedShowsAtOnceThenAsYourMacMadeIt() {
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 60))
        app.tabBars.buttons["To-do"].tap()
        let add = app.textFields["todo.add"]
        XCTAssert(add.waitForExistence(timeout: 10))
        hold(true)
        addTeardownBlock { self.hold(false) }
        add.tap()
        add.typeText("Buy oat milk ~20m\n")
        XCTAssert(containing("Buy oat milk ~20m").waitForExistence(timeout: 5), "shown at once, as typed")
        XCTAssert(containing("Sending to your Mac").exists, "before the Mac has it")
        shot("3-todo-sending")
        hold(false)
        // the Mac makes it on the link's next round and says so, and its next snapshot shows it as quick add read it
        XCTAssert(containing("Added").waitForExistence(timeout: 90), "the Mac's word for it, with Undo")
        XCTAssert(app.buttons["Undo"].exists)
        let made = app.descendants(matching: .any).matching(NSPredicate(
            format: "label BEGINSWITH %@ AND NOT (label CONTAINS %@)", "Buy oat milk", "~20m")).firstMatch
        XCTAssert(made.waitForExistence(timeout: 30), "made on the Mac")
        XCTAssert(!containing("Sending to your Mac").exists, "once")
        shot("3-todo-made")
    }

    func test4_theInboxAsksAndIsAnsweredAtOnce() {
        let inbox = app.tabBars.buttons["Inbox"]
        XCTAssert(inbox.waitForExistence(timeout: 60))
        inbox.tap()
        XCTAssert(containing("will be late").waitForExistence(timeout: 30), "the late work the test added")
        XCTAssert(containing("Seminar paper").exists)
        shot("4-inbox")
        app.buttons["Leave it late"].firstMatch.tap()
        XCTAssert(text("Nothing waiting.").waitForExistence(timeout: 2), "answered at once")
        XCTAssert(app.descendants(matching: .any)["toast"].waitForExistence(timeout: 90), "the Mac's answer, in its words")
        XCTAssert(containing("Left it late").exists, "said as the Mac says it")
        shot("4-inbox-answered")
    }

    func test5_theTimerStartsFromAToDoAndPausesFromToday() {
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 60))
        app.tabBars.buttons["To-do"].tap()
        let row = containing("MATH 1910 WebWork 9")
        XCTAssert(app.textFields["todo.add"].waitForExistence(timeout: 10))
        XCTAssert(scrolled(to: row), "found further down, as you'd scroll to it")
        row.swipeRight()
        app.buttons["Start"].firstMatch.tap()
        app.tabBars.buttons["Today"].tap()
        XCTAssert(text("Timing").waitForExistence(timeout: 2), "timing at once")
        XCTAssert(app.staticTexts["now.title"].label == "MATH 1910 WebWork 9")
        shot("5-timing")
        // the Mac starts it on its next round; Pause stops it, at once here
        sleep(8)
        app.buttons["Pause the timer"].tap()
        XCTAssert(text("Now · 1:25–4:25pm").waitForExistence(timeout: 2), "paused at once: the lab again")
        shot("5-paused")
    }

    func test6_withNoMacItSaysHowToGetFriday() {
        app.terminate()
        app.launchEnvironment["FRIDAY_STANDIN"] = ""
        app.launch()
        XCTAssert(text("Friday lives on your Mac").waitForExistence(timeout: 10))
        shot("6-no-mac")
    }
}
