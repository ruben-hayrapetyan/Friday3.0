import XCTest

/// The screens as you use them, on the sample week the app carries (13 Dec, the review before the App Store build:
/// "make sure that the app is very well done before releasing"): each a slip the review found, that a hand would.
final class FridayPhoneScreenTests: XCTestCase {
    let app = XCUIApplication()

    override func setUp() {
        continueAfterFailure = false
        app.launchEnvironment["FRIDAY_STANDIN"] = ""  // no Mac: the sample
        app.launchEnvironment["FRIDAY_SAMPLE"] = "quiet"
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        sleep(1)
    }

    func shot(_ name: String) {
        guard let folder = ProcessInfo.processInfo.environment["SHOTS"] else { return }
        try? XCUIScreen.main.screenshot().pngRepresentation
            .write(to: URL(fileURLWithPath: folder).appendingPathComponent("screen-\(name).png"))
    }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

    func row(_ words: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'todo.row' AND label CONTAINS %@",
                                                             words)).firstMatch
    }

    /// A to-do's row as VoiceOver reads it: its title, and "Done" when it is.
    func row(_ title: String, done: Bool) -> XCUIElement {
        let format = done ? "identifier == 'todo.row' AND label == %@ AND value == 'Done'"
                          : "identifier == 'todo.row' AND label == %@ AND value != 'Done'"
        return app.descendants(matching: .any).matching(NSPredicate(format: format, title)).firstMatch
    }

    func testEveryPagesTitleSharesTheButtonsRowAndStaysLargeAsYouScroll() {
        // 30 Dec, the user: "why do todo and inbox get a large/left centered title but meals & sleep only gets a tiny
        // title"; of three ways drawn, "lets do besides the buttons" (UI/iphone-titles)
        var first: CGRect?
        for page in ["To-do", "Meals & sleep", "Inbox"] {
            app.tabBars.buttons[page].tap()
            let title = app.navigationBars[page].staticTexts[page]
            XCTAssert(title.waitForExistence(timeout: 5), "\(page) says its name")
            sleep(1)
            let top = title.frame
            shot("title-\(page)")
            let pixels = Pixels()
            /// How far the title's row is from the desk beside the list, in the page's left margin.
            func band(_ p: Pixels) -> Double {
                abs(Pixels.luminance(p.at(4, top.midY)) - Pixels.luminance(p.at(4, app.frame.midY)))
            }
            XCTAssertLessThan(band(pixels), 0.01, "\(page): its title is on the page, not a band, with nothing under it")
            XCTAssertLessThan(top.minX, 32, "\(page): its title is at the left")
            XCTAssertGreaterThan(top.height, 32, "\(page): its title is large")
            if let first {
                XCTAssertEqual(top.minX, first.minX, accuracy: 1, "\(page): its title starts where To-do's does")
                XCTAssertEqual(top.midY, first.midY, accuracy: 1, "\(page): its title is as high as To-do's")
                XCTAssertEqual(top.height, first.height, accuracy: 1, "\(page): its title is as large as To-do's")
            }
            first = first ?? top
            if page == "To-do" {
                let (view, add) = (app.navigationBars[page].buttons["View"], app.navigationBars[page].buttons["Add a to-do"])
                for button in [view, add] {
                    XCTAssertEqual(button.frame.midY, top.midY, accuracy: 6, "\(button.label) is in the title's row")
                    XCTAssertGreaterThan(button.frame.minX, app.frame.midX, "\(button.label) is at the right")
                }
                XCTAssertLessThan(view.frame.maxX, add.frame.minX + 1, "+ keeps the corner")
                XCTAssert(app.searchFields.firstMatch.isHittable, "the search is under it")
            }
            app.swipeUp()
            app.swipeUp()
            sleep(1)
            shot("title-\(page)-down")
            if page == "To-do" {  // 11 Dec: rows showed through what's over them
                XCTAssertGreaterThan(band(Pixels()), 0.02, "a solid edge over the rows that scrolled under it")
            }
            XCTAssert(title.exists && title.isHittable, "\(page): its title is there further down")
            XCTAssertEqual(title.frame.minX, top.minX, accuracy: 1, "\(page): its title stays at the left")
            XCTAssertEqual(title.frame.midY, top.midY, accuracy: 1, "\(page): its title stays where it was")
            XCTAssertEqual(title.frame.height, top.height, accuracy: 1, "\(page): its title stays large")
        }
        app.tabBars.buttons["Calendar"].tap()  // the month keeps the middle, beside Friday's ring
        let day = app.staticTexts["calendar.day"]
        XCTAssert(day.waitForExistence(timeout: 5))
        shot("title-Calendar")
    }

    func testAPagesTitleLeavesTheButtonsTheirRoomAtTheLargestTextSizeAndComesBackAfterASearch() {
        // 30 Dec: placed in the row by Friday, so nothing makes room for it but itself
        app.terminate()
        app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        for page in ["To-do", "Meals & sleep", "Inbox"] {
            app.tabBars.buttons[page].tap()
            let title = app.navigationBars[page].staticTexts[page]
            XCTAssert(title.waitForExistence(timeout: 5))
            sleep(1)
            shot("title-large-\(page)")
            XCTAssertGreaterThanOrEqual(title.frame.minX, 0, "\(page): whole at the left")
            XCTAssertLessThan(title.frame.maxX, app.frame.maxX - 8, "\(page): whole at the right")
            for button in app.navigationBars[page].buttons.allElementsBoundByIndex {
                XCTAssertFalse(button.frame.intersects(title.frame), "\(page): \(button.label) is clear of the title")
            }
        }
        app.tabBars.buttons["To-do"].tap()
        let title = app.navigationBars["To-do"].staticTexts["To-do"]
        let before = title.frame
        app.searchFields.firstMatch.tap()
        app.searchFields.firstMatch.typeText("Essay")
        sleep(1)
        shot("title-search")
        XCTAssert(row("Essay draft").exists, "found")
        app.buttons.matching(NSPredicate(format: "label IN {'Cancel', 'Close', 'close'}")).firstMatch.tap()
        XCTAssert(title.waitForExistence(timeout: 5), "the title is back after a search")
        sleep(1)
        XCTAssertEqual(title.frame, before, "where it was")
    }

    func testReturnAddsTheToDo() {
        // the field grows a line as you type: Return put in a new line, and the to-do wasn't added
        app.tabBars.buttons["To-do"].tap()
        app.buttons["Add a to-do"].tap()
        let field = app.textFields["todo.add"]
        XCTAssert(field.waitForExistence(timeout: 5))
        field.typeText("Call the dentist\n")  // at once, as fast typing is: the last letters can come with Return (30 Dec)
        XCTAssert(row("Call the dentist").waitForExistence(timeout: 5), "added with Return: \(field.exists ? "\(field.value ?? "")" : "")")
        XCTAssertFalse(field.exists, "the sheet closed")
    }

    func testWhatCameOfAChangeShowsOverTheCardItWasMadeIn() {
        // said under the card, it was never seen
        let gym = block("Gym")
        XCTAssert(gym.waitForExistence(timeout: 5))
        gym.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.3)).tap()
        let lock = app.buttons["Lock here"]
        XCTAssert(lock.waitForExistence(timeout: 5))
        shot("card")  // its big buttons, in light or dark as the simulator is
        lock.tap()
        XCTAssert(app.buttons["Unlock"].waitForExistence(timeout: 5), "the card still open")
        let toasts = app.descendants(matching: .any).matching(identifier: "toast")
        XCTAssert(toasts.firstMatch.waitForExistence(timeout: 5))
        XCTAssert(toasts.allElementsBoundByIndex.contains { $0.isHittable }, "said where it can be read")
    }

    func testShowDoneListsWhatsDoneAndItsTapReopensIt() {
        // under Show done, a done to-do's box marked it done again
        app.tabBars.buttons["To-do"].tap()
        app.buttons["View"].tap()
        XCTAssert(app.buttons["Show done"].waitForExistence(timeout: 5))
        app.buttons["Show done"].tap()
        let search = app.searchFields.firstMatch
        XCTAssert(search.waitForExistence(timeout: 5))
        search.tap()
        search.typeText("Essay draft")
        let essay = row("Essay draft", done: false)
        XCTAssert(essay.waitForExistence(timeout: 5))
        essay.swipeLeft()
        app.buttons["Done"].firstMatch.tap()
        XCTAssert(essay.waitForNonExistence(timeout: 5), "done: off the open ones")
        let done = row("Essay draft", done: true)
        XCTAssert(done.waitForExistence(timeout: 5), "listed as done, its box to reopen it")
        done.swipeLeft()
        XCTAssert(app.buttons["Reopen"].waitForExistence(timeout: 3), "Reopen, not Done")
        app.buttons["Reopen"].tap()
        XCTAssert(row("Essay draft", done: false).waitForExistence(timeout: 5), "open again")
    }

    static let hours = ["5am", "6am", "7am", "8am", "9am", "10am", "11am", "12pm", "1pm", "2pm", "3pm", "4pm", "5pm",
                        "6pm", "7pm", "8pm", "9pm", "10pm", "11pm"]

    func topHour() -> String? {
        Self.hours.first { app.staticTexts[$0].exists && app.staticTexts[$0].isHittable
            && app.staticTexts[$0].frame.minY > 200 }
    }

    func testTheDayStaysWhereYouScrolledItAfterAnotherTab() {
        // back from To-do, the day jumped to now
        app.swipeUp(velocity: .slow)
        sleep(2)
        let before = topHour()
        XCTAssertNotNil(before)
        app.tabBars.buttons["To-do"].tap()
        sleep(1)
        app.tabBars.buttons["Calendar"].tap()
        sleep(1)
        XCTAssertEqual(topHour(), before, "where it was left")
    }

    func testOneTimerFillsTheSheetWithItsSliceOfTheDay() {
        // 16 Dec, the user's choices (UI/iphone-timer-redesign): "i like the new page and that its more full", the time
        // "with 32 points": the sample times Math homework 9 since 1:30pm, 54m of its 1h 30m done at 2:09pm
        app.staticTexts["now.title"].tap()
        let title = app.staticTexts["now.sheet.title"]
        XCTAssert(title.waitForExistence(timeout: 5))
        XCTAssertEqual(title.label, "Math homework 9")
        XCTAssert(app.descendants(matching: .any)["now.slice"].exists, "the slice of the day")
        // the time timed stands above the now line, large; what's left hangs under it
        let time = app.staticTexts.matching(NSPredicate(format: "label MATCHES %@", "^[0-9]{1,2}:[0-9]{2}(:[0-9]{2})?$")).firstMatch
        let left = app.staticTexts.matching(NSPredicate(format: "label MATCHES %@", "^([0-9]+h ?)?([0-9]+m)?$")).firstMatch
        XCTAssert(time.exists && left.exists, "the time and what's left")
        XCTAssert(time.frame.height >= 34, "32 points, to read at a glance: \(time.frame)")
        XCTAssert(time.frame.maxY < left.frame.minY, "the time over what's left: \(time.frame) \(left.frame)")
        XCTAssert(app.staticTexts["now.totals"].label.hasSuffix("left"), "how much is done, and left: \(app.staticTexts["now.totals"].label)")
        XCTAssert(app.descendants(matching: .any)["now.then"].exists, "what's next")
        // wide Pause and Done at the thumb, alike, side by side; the fixes under them
        let pause = app.buttons["now.sheet.pause"], done = app.buttons["now.sheet.done"]  // the Now bar's are under it
        shot("12-one-timer")
        let up = NSPredicate { _, _ in pause.isHittable && done.isHittable }  // once the sheet has risen
        wait(for: [XCTNSPredicateExpectation(predicate: up, object: nil)], timeout: 5)
        XCTAssert(abs(pause.frame.width - done.frame.width) < 1 && abs(pause.frame.midY - done.frame.midY) < 1
                  && pause.frame.width > app.frame.width * 0.35, "wide, alike: \(pause.frame) \(done.frame)")
        app.buttons["Wrong start time?"].tap()
        XCTAssert(app.staticTexts["fix.title"].waitForExistence(timeout: 5) && app.staticTexts["fix.title"].label == "When did you start?")
        app.buttons["Cancel"].tap()
        XCTAssert(app.buttons["Forgot to stop?"].waitForExistence(timeout: 5))
        app.buttons["Forgot to stop?"].tap()
        XCTAssert(app.buttons["Stop then"].waitForExistence(timeout: 5) && app.buttons["Done then"].exists, "stopped or done, then")
        // a time later than now (11pm, at 2pm) hasn't come yet: said, and not to be saved
        app.pickerWheels.element(boundBy: 0).adjust(toPickerWheelValue: "11")
        XCTAssert(app.staticTexts["fix.note"].waitForExistence(timeout: 3))
        let note = app.staticTexts["fix.note"].label  // 2pm as the day began here, and the minutes since
        XCTAssertNotNil(note.range(of: "^It's only 2(:[0-9]{2})?pm\\. Pick a time before that\\.$", options: .regularExpression), note)
        XCTAssertFalse(app.buttons["Stop then"].isEnabled || app.buttons["Done then"].isEnabled, "not after now")
        app.buttons["Cancel"].tap()
        XCTAssert(title.waitForExistence(timeout: 5), "the sheet stays")
    }

    /// The screen's pixels as drawn, read at points: red, green and blue, 0 to 1.
    struct Pixels {
        typealias RGB = (r: Double, g: Double, b: Double)
        let data: [UInt8], width: Int, height: Int, scale: CGFloat

        init() {
            let image = XCUIScreen.main.screenshot().image
            let cg = image.cgImage!
            (width, height, scale) = (cg.width, cg.height, image.scale)
            var bytes = [UInt8](repeating: 0, count: width * height * 4)
            let context = CGContext(data: &bytes, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                                    space: CGColorSpaceCreateDeviceRGB(),
                                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
            context.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))
            data = bytes
        }

        func at(_ x: CGFloat, _ y: CGFloat) -> (r: Double, g: Double, b: Double) {
            let i = (Int(y * scale) * width + Int(x * scale)) * 4
            return (Double(data[i]) / 255, Double(data[i + 1]) / 255, Double(data[i + 2]) / 255)
        }

        static func luminance(_ c: (r: Double, g: Double, b: Double)) -> Double { 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b }

        /// The ink drawn in `frame`: the average of its pixels that stand out from its corner (a glyph on its ground).
        func ink(in frame: CGRect) -> (r: Double, g: Double, b: Double) {
            let ground = at(frame.minX + 1, frame.minY + 1)
            var sum = (r: 0.0, g: 0.0, b: 0.0), n = 0.0
            for y in stride(from: frame.minY, to: frame.maxY, by: 1) {
                for x in stride(from: frame.minX, to: frame.maxX, by: 1) {
                    let c = at(x, y)
                    if abs(c.r - ground.r) + abs(c.g - ground.g) + abs(c.b - ground.b) > 0.4 {
                        sum = (sum.r + c.r, sum.g + c.g, sum.b + c.b)
                        n += 1
                    }
                }
            }
            return n > 0 ? (sum.r / n, sum.g / n, sum.b / n) : ground
        }
    }

    func testThePhoneWearsTheMacsLook() {
        // 17 Dec, the user: "does the app copy over display settings from the real friday or not. if not it should": the
        // Mac's look in dark, a red-brown ink (hue 30) and solid blocks, on the sample
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = #"{"theme": "Dark", "accent_hue": 30, "blocks": "Solid", "head_font": "Serif", "head_weight": "Bold", "hours": "Waking", "deadlines": "Chips", "todo_rows": "Compact"}"#
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        let paper = block("Research paper")
        XCTAssert(paper.waitForExistence(timeout: 10))
        sleep(1)
        shot("look-dark-solid")
        let screen = Pixels()
        let desk = screen.at(6, app.staticTexts["calendar.day"].frame.midY)
        XCTAssert(Pixels.luminance(desk) < 0.1, "dark (the night desk, #0f1113): \(desk)")
        let fill = screen.at(paper.frame.maxX - 40, paper.frame.maxY - 5)  // its fill, past its words and ring
        XCTAssert(Pixels.luminance(fill) > 0.15, "solid: filled with its paint, \(fill)")
        let ink = screen.ink(in: app.buttons["Show"].frame)
        XCTAssert(ink.r > ink.b + 0.1, "the Mac's red-brown ink, not Friday's navy: \(ink)")
    }

    /// The sample, opened again in a look: `more`, its glow and panels.
    private func wearing(_ theme: String, _ more: String) {
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = """
        {"theme": "\(theme)", "accent_hue": 255, "blocks": "Soft", "head_font": "Serif", "head_weight": "Bold", "hours": "Waking", \
        "deadlines": "Chips", "todo_rows": "Compact"\(more)}
        """
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        XCTAssert(app.staticTexts["now.title"].waitForExistence(timeout: 10))
        sleep(1)
    }

    private struct Around { var today, beside, under, line, ring, bar: Pixels.RGB }
    /// Just outside today's circle, 9 points off its side and its foot, just under the red line, just outside the timer's ring, and the Now bar's own paint.
    private func around() -> Around {
        let screen = Pixels()
        let today = app.buttons["Thursday, Nov 12, today"].firstMatch.frame, line = app.otherElements["now.line"].firstMatch.frame
        let ring = app.descendants(matching: .any)["now.ring"].firstMatch.frame, title = app.staticTexts["now.title"].frame
        return Around(today: screen.at(today.midX + 20, today.maxY - 17), beside: screen.at(today.midX + 26, today.maxY - 17),
                      under: screen.at(today.midX, today.maxY + 9), line: screen.at(line.maxX - 6, line.midY + 4),
                      ring: screen.at(ring.maxX + 3, ring.midY), bar: screen.at(title.maxX + 24, title.maxY))
    }

    private func same(_ a: Pixels.RGB, _ hex: Int, within: Double = 0.035) -> Bool {
        abs(a.r - Double((hex >> 16) & 0xff) / 255) < within && abs(a.g - Double((hex >> 8) & 0xff) / 255) < within
            && abs(a.b - Double(hex & 0xff) / 255) < within
    }

    func testGlowLightsTodayThenTheLineAndTheRingInTheDarkOnly() {
        // 29 Dec, the user, of UI/iphone-own-look: "don't add the minimal bar for iphone. other then that its all good"
        wearing("Dark", "")
        let off = around()
        wearing("Dark", #", "glow": "Today", "panels": "Flat""#)
        let today = around()
        shot("glow-today")
        XCTAssertGreaterThan(today.today.r, off.today.r + 0.12, "a light round today: \(today.today), \(off.today)")
        XCTAssertGreaterThan(today.beside.r, off.beside.r + 0.015, "it fades out: \(today.beside), \(off.beside)")
        XCTAssertEqual(today.under.r, today.beside.r, accuracy: 0.012, "all the way round: cut straight off under it by the weeks' own edge (29 Dec)")
        XCTAssertEqual(today.line.r, off.line.r, accuracy: 0.03, "the red line as it was")
        XCTAssert(same(today.bar, 0x2c3134), "one plain gray: \(today.bar)")
        wearing("Dark", #", "glow": "More", "panels": "Outline""#)
        let more = around()
        shot("glow-more")
        XCTAssertGreaterThan(more.today.r, off.today.r + 0.12, "today still: \(more.today)")
        XCTAssertGreaterThan(more.line.r, off.line.r + 0.08, "and the red line: \(more.line), \(off.line)")
        XCTAssertGreaterThan(more.ring.b, 0.125 + 0.08, "and the timer's ring, on the dark bar: \(more.ring)")
        XCTAssert(same(more.bar, 0x1a1d20), "the page's own dark: \(more.bar)")
        wearing("Light", #", "glow": "More", "panels": "Flat""#)
        let light = around()
        shot("glow-light")
        XCTAssertEqual(light.today.r, light.today.b, accuracy: 0.05, "none on the light page: \(light.today)")
        XCTAssert(same(light.bar, 0xe0e3de), "its own plain gray: \(light.bar)")
    }

    func testTheCardsThatSlideUpWearTheFloatingPanels() {
        for (panels, hex) in [("Glass", 0x0f1113), ("Flat", 0x2c3134), ("Outline", 0x1a1d20)] {
            wearing("Dark", #", "panels": "\#(panels)""#)
            app.staticTexts["now.title"].tap()
            let state = app.staticTexts["now.sheet.state"]
            XCTAssert(state.waitForExistence(timeout: 5), panels)
            sleep(1)
            shot("card-now-\(panels.lowercased())")
            let screen = Pixels()
            let card = screen.at(state.frame.maxX + 120, state.frame.maxY + 8)
            XCTAssert(same(card, hex), "\(panels): the card, \(card)")
            // the thin line: across the card's left side, something lighter than the card
            let edge = stride(from: CGFloat(0), to: 16, by: 0.34).map { Pixels.luminance(screen.at($0, state.frame.maxY + 60)) }.max()!
            let line = edge - Pixels.luminance(card)
            XCTAssertEqual(line > 0.12, panels == "Outline", "\(panels): a line round it only when outlined (\(line))")
            app.swipeDown(velocity: .fast)
            let gym = block("Gym")
            XCTAssert(gym.waitForExistence(timeout: 10))
            gym.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.3)).tap()
            XCTAssert(app.staticTexts["detail.title"].waitForExistence(timeout: 5))
            sleep(1)
            shot("card-block-\(panels.lowercased())")
        }
        // and lists in one: a new event
        app.terminate()
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        app.buttons["Show"].tap()
        XCTAssert(app.staticTexts["Calendars"].waitForExistence(timeout: 5))
        sleep(1)
        shot("card-show-outline")
    }

    func testHeadingsWearTheMacsFace() {
        // 17 Dec: the Mac's Heading face and weight; the day's heading, as wide as its face makes it
        let day = app.staticTexts["calendar.day"]
        let serif = day.frame.width
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = #"{"theme": "Light", "accent_hue": 255, "blocks": "Soft", "head_font": "Archivo", "head_weight": "Black", "hours": "Waking", "deadlines": "Chips", "todo_rows": "Compact"}"#
        app.launch()
        XCTAssert(day.waitForExistence(timeout: 30))
        sleep(1)
        shot("look-archivo")
        XCTAssertEqual(day.label, "Thursday, Nov 12")
        XCTAssert(abs(day.frame.width - serif) > 4, "Archivo Black, not the serif: \(day.frame.width) against \(serif)")
    }

    func testTheMonthStartsOnTheMacsFirstWeekday() {
        // 17 Dec: the Mac's week start (Monday unless it says), as its month starts each row; Sunday the 1st of
        // November 2026 ends the first row
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        let cell = { (day: String) in
            self.app.buttons.matching(NSPredicate(format: "label == %@ OR label BEGINSWITH %@", day, day + ",")).firstMatch
        }
        let sunday = cell("Sunday, Nov 1"), monday = cell("Monday, Nov 2")
        XCTAssert(sunday.waitForExistence(timeout: 5) && monday.exists)
        XCTAssert(sunday.frame.minX > monday.frame.minX, "Monday first: \(sunday.frame.minX) against \(monday.frame.minX)")
        XCTAssert(sunday.frame.minY < monday.frame.minY, "the 1st on the row above")
        shot("month-monday-first")
    }

    func testAnEmptyDayBeforeTodaySaysWhyAsItIs() {
        // 17 Dec: the phone has the four weeks before today (the sample's from Thu, Oct 15): a day there with nothing
        // in it had nothing; before them, the Mac has it ("Before today: ..." was said of every day gone)
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        app.buttons["The month before"].tap()
        let cell = { (day: String) in
            self.app.buttons.matching(NSPredicate(format: "label == %@ OR label BEGINSWITH %@", day, day + ",")).firstMatch
        }
        still(cell("Friday, Oct 16")).tap()  // once the month has slid to its place: a tap on one still sliding stops it
        XCTAssert(app.staticTexts["Nothing planned."].waitForExistence(timeout: 5), "a day it has, with nothing in it")
        cell("Wednesday, Oct 14").tap()
        XCTAssert(app.staticTexts["Before Thu, Oct 15: Friday on your Mac has the past."].waitForExistence(timeout: 5),
                  "before the days it has")
    }

    func testAGlancesTapClosesWhatsOpenOverTheDay() {
        // 23 Dec, the audit: with the Now sheet left open, a widget's next thing opened its day under it
        app.staticTexts["now.title"].tap()
        let sheet = app.staticTexts["now.sheet.title"]
        XCTAssert(sheet.waitForExistence(timeout: 5))
        XCUIDevice.shared.system.open(URL(string: "friday://day/2026-11-13")!)
        XCTAssert(sheet.waitForNonExistence(timeout: 10), "the Now sheet, closed")
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Friday, Nov 13")
        let gym = block("Gym")
        XCUIDevice.shared.system.open(URL(string: "friday://today")!)
        XCTAssert(gym.waitForExistence(timeout: 10))
        gym.coordinate(withNormalizedOffset: CGVector(dx: 0.4, dy: 0.3)).tap()
        XCTAssert(app.buttons["Lock here"].waitForExistence(timeout: 5), "its card")
        XCUIDevice.shared.system.open(URL(string: "friday://now")!)
        XCTAssert(sheet.waitForExistence(timeout: 10), "the live timer's tap: the Now sheet, once the card has gone")
        XCTAssertFalse(app.buttons["Lock here"].exists)
    }

    func testAGlancesTapLeavesAnEventBeingEdited() {
        // 24 Dec, the audit: its card closed under it, and took what was typed; Show stayed over the day asked for
        let appointment = block("Advising appointment")
        for _ in 0..<4 where !appointment.isHittable { app.scrollViews.firstMatch.swipeUp(velocity: .slow) }
        appointment.tap()
        XCTAssert(app.buttons["event.edit"].waitForExistence(timeout: 5))
        app.buttons["event.edit"].tap()
        let title = app.textFields["event.title"]
        XCTAssert(title.waitForExistence(timeout: 5))
        title.tap()
        title.typeText("Bring the form ")
        let typed = title.value as? String
        XCUIDevice.shared.system.open(URL(string: "friday://day/2026-11-13")!)
        sleep(2)
        XCTAssert(title.exists, "still being edited")
        XCTAssertEqual(title.value as? String, typed, "as typed")
        app.buttons["Cancel"].tap()
        XCUIDevice.shared.system.open(URL(string: "friday://today")!)
        XCTAssert(app.buttons["event.edit"].waitForNonExistence(timeout: 10), "done with: its card closes as before")
        app.buttons["Show"].tap()
        let show = app.navigationBars["Show"]
        XCTAssert(show.waitForExistence(timeout: 5))
        XCUIDevice.shared.system.open(URL(string: "friday://day/2026-11-13")!)
        XCTAssert(show.waitForNonExistence(timeout: 10), "Show closes")
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Friday, Nov 13")
    }

    func testTheNowBarsButtonsHaveAThumbsRoom() {
        // 24 Dec, the audit: only their icons answered, 12 points apart: Pause's neighbor marks it done
        let pause = app.buttons["Pause the timer"].firstMatch, done = app.buttons["Stop the timer and mark it done"].firstMatch
        XCTAssert(pause.waitForExistence(timeout: 5))
        for button in [pause, done] {
            XCTAssert(button.frame.width >= 44 && button.frame.height >= 44, "\(button.label): \(button.frame)")
        }
        XCTAssertFalse(pause.frame.insetBy(dx: 0.5, dy: 0).intersects(done.frame), "each its own")
        shot("now-bar")
    }

    func testTheListOfDaysReadsAtTheLargestTextSize() {
        // 24 Dec, the audit: "11:30am–12:4…" in a column that kept its width as the text grew
        app.terminate()
        app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityL"]
        app.launch()
        XCTAssert(app.buttons["View"].waitForExistence(timeout: 30))
        app.buttons["View"].tap()
        app.buttons["List"].tap()
        let time = app.staticTexts["4:40–5:10pm"], title = app.staticTexts["Advising appointment"]
        // so large, the afternoon stands below the screen: scrolled to, as you would
        shot("list-large")
        let days = app.collectionViews.firstMatch  // the List's own
        for _ in 0..<8 where !(time.exists && title.exists) { days.swipeUp(velocity: .slow) }
        shot("list-large-advising")
        XCTAssert(time.waitForExistence(timeout: 5) && title.exists, "\(app.staticTexts.allElementsBoundByIndex.map(\.label))")
        XCTAssert(time.frame.maxY <= title.frame.minY + 1, "the time over the title, with the row's width")
    }

    func testTheNowBarsWordsFitItAtEveryTextSize() {
        // 24 Dec: iOS keeps the bar's height as text grows, and its two lines were cut through, top and bottom
        let given = app.launchArguments
        for size in ["XXL", "XXXL", "AccessibilityL", "AccessibilityXXXL"] {
            app.terminate()
            app.launchArguments = given + ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategory\(size)"]
            app.launch()
            let title = app.staticTexts["now.title"], detail = app.staticTexts["now.detail"]
            XCTAssert(title.waitForExistence(timeout: 30) && detail.exists, size)
            XCTAssertGreaterThan(title.frame.height, 20, "\(size): larger than its ordinary size still")
            shot("now-bar-\(size)")
            let pause = app.buttons["Pause the timer"].firstMatch.frame, tabs = app.tabBars.firstMatch.frame
            XCTAssertLessThanOrEqual(detail.frame.maxY - title.frame.minY, 48, "\(size): the bar's height")
            XCTAssertLessThan(detail.frame.maxY, tabs.minY, "\(size): over the tabs")
            XCTAssertEqual((title.frame.minY + detail.frame.maxY) / 2, pause.midY, accuracy: 2, "\(size): in the bar's middle")
        }
    }

    func testToDoRowsInTwoLinesShowHowFarEachHasCome() {
        // 17 Dec: the Mac's View options → Rows; One line (its default): as it was; Two lines: a bar and its words
        let progress = NSPredicate(format: "value MATCHES %@", ".*( of [0-9]+[hm].*| to do.*|No length yet.*|Fills free time.*)")
        app.tabBars.buttons["To-do"].tap()
        let paper = row("Research paper")
        XCTAssert(paper.waitForExistence(timeout: 10))
        XCTAssertFalse(progress.evaluate(with: paper), "one line: \(paper.value ?? "")")
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = #"{"theme": "Light", "accent_hue": 255, "blocks": "Soft", "head_font": "Serif", "head_weight": "Bold", "hours": "Waking", "deadlines": "Chips", "todo_rows": "Detailed"}"#
        app.launch()
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 30))
        app.tabBars.buttons["To-do"].tap()
        XCTAssert(paper.waitForExistence(timeout: 10))
        XCTAssert(progress.evaluate(with: paper), "two lines: \(paper.value ?? "")")
        shot("todo-two-lines")
    }

    func testTheDayShowsTheMacsHoursAndItsNights() {
        // 17 Dec: the Mac's Hours shown and its sleep and wind-down bands. Waking (its default): the sample's Thursday
        // from its 7:30 wake, the evening's wind-down from 11:30pm marked "only if due"; All day: midnight to midnight
        let scroller = app.scrollViews.firstMatch
        XCTAssert(app.staticTexts["7am"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.staticTexts["6am"].exists || app.staticTexts["3am"].exists, "waking: nothing before 7am")
        for _ in 0..<4 { scroller.swipeUp() }
        XCTAssert(app.staticTexts["only if due"].waitForExistence(timeout: 5), "the wind-down band")
        shot("hours-waking")
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = #"{"theme": "Light", "accent_hue": 255, "blocks": "Soft", "head_font": "Serif", "head_weight": "Bold", "hours": "All day", "deadlines": "Chips", "todo_rows": "Compact"}"#
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        for _ in 0..<4 { app.scrollViews.firstMatch.swipeDown() }
        XCTAssert(app.staticTexts["3am"].waitForExistence(timeout: 5), "all day: the small hours too")
        shot("hours-all-day")
    }

    func testTheDaysDeadlinesAsTheMacMarksThem() {
        // 17 Dec, the user chose the Mac's deadlines for the phone. Count on top (its default): a red "1 due" under the
        // sample's Thursday that lists them and opens one; Due row: the day's under its date, ticked off or opened there
        let count = app.buttons["due.count"]
        XCTAssert(count.waitForExistence(timeout: 5))
        XCTAssertEqual(count.label, "1 due: Research paper")
        count.tap()
        let paper = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Research paper")).firstMatch
        XCTAssert(paper.waitForExistence(timeout: 5), "listed")
        shot("due-count")
        paper.tap()
        let title = app.descendants(matching: .any)["todo.title"]
        XCTAssert(title.waitForExistence(timeout: 5), "its card")
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = #"{"theme": "Light", "accent_hue": 255, "blocks": "Soft", "head_font": "Serif", "head_weight": "Bold", "hours": "Waking", "deadlines": "Lanes", "todo_rows": "Compact"}"#
        app.launch()
        let row = app.descendants(matching: .any)["due.row"]
        XCTAssert(row.waitForExistence(timeout: 30), "the due row")
        XCTAssertFalse(app.buttons["due.count"].exists, "not both")
        let tick = row.buttons["Mark Research paper done"]  // the row's own: its block on the day has one too
        XCTAssert(tick.exists, "ticked off there")
        shot("due-row")
        app.buttons.matching(NSPredicate(format: "identifier == 'due.open' AND label BEGINSWITH %@", "Research paper")).firstMatch.tap()
        XCTAssert(title.waitForExistence(timeout: 5), "opened there")
        app.swipeDown(velocity: .fast)
        XCTAssert(title.waitForNonExistence(timeout: 5), "its card closed")
        tick.tap()  // back after an Undo: iPhone/Tests/main.swift (the sample has no Undo, with no Mac to undo against)
        XCTAssert(tick.waitForNonExistence(timeout: 3), "ticked: gone at once")
    }

    func testABreakShowsAsTheMacsWithItsListToTickOff() {
        // 17 Dec, the user on breaks: "Show + tick off": the sample's Thursday a Light break day; its band, no planned
        // times (its events stay), its list opened from the band, ticked off at once
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_BREAK"] = #"{"date": "2026-11-12", "vacation": {"id": 1, "name": "Long weekend", "mode": "light", "day_n": 1, "days": 3, "work_min": 120, "keep_sleep": false, "things": 2, "ticked": 1}, "items": [{"item_id": 669, "title": "Research paper", "area": null, "preset": "Assignment", "ticked": false, "done": false, "timed_min": 0}, {"item_id": 7, "title": "Gym", "area": null, "preset": "Habit", "ticked": true, "done": false, "timed_min": 30}]}"#
        app.launch()
        let band = app.buttons["break.band"]
        XCTAssert(band.waitForExistence(timeout: 30))
        XCTAssertEqual(band.label, "Long weekend, Light · about 2h a day: 1 thing to do")
        XCTAssertFalse(block("Research paper").exists, "no planned times on a break day")
        XCTAssert(block("Chemistry Lab").exists, "its events stay")
        shot("break-day")
        band.tap()
        let tick = app.buttons["Tick Research paper off"]
        XCTAssert(tick.waitForExistence(timeout: 5), "the day's list")
        tick.tap()
        XCTAssert(app.buttons["Put Research paper back on the list"].waitForExistence(timeout: 2), "ticked at once")
        shot("break-list")
        app.swipeDown(velocity: .fast)
        XCTAssertEqual(band.label, "Long weekend, Light · about 2h a day: All done", "the band's count with it")
        // nothing timed, but at 2:09pm you're in Chemistry Lab: the Mac's bar keeps the event's row (Dock.tsx nowRow);
        // free of it, the bar says the break (iPhone/Tests: Day.breakRow)
        app.buttons["Pause the timer"].firstMatch.tap()
        let title = app.staticTexts["now.title"]
        let inLab = NSPredicate { _, _ in title.exists && title.label == "Chemistry Lab" }
        wait(for: [XCTNSPredicateExpectation(predicate: inLab, object: nil)], timeout: 5)
        XCTAssertFalse(app.staticTexts["now.break"].exists, "an event you're in keeps its row")
        // today's list in one place (20 Dec: "just keep the bottom one"): while the bar is busy, the band is its way in
        XCTAssert(band.exists, "in an event, the band opens today's list")
        // 24 Dec, the audit: the list of days said "Nothing planned." of a break day with things to do; it's in it as it is
        // on the day, and the month's list the same
        app.buttons["View"].tap()
        app.buttons["List"].tap()
        XCTAssert(band.waitForExistence(timeout: 5), "in the list of days")
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        XCTAssert(band.waitForExistence(timeout: 5), "in the month's list")
        band.tap()
        XCTAssert(app.buttons["Put Research paper back on the list"].waitForExistence(timeout: 5), "and opens its list")
    }

    func testTheGlancesWearFridaysAppearance() {
        // 20 Dec, approved (UI/goals-4-2): the live timer's one line, the Dynamic Island, the widgets, drawn in the app
        // from the sample's 2:09pm (timing Research paper); each in Friday's theme, not only the phone's (the user:
        // "correspond with the color settings chosen in friday")
        let looks = [("light", "Light"), ("dark", "Dark")]
        for (name, theme) in looks {
            app.terminate()
            app.launchEnvironment["FRIDAY_GLANCES"] = "1"
            app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = "{\"theme\": \"\(theme)\", \"accent_hue\": 255, \"blocks\": \"Soft\", \"head_font\": \"Serif\", \"head_weight\": \"Bold\", \"hours\": \"Waking\", \"deadlines\": \"Chips\", \"todo_rows\": \"Compact\"}"
            app.launch()
            let lock = app.descendants(matching: .any)["glance.lock"]
            XCTAssert(lock.waitForExistence(timeout: 30), "the live timer's line, while the sample times something")
            XCTAssert(lock.label.hasPrefix("Timing "), "what it's timing: \(lock.label)")
            XCTAssert(app.descendants(matching: .any)["glance.island"].exists, "the Dynamic Island's expanded one")
            XCTAssert(app.buttons["Pause"].exists && app.buttons["Done"].exists, "Pause and Done there")
            XCTAssert(app.descendants(matching: .any)["glance.home"].exists, "the Home Screen's widgets")
            XCTAssert(app.descendants(matching: .any)["glance.accessories"].exists, "the Lock Screen's two")
            // the test simulator's own iCloud sign-in can ask for its password over the app: not Friday's, set aside
            let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
            if springboard.buttons["Not Now"].waitForExistence(timeout: 2) { springboard.buttons["Not Now"].tap() }
            shot("glances-\(name)")
        }
        app.launchEnvironment["FRIDAY_GLANCES"] = nil
        app.launchEnvironment["FRIDAY_SAMPLE_LOOK"] = nil
    }

    func testAnEventsAlertIsOnItsDetails() {
        // 21 Dec, approved: UI/goals-4-2/notifications.html, "the same row on the phone": the event's Alert, set on it
        let lab = block("Chemistry Lab")
        XCTAssert(lab.waitForExistence(timeout: 30))
        lab.tap()
        XCTAssert(app.buttons["event.edit"].waitForExistence(timeout: 5))
        app.buttons["event.edit"].tap()
        XCTAssert(app.navigationBars["Edit event"].waitForExistence(timeout: 5))
        let alert = app.buttons["event.alert"]
        XCTAssert(alert.waitForExistence(timeout: 5), "its Alert row")
        XCTAssert(alert.label.contains("10 minutes before"), "its calendar's: \(alert.label)")
        shot("event-alert")
        alert.tap()
        XCTAssert(app.buttons["1 hour before"].waitForExistence(timeout: 5), "the choices, as Calendar's")
        app.buttons["1 hour before"].tap()
        XCTAssert(app.buttons["event.alert"].label.contains("1 hour before"), "chosen: \(app.buttons["event.alert"].label)")
    }

    func testTryElsewhereOnTheSampleSaysItCant() {
        // 17 Dec: Try elsewhere is the Mac's planner's to answer; the sample week, with no Mac, says so
        let paper = block("Research paper")
        XCTAssert(paper.waitForExistence(timeout: 10))
        paper.tap()
        let ask = app.buttons["elsewhere"]
        XCTAssert(ask.waitForExistence(timeout: 5), "Try elsewhere, on planned work")
        ask.tap()
        XCTAssert(app.staticTexts["Friday on your Mac looks for this; the sample week can't."].waitForExistence(timeout: 5))
        app.swipeDown(velocity: .fast)
        block("Chemistry Lab").tap()
        XCTAssert(app.descendants(matching: .any)["detail.title"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["elsewhere"].exists, "not on an event")
    }

    func testOtherWaysOnTheSampleSaysItCant() {
        // 17 Dec: other ways are the Mac's planner's to find; the sample week, with no Mac, says so
        app.buttons["View"].tap()
        app.buttons["Other ways…"].tap()
        XCTAssert(app.staticTexts["Other ways"].waitForExistence(timeout: 5), "the sheet")
        XCTAssert(app.staticTexts["Friday on your Mac looks for this; the sample week can't."].waitForExistence(timeout: 10))
    }

    func testABlockDraggedPastTheDaysEndStaysOnTheDay() {
        // 18 Dec, task 15: a block dragged past midnight went to the next morning, off the day, pinned in the night. As
        // the Mac's column keeps a drag, the phone stops it at the day's end: the sample's last work, dragged far down
        let math = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label BEGINSWITH %@ AND label ENDSWITH %@", "8", "Math homework 9")).firstMatch
        XCTAssert(math.waitForExistence(timeout: 10))
        for _ in 0..<3 where !math.isHittable { app.scrollViews.firstMatch.swipeUp() }
        let from = math.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2))
        from.press(forDuration: 0.8, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 260)))
        let pinned = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label BEGINSWITH %@ AND label ENDSWITH %@", "Pinned", "Math homework 9")).firstMatch
        XCTAssert(pinned.waitForExistence(timeout: 5), "still on the day, pinned")
        XCTAssert(pinned.label.contains("–12am"), "to the day's end, no further: \(pinned.label)")
        shot("drag-day-end")
    }

    // 23 Dec: Friday stopped while a block was dragged. A new plan from the Mac had put another block in its place, so iOS
    // took the hold back, and the block that was gone was asked where the finger was. While a finger holds a block the day
    // stands still, as Calendar's does, and whatever takes the block away, Friday goes on.

    /// The sample opened again, with `what` happening under the finger as its nth hold begins.
    private func opened(whileHeld what: String) {
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE_WHILE_HELD"] = what
        addTeardownBlock { [app] in app.launchEnvironment["FRIDAY_SAMPLE_WHILE_HELD"] = nil }
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        sleep(1)
    }

    /// The day's blocks of `title`, as said ("8–9:15pm, Math homework 9").
    private func said(_ title: String) -> [String] {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", \(title)"))
            .allElementsBoundByIndex.map(\.label)
    }

    /// The sample's last work of the day: held here, with room above and below it.
    private var math: XCUIElement {
        let found = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label BEGINSWITH %@ AND label ENDSWITH %@", "8", "Math homework 9")).firstMatch
        XCTAssert(found.waitForExistence(timeout: 10))
        for _ in 0..<3 where !found.isHittable { app.scrollViews.firstMatch.swipeUp() }
        return found
    }

    /// "8:15–9:45pm, Math homework 9" with its start half an hour later: "8:45–9:45". Its times are the sample's own, which
    /// aren't the same on every line of Friday.
    private func halfAnHourLess(_ label: String) -> String {
        let times = label.prefix { $0 != "," }.filter { !"apm".contains($0) }.split(separator: "–").map(String.init)
        let start = times[0].split(separator: ":").compactMap { Int($0) }
        let later = start[0] * 60 + (start.count > 1 ? start[1] : 0) + 30
        return "\(later / 60)\(later % 60 == 0 ? "" : String(format: ":%02d", later % 60))–\(times[1])"
    }

    /// `element` once it stands still, however busy the computer: in the same place twice, a moment apart.
    private func still(_ element: XCUIElement) -> XCUIElement {
        XCTAssert(element.waitForExistence(timeout: 10))
        var was = CGRect.null
        for _ in 0..<20 where element.frame != was {
            was = element.frame
            usleep(250_000)
        }
        return element
    }

    private func running(_ when: String) {
        XCTAssertEqual(app.state, .runningForeground, "Friday stopped: \(when)")
    }

    /// A swipe across still turns the day: no hold was left on.
    private func turnsTheDay(from start: CGVector = CGVector(dx: 0.85, dy: 0.45)) {
        let day = app.staticTexts["calendar.day"], before = day.label
        let from = app.coordinate(withNormalizedOffset: start)
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: -260, dy: 4)), withVelocity: 1500, thenHoldForDuration: 0.1)
        let turned = NSPredicate { _, _ in day.label != before }
        wait(for: [XCTNSPredicateExpectation(predicate: turned, object: nil)], timeout: 5)
    }

    func testAPlanThatComesWhileABlockIsHeldWaitsForTheFinger() {
        opened(whileHeld: "plan 1")
        let block = math, was = block.label
        let from = block.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2))
        from.press(forDuration: 3, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 60)))
        running("a new plan came while a block was held")
        let pinned = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label BEGINSWITH %@ AND label ENDSWITH %@", "Pinned: 9", "Math homework 9")).firstMatch
        XCTAssert(pinned.waitForExistence(timeout: 5), "an hour later, where it was let go: \(was), now \(said("Math homework 9"))")
        XCTAssertEqual(said("Math homework 9").filter { $0.hasPrefix("Pinned") }.count, 1, "once: \(said("Math homework 9"))")
        shot("held-plan")
        turnsTheDay()
    }

    func testAPlanThatComesWhileAnEdgeIsHeldWaitsForTheFinger() {
        opened(whileHeld: "plan 2")  // the first hold shows the edges; the second is the edge's
        let block = math, was = block.label
        block.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)).press(forDuration: 0.8)
        let top = app.descendants(matching: .any)["handle.top"]
        XCTAssert(top.waitForExistence(timeout: 5))
        let from = top.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        from.press(forDuration: 3, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 30)))
        running("a new plan came while a block's edge was held")
        let pinned = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label BEGINSWITH %@ AND label ENDSWITH %@", "Pinned: \(halfAnHourLess(was))", "Math homework 9")).firstMatch
        XCTAssert(pinned.waitForExistence(timeout: 5), "its start half an hour later: \(was), now \(said("Math homework 9"))")
        turnsTheDay()
    }

    func testABlockTakenAwayWhileHeldLeavesFridayRunning() {
        opened(whileHeld: "day 1")
        let day = app.staticTexts["calendar.day"]
        let from = math.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2))
        from.press(forDuration: 3, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 60)))
        running("the block held went away")
        XCTAssertEqual(day.label, "Friday, Nov 13", "the other day, shown")
        XCTAssert(!app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Pinned'")).firstMatch.exists, "nothing moved")
        turnsTheDay()
    }

    func testAnEdgeTakenAwayWhileHeldLeavesNoHoldOn() {
        opened(whileHeld: "day 2")
        math.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)).press(forDuration: 0.8)
        let top = app.descendants(matching: .any)["handle.top"]
        XCTAssert(top.waitForExistence(timeout: 5))
        let from = top.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
        from.press(forDuration: 3, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 30)))
        running("the edge held went away")
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Friday, Nov 13", "the other day, shown")
        turnsTheDay()
    }

    func testPausingShowsWhatWasTimedAtOnce() {
        // 18 Dec, the audit for "every action instant": a pause left a hole on the day until the Mac's sitting came; the
        // sample's timer on Math homework 9, paused: its sitting on the day at once (the sample has no Mac to answer)
        let timed = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block.sitting' AND label BEGINSWITH %@", "Timed Math homework 9")).firstMatch
        XCTAssertFalse(timed.exists, "timing it: no sitting yet")
        app.buttons["Pause the timer"].firstMatch.tap()
        XCTAssert(timed.waitForExistence(timeout: 2), "what was timed, at once")
        shot("paused-sitting")
    }

    func testTheWeekStripSlidesBackFourWeeksAndOnAgain() {
        // 17 Dec, the owner: "the top dates in the app should be scrollable ... swipe to see prev dates and future
        // dates", "4 weeks back", sliding "rathern then new dates just popping up": the sample's Thursday, Nov 12, its
        // Mac's past from Oct 15
        let strip = app.descendants(matching: .any)["calendar.strip"]
        XCTAssert(strip.waitForExistence(timeout: 10))
        let day = app.staticTexts["calendar.day"]
        XCTAssertEqual(day.label, "Thursday, Nov 12")
        XCTAssert(strip.frame.height < 120, "a strip, as it was, not a page: \(strip.frame)")  // 17 Dec: it swelled
        strip.swipeRight()
        let back = NSPredicate { _, _ in day.label == "Thursday, Nov 5" }
        wait(for: [XCTNSPredicateExpectation(predicate: back, object: nil)], timeout: 5)
        XCTAssert(app.buttons["Thursday, Nov 5"].isHittable, "the strip slid to that week")
        for _ in 0..<5 { strip.swipeRight() }  // past the first day sent: no further
        let first = NSPredicate { _, _ in day.label == "Thursday, Oct 15" }
        wait(for: [XCTNSPredicateExpectation(predicate: first, object: nil)], timeout: 8)
        shot("strip-past")
        strip.swipeLeft()
        let on = NSPredicate { _, _ in day.label == "Thursday, Oct 22" }
        wait(for: [XCTNSPredicateExpectation(predicate: on, object: nil)], timeout: 5)
    }

    func testLeavingTheSampleLeavesItsDayBehind() {
        // left on the sample's next day, then opened again: that day, not the sample's today
        let today = app.staticTexts["calendar.day"].label
        let from = app.coordinate(withNormalizedOffset: CGVector(dx: 0.85, dy: 0.6))
        from.press(forDuration: 0.05, thenDragTo: from.withOffset(CGVector(dx: -260, dy: 8)), withVelocity: 1500,
                   thenHoldForDuration: 0.1)
        sleep(2)
        XCTAssertNotEqual(app.staticTexts["calendar.day"].label, today, "the next day")
        app.terminate()
        app.launchEnvironment["FRIDAY_SAMPLE"] = "1"  // with its banner: Leave
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"
        app.launch()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 30))
        let next = app.coordinate(withNormalizedOffset: CGVector(dx: 0.85, dy: 0.6))
        next.press(forDuration: 0.05, thenDragTo: next.withOffset(CGVector(dx: -260, dy: 8)), withVelocity: 1500,
                   thenHoldForDuration: 0.1)
        sleep(2)
        app.buttons["sample.leave"].tap()
        XCTAssert(app.buttons["sample.open"].waitForExistence(timeout: 10))
        app.buttons["sample.open"].tap()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["calendar.day"].label, today, "the sample's today again")
    }
}
