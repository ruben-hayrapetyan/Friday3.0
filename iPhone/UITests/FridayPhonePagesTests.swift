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

    /// How light the screen is at a point of it (0–1 across and down), 0 black to 1 white.
    func light(_ x: CGFloat, _ y: CGFloat) -> CGFloat {
        let image = XCUIScreen.main.screenshot().image.cgImage!
        let one = image.cropping(to: CGRect(x: CGFloat(image.width) * x, y: CGFloat(image.height) * y, width: 1, height: 1))!
        var px = [UInt8](repeating: 0, count: 4)
        CGContext(data: &px, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!.draw(one, in: CGRect(x: 0, y: 0, width: 1, height: 1))
        return (CGFloat(px[0]) + CGFloat(px[1]) + CGFloat(px[2])) / 765
    }

    /// Until `ok`, `seconds` at most.
    func soon(_ seconds: Double = 10, _ ok: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while !ok() { if Date() > end { return false }; usleep(200_000) }
        return true
    }

    /// 29 Dec, the user: "the iphone visual customization should be seperate from the macs". Chosen here it shows here, with
    /// Settings still open; the Python test checks your Mac's look is as it was.
    func test4_aLookChosenHereIsThisIPhonesAlone() {
        open()
        opened("settings", says: "Your Mac has its own")
        let choice = { (name: String) in self.app.webViews.descendants(matching: .any).matching(NSPredicate(format: "label == %@", name)).firstMatch }
        let onScreen = { (e: XCUIElement) in self.app.frame.contains(CGPoint(x: e.frame.midX, y: e.frame.midY)) && e.isHittable }
        for _ in 0..<8 where !onScreen(choice("Dark")) { app.swipeUp() }
        XCTAssertGreaterThan(light(0.015, 0.7), 0.8, "light, as the phone is")
        choice("Dark").tap()
        let dark = soon { light(0.015, 0.7) < 0.25 }
        if !dark { shot("9c-not-dark") }
        XCTAssert(dark, "the page goes dark")
        XCTAssert(soon { light(0.3, 0.1) < 0.25 }, "and the bar over it")
        sleep(3)  // the look has gone round the whole app by now
        XCTAssert(app.navigationBars["Settings"].exists && onScreen(choice("Dark")), "Settings stays where it was")
        shot("9c-dark")
        choice("Match system").tap()
        XCTAssert(soon { light(0.3, 0.1) > 0.8 && light(0.015, 0.7) > 0.8 }, "back to the phone's own, the bar with it")
        choice("Dark").tap()
        XCTAssert(soon { light(0.3, 0.1) < 0.25 }, "and dark again")
        // what else changes this iPhone, each chosen here; no Now bar (the user: "don't add the minimal bar for iphone")
        for name in ["Today + more", "Outline", "With progress"] {
            for _ in 0..<10 where !(choice(name).exists && onScreen(choice(name))) { app.swipeUp(velocity: .slow) }
            choice(name).tap()
            sleep(2)
            XCTAssert(app.navigationBars["Settings"].exists && onScreen(choice(name)), "\(name): Settings stays where it was")
            shot("9c-\(name.lowercased().replacingOccurrences(of: " ", with: "-"))")
        }
        XCTAssertFalse(choice("Minimal").exists, "the Now bar has no choice here")
        back()
        app.buttons["Done"].firstMatch.tap()
        XCTAssert(app.buttons["Show"].waitForExistence(timeout: 10))
        XCTAssert(soon { light(0.5, 0.13) < 0.25 }, "the calendar is dark")
        shot("9d-dark-calendar")
        // the Now bar's far end, past its words and buttons: what's on in it, one thing or two, is the tests' before this
        let bar = CGPoint(x: 372, y: app.tabBars.firstMatch.frame.minY - 32), all = app.frame
        XCTAssert(soon { abs(light(bar.x / all.width, bar.y / all.height) - 0.113) < 0.025 }, "the Now bar, the page's own dark (#1a1d20), not glass (0.19)")
        app.tabBars.buttons["To-do"].tap()
        let progress = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'todo.row' AND value MATCHES %@", ".*( of [0-9]+[hm].*| to do.*)"))
        XCTAssert(progress.firstMatch.waitForExistence(timeout: 10), "how far along each is")
        shot("9e-dark-todo")
        app.tabBars.buttons["Calendar"].tap()
        app.terminate()
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = nil
        app.launch()
        XCTAssert(app.buttons["Show"].waitForExistence(timeout: 60))
        XCTAssert(soon { light(0.5, 0.13) < 0.25 }, "kept, opened again")
    }

    func test3_theSampleWeekHasNone() {
        open(sample: true)
        XCTAssert(app.staticTexts["Calendars"].waitForExistence(timeout: 10))
        XCTAssert(!row("settings").exists, "no Mac, no Settings")
        XCTAssert(!app.staticTexts["show.planned"].exists, "nor a Mac's plan's time")
    }
}
