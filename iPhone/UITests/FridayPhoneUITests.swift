import XCTest

/// Friday on your iPhone's screens in the simulator, against the screen tests' Friday (tests/phone/demo.py --screen:
/// Alex's Thursday 12 Nov 2026 at 2pm), reached through the stand-in for iCloud and the Mac app's own link. Run by
/// tests/system/test_iphone_app.py, which starts all that, adds a seminar paper that will be late (so the Inbox asks),
/// and checks afterwards that Friday on the Mac made what the phone changed, once. In order: each builds on the last.
final class FridayPhoneUITests: XCTestCase {
    let given = ProcessInfo.processInfo.environment
    var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchEnvironment["FRIDAY_STANDIN"] = given["FRIDAY_STANDIN"] ?? "http://127.0.0.1:8790/"
        app.launchEnvironment["FRIDAY_SHIFT_MINUTES"] = given["FRIDAY_SHIFT_MINUTES"] ?? "0"
        app.launchEnvironment["FRIDAY_FRESH_VIEWS"] = "1"  // never what the test before left
        app.launchHeard()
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

    /// Anything showing these words: a row or a block reads as one ("1:25–4:25pm, CHEM 2090 Lab"), as VoiceOver reads it.
    func containing(_ words: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    func block(_ title: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@",
                                                             ", \(title)")).firstMatch
    }

    func nowBar() -> (title: String, detail: String) {
        (app.staticTexts["now.title"].label, app.staticTexts["now.detail"].label)
    }

    /// Scrolls until `element` shows, as you'd look for it.
    func scrolled(to element: XCUIElement, tries: Int = 12) -> Bool {
        for _ in 0..<tries where !shows(element) { app.swipeUp() }
        return shows(element)
    }

    /// Its middle is on the screen and nothing's over it. Asked of a row only its edge of which has come up, iOS doesn't
    /// say no: it fails the test ("Activation point invalid", 28 Dec).
    private func shows(_ element: XCUIElement) -> Bool {
        element.exists && app.frame.contains(CGPoint(x: element.frame.midX, y: element.frame.midY)) && element.isHittable
    }

    func test1_theCalendarShowsYourMacsDayAndWhatsOnNow() {
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 60))
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Thursday, Nov 12")
        XCTAssertEqual(app.descendants(matching: .any)["calendar.month"].label, "November", "the month, by Friday's ring")
        XCTAssert(app.buttons["Thursday, Nov 12, today"].isSelected, "today chosen in the week")
        XCTAssert(block("CHEM 2090 Lab").exists && block("Advising appointment").exists, "the day's blocks")
        let line = app.descendants(matching: .any)["now.line"]
        XCTAssert(line.waitForExistence(timeout: 10), "the line at now, once the day has scrolled to it")
        XCTAssert(line.label.hasPrefix("Now, 2"), "at 2pm, 2:01pm…: \(line.label)")
        XCTAssertEqual(nowBar().title, "CHEM 2090 Lab")
        XCTAssertEqual(nowBar().detail, "Now · until 4:25pm")
        XCTAssert(!app.buttons["Start the timer"].exists, "an event is no work to time")
        shot("1-calendar")
    }

    func test2_anotherDayAndTheWeekAsAList() {
        XCTAssert(app.buttons["Friday, Nov 13"].waitForExistence(timeout: 60))
        app.buttons["Friday, Nov 13"].tap()
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Friday, Nov 13")
        XCTAssert(block("ENGL 1170 Seminar").waitForExistence(timeout: 5), "Friday's class")
        XCTAssert(app.buttons["Today"].exists, "a way back to today")
        shot("2-friday")
        app.buttons["View"].tap()  // as Calendar switches its view
        app.buttons["List"].tap()
        XCTAssert(containing("Today · Thu, Nov 12").waitForExistence(timeout: 5))
        shot("2-list")
        XCTAssert(scrolled(to: containing("Wed, Nov 18")), "the seventh day")
        XCTAssert(!containing("Thu, Nov 19").exists, "and no eighth")
        app.buttons["Today"].tap()
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Thursday, Nov 12")
    }

    func test3_aToDoAddedWithPlusShowsAtOnceThenAsYourMacMadeIt() {
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 60))
        app.tabBars.buttons["To-do"].tap()
        XCTAssert(app.buttons["Add a to-do"].waitForExistence(timeout: 10), "To-do's + adds a to-do")
        hold(true)
        addTeardownBlock { self.hold(false) }
        app.buttons["Add a to-do"].tap()
        let field = app.textFields["todo.add"]
        XCTAssert(field.waitForExistence(timeout: 5))
        field.typeText("Buy oat milk ~20m")
        shot("3-add")
        app.buttons["Add"].tap()
        XCTAssert(containing("Buy oat milk ~20m").waitForExistence(timeout: 5), "shown at once, as typed")
        XCTAssert(containing("Sending to your Mac").exists, "before the Mac has it")
        shot("3-todo-sending")
        hold(false)
        XCTAssert(containing("Added").waitForExistence(timeout: 90), "the Mac's word for it, with Undo")
        XCTAssert(app.buttons["Undo"].exists)
        let made = app.descendants(matching: .any).matching(NSPredicate(
            format: "label BEGINSWITH %@ AND NOT (label CONTAINS %@)", "Buy oat milk", "~20m")).firstMatch
        let sent = NSPredicate { _, _ in !self.containing("Sending to your Mac").exists }
        wait(for: [XCTNSPredicateExpectation(predicate: sent, object: nil)], timeout: 30)
        // in its group, as the Mac's To-do lists it (by kind: one with no kind is under Other, last)
        XCTAssert(made.exists || scrolled(to: made), "made on the Mac, once")
        shot("3-todo")
    }

    func test3b_anEventAddedWithPlusOnTheCalendarShowsAtOnceThenAsYourMacMadeIt() {
        XCTAssert(app.buttons["New event"].waitForExistence(timeout: 60), "the calendar's + adds an event")
        hold(true)
        addTeardownBlock { self.hold(false) }
        app.buttons["New event"].tap()
        let title = app.textFields["event.title"]
        XCTAssert(title.waitForExistence(timeout: 5))
        title.typeText("Study group")
        XCTAssert(app.switches["All-day"].exists && containing("Starts").exists && containing("Repeat").exists,
                  "as Calendar's New Event: all day, its times, how it repeats")
        shot("3b-new-event")
        app.buttons["Add"].tap()
        XCTAssert(block("Study group").waitForExistence(timeout: 5), "on the calendar at once")
        XCTAssert(containing("Sending to your Mac").exists, "before the Mac has it")
        shot("3b-event-sending")
        hold(false)
        XCTAssert(containing("Added Study group").waitForExistence(timeout: 90), "the Mac's words for it")
        let made = app.descendants(matching: .any).matching(NSPredicate(
            format: "identifier == 'block' AND label ENDSWITH %@", ", Study group")).firstMatch
        XCTAssert(made.waitForExistence(timeout: 30))
        let sent = NSPredicate { _, _ in !self.containing("Sending to your Mac").exists }  // a moment after it shows
        wait(for: [XCTNSPredicateExpectation(predicate: sent, object: nil)], timeout: 30)
        XCTAssert(!containing("Sending to your Mac").exists, "made on the Mac, once")
        shot("3b-event")
    }

    func test3c_showSwitchesWhatTheCalendarDraws() {
        XCTAssert(app.buttons["Show"].waitForExistence(timeout: 60))
        XCTAssert(block("Seminar paper").waitForExistence(timeout: 30), "Friday's plan: the paper's time tonight")
        app.buttons["Show"].tap()
        let plan = app.switches.matching(NSPredicate(format: "label BEGINSWITH %@", "Friday's plan")).firstMatch
        XCTAssert(plan.waitForExistence(timeout: 5))
        XCTAssertEqual(plan.value as? String, "1", "on at first")
        XCTAssert(containing("What the calendar draws. It never changes the plan.").exists, "the Mac's words")
        shot("3c-show")
        let calendar = app.descendants(matching: .any).matching(identifier: "show.calendar").firstMatch
        for _ in 0..<3 where !calendar.exists { app.swipeUp() }  // below Friday's pages
        XCTAssert(calendar.exists, "the calendars")
        for _ in 0..<3 where !plan.isHittable { app.swipeDown() }
        plan.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.5)).tap()  // its switch
        XCTAssertEqual(plan.value as? String, "0")
        app.buttons["Done"].tap()
        XCTAssert(!block("Seminar paper").exists, "Friday's plan off: its blocks aren't drawn")
        XCTAssert(block("CHEM 2090 Lab").exists, "the events are")
        app.buttons["Show"].tap()
        XCTAssert(plan.waitForExistence(timeout: 5))
        plan.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.5)).tap()
        app.buttons["Done"].tap()
        XCTAssert(block("Seminar paper").waitForExistence(timeout: 5), "on again")
    }

    func test4_searchFindsToDosByWord() {
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 60))
        app.tabBars.buttons["To-do"].tap()
        let search = app.searchFields["Search to-dos"]
        XCTAssert(search.waitForExistence(timeout: 10))
        search.tap()
        search.typeText("webwork")
        XCTAssert(containing("MATH 1910 WebWork 9").waitForExistence(timeout: 5), "found, any case")
        XCTAssert(!containing("Seminar paper").exists && !containing("Laundry").exists, "only what matches")
        shot("4-search")
        search.typeText(" zzz")
        XCTAssert(containing("No Results").waitForExistence(timeout: 5), "nothing matches: said so")
    }

    func test4b_aToDoOpensItsCardAsTheMacsToDoDetailsDoes() {
        // 11 Dec, the user: "can you click into a todo or no?" ... "add those when i click into it"
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 60))
        app.tabBars.buttons["To-do"].tap()
        let search = app.searchFields["Search to-dos"]
        XCTAssert(search.waitForExistence(timeout: 10))
        search.tap()
        search.typeText("seminar")
        let row = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'todo.row' AND label CONTAINS %@", "Seminar paper")).firstMatch
        XCTAssert(row.waitForExistence(timeout: 5))
        row.tap()
        XCTAssert(app.staticTexts["todo.title"].waitForExistence(timeout: 5), "its card")
        XCTAssertEqual(app.staticTexts["todo.title"].label, "Seminar paper")
        for (name, what) in [("Start the timer", "Start"), ("Mark it done", "Done"), ("Might not happen", "might not happen"),
                             ("Delete", "Delete")] {
            XCTAssert(app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", name)).firstMatch.exists, "\(what) on the card")
        }
        XCTAssert(containing("Due").exists && containing("Deadline").exists && containing("Remaining").exists, "its facts")
        let session = app.buttons["todo.session"].firstMatch
        XCTAssert(containing("Planned sessions").exists && session.exists, "when it's planned")
        shot("4b-todo-card")
        session.tap()  // that day on the calendar, the card closed
        XCTAssert(app.tabBars.buttons["Calendar"].waitForExistence(timeout: 5))
        let calendarShown = NSPredicate { _, _ in self.app.tabBars.buttons["Calendar"].isSelected && !self.app.staticTexts["todo.title"].exists }
        wait(for: [XCTNSPredicateExpectation(predicate: calendarShown, object: nil)], timeout: 5)
        // Done shows at once and the card stays open, to open it again
        app.tabBars.buttons["To-do"].tap()
        let essay = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'todo.row' AND label CONTAINS %@", "FWS essay draft")).firstMatch
        XCTAssert(search.waitForExistence(timeout: 5))
        search.tap()
        if search.buttons["Clear text"].exists { search.buttons["Clear text"].tap() }  // the search before, if it's kept
        search.typeText("essay draft")
        XCTAssert(essay.waitForExistence(timeout: 5), "found")
        essay.tap()
        XCTAssert(app.staticTexts["todo.title"].waitForExistence(timeout: 5))
        app.buttons["Mark it done"].tap()
        XCTAssert(app.buttons["Open again"].waitForExistence(timeout: 2), "done at once, the card still open")
        app.buttons["Open again"].tap()
        XCTAssert(app.buttons["Mark it done"].waitForExistence(timeout: 2), "open again at once")
    }

    func test5_theInboxAsksAndIsAnsweredAtOnce() {
        let inbox = app.tabBars.buttons["Inbox"]
        XCTAssert(inbox.waitForExistence(timeout: 60))
        inbox.tap()
        XCTAssert(containing("will be late").waitForExistence(timeout: 30), "the late work the test added")
        XCTAssert(containing("Seminar paper").exists)
        shot("5-inbox")
        // one late or several: Friday words its answer for as many (25 Dec: the sample's homework came to be late too)
        let several = containing("things will be late").exists
        app.buttons["Leave it late"].firstMatch.tap()
        XCTAssert(app.buttons["Leave it late"].waitForNonExistence(timeout: 2), "answered at once")
        // the sample's suggestions still wait on the Mac: never as if none did (23 Dec, the audit)
        XCTAssert(containing("suggestions wait in Friday's Inbox on your Mac").exists)
        XCTAssertFalse(containing("No questions for you here").exists)
        XCTAssert(app.descendants(matching: .any)["toast"].waitForExistence(timeout: 90), "the Mac's answer")
        XCTAssert(containing(several ? "Left late" : "Left it late").exists, "in its words")
    }

    func test6_theTimerStartsFromABlockAndPausesFromTheNowBar() {
        let paper = block("Seminar paper")
        XCTAssert(paper.waitForExistence(timeout: 60))
        XCTAssert(scrolled(to: paper))
        paper.tap()
        XCTAssert(app.staticTexts["detail.title"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["detail.title"].label, "Seminar paper")
        shot("6-detail")
        app.buttons["Start the timer"].tap()
        XCTAssert(app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Pause")).firstMatch.waitForExistence(timeout: 5),
                  "the card stays open, and offers Pause at once")
        app.swipeDown(velocity: .fast)  // the card closed, as you'd close it
        XCTAssert(app.staticTexts["now.title"].waitForExistence(timeout: 5))
        XCTAssertEqual(nowBar().title, "Seminar paper", "timing at once, in the Now bar")
        XCTAssert(nowBar().detail.hasPrefix("Timing"))
        shot("6-timing")
        sleep(8)  // the Mac starts it on its next round
        app.buttons["Pause the timer"].tap()
        XCTAssertEqual(nowBar().title, "CHEM 2090 Lab", "paused at once: the lab again")
    }

    func test8_toDoAndTheCalendarAreShownAsYouChoose() {
        // 11 Dec, the user: "what if you don't want to see it in sorted order but rather the order that you see it on
        // the mac" and "do 2 day view or list view of items + the day in the month (like apple calendar has)"
        XCTAssert(app.tabBars.buttons["To-do"].waitForExistence(timeout: 60))
        app.tabBars.buttons["To-do"].tap()
        XCTAssert(app.staticTexts["Assignments"].waitForExistence(timeout: 15), "same as the Mac's To-do page: by kind")
        app.buttons["View"].tap()
        app.buttons["Group by"].tap()
        app.buttons["By tag"].tap()
        XCTAssert(app.staticTexts["MATH 1910"].waitForExistence(timeout: 5), "by tag, the phone's own")
        XCTAssert(!app.staticTexts["Assignments"].exists)
        shot("8-todo-by-tag")
        app.buttons["View"].tap()
        app.buttons["Same as my Mac"].tap()
        XCTAssert(app.staticTexts["Assignments"].waitForExistence(timeout: 5), "the Mac's way again")
        app.tabBars.buttons["Calendar"].tap()
        app.buttons["View"].tap()
        app.buttons["2 days"].tap()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Thursday, Nov 12 and Friday, Nov 13")
        XCTAssert(block("ENGL 1170 Seminar").exists, "Friday's class, beside Thursday's day")
        shot("8-two-days")
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        XCTAssert(app.descendants(matching: .any)["day.list"].waitForExistence(timeout: 5), "the day's list under the month")
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Friday, Nov 13")).firstMatch.tap()
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Friday, Nov 13")
        XCTAssert(containing("ENGL 1170 Seminar").waitForExistence(timeout: 5), "Friday's, listed")
        shot("8-month")
        app.buttons["View"].tap()
        app.buttons["Day"].tap()  // as the next test expects it
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 5))
    }

    func test8b_aYearAheadShowsAsYourCalendarHasIt() {
        // 11 Dec, the user: "events far into the future don't show up ... events that i have on my calendar no matter
        // when should show up": a flight in April, past Friday's twelve weeks, on its day as the Mac's calendar has it
        XCTAssert(app.tabBars.buttons["Calendar"].waitForExistence(timeout: 60))
        app.tabBars.buttons["Calendar"].tap()
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        XCTAssert(app.descendants(matching: .any)["day.list"].waitForExistence(timeout: 5))
        for _ in 0..<5 { app.buttons["The month after"].tap() }  // November to April
        let day = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Friday, Apr 16")).firstMatch
        XCTAssert(day.waitForExistence(timeout: 5), "April, five months on")
        XCTAssert(day.label.contains("1 thing"), "a dot on its day: \(day.label)")
        day.tap()
        XCTAssert(containing("Flight to Denver").waitForExistence(timeout: 5), "listed on its day")
        containing("Flight to Denver").tap()
        XCTAssert(app.staticTexts["detail.title"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["detail.title"].label, "Flight to Denver")
        XCTAssert(containing("Not in Friday's plan yet").exists && containing("ITH").exists, "as it is, where it is")
        XCTAssert(!app.buttons["Delete"].exists, "not Friday's: nothing to do with it here")
        shot("8b-ahead")
        app.swipeDown(velocity: .fast)
        XCTAssertEqual(app.staticTexts["month.title"].label, "April  2027", "the month, its year as written")
        day.tap()  // the chosen day again: its hours, as Calendar opens a day
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Friday, Apr 16", "its hours")
        XCTAssert(app.buttons["Friday, Apr 16"].waitForExistence(timeout: 5), "the strip shows its own week")
        XCTAssert(block("Flight to Denver").waitForExistence(timeout: 5), "on its hours")
        app.buttons["View"].tap()
        app.buttons["Day"].tap()  // as the next test expects it
        app.buttons["Today"].tap()
    }

    func test8c_aRepeatShowsYearsAheadFromItsRule() {
        // 11 Dec, the user: "what's stopping the calendar from being shown 10 years ahead", then "do the proper fix":
        // a club on Tuesdays and Thursdays, past the year the Mac read time by time, drawn here from its rule
        XCTAssert(app.tabBars.buttons["Calendar"].waitForExistence(timeout: 60))
        app.tabBars.buttons["Calendar"].tap()
        app.buttons["View"].tap()
        app.buttons["Month"].tap()
        XCTAssert(app.descendants(matching: .any)["day.list"].waitForExistence(timeout: 5))
        for _ in 0..<13 { app.buttons["The month after"].tap() }  // November 2026 to December 2027
        XCTAssertEqual(app.staticTexts["month.title"].label, "December  2027")
        for (day, there) in [("Tuesday, Dec 7", true), ("Wednesday, Dec 8", false), ("Thursday, Dec 9", true)] {
            app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", day)).firstMatch.tap()
            let club = containing("Climbing Club")
            XCTAssertEqual(club.waitForExistence(timeout: there ? 5 : 1), there, "\(day): \(there ? "the club" : "none")")
            if day == "Tuesday, Dec 7" { shot("8c-repeat") }
        }
        app.buttons["View"].tap()
        app.buttons["Day"].tap()
        app.buttons["Today"].tap()
    }

    /// A port here that takes a connection and never answers: a link that hasn't answered yet. (17 Dec: the address
    /// this used, 10.255.255.1, is refused at once on some networks, so the phone said it can't reach iCloud instead.)
    /// Listening without accepting: the system completes each connection, and nobody ever reads or replies.
    func silentPort() -> (Int32, Int) {
        let socket = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        var here = sockaddr_in()
        here.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        here.sin_family = sa_family_t(AF_INET)
        here.sin_addr.s_addr = inet_addr("127.0.0.1")
        var size = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafePointer(to: &here) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(socket, $0, size) }
        }
        XCTAssertEqual(bound, 0, "a port on this machine")
        listen(socket, 16)
        _ = withUnsafeMutablePointer(to: &here) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(socket, $0, &size) }
        }
        return (socket, Int(UInt16(bigEndian: here.sin_port)))
    }

    func test8d_tryElsewhereAsksTheMacForTheCheapestOtherPlace() {
        // 17 Dec, the user chose the Mac's Try elsewhere for the phone: the Mac's planner answers, through the link, with
        // the cheapest other place and what it costs rule by rule (Move there pins it, as the Mac's does), or why not
        XCTAssert(app.tabBars.buttons["Calendar"].waitForExistence(timeout: 60))
        app.tabBars.buttons["Calendar"].tap()
        if app.buttons["Today"].exists { app.buttons["Today"].tap() }  // only there on another day
        let paper = block("Seminar paper")
        XCTAssert(paper.waitForExistence(timeout: 30) && scrolled(to: paper))
        paper.tap()
        let ask = app.buttons["elsewhere"]
        XCTAssert(ask.waitForExistence(timeout: 5), "Try elsewhere, on planned work")
        ask.tap()
        let said = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@ OR label BEGINSWITH %@ OR label CONTAINS %@",
                                                        " costs ", "Nowhere else", "under way")).firstMatch
        XCTAssert(said.waitForExistence(timeout: 90), "the Mac's answer")
        shot("8d-elsewhere")
        let move = app.buttons["elsewhere.move"]
        if move.exists {
            move.tap()
            let pinned = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Pinned Seminar paper")).firstMatch
            XCTAssert(pinned.waitForExistence(timeout: 10), "moved there, as the Mac's Move there pins it")
            XCTAssert(app.descendants(matching: .any)["detail.title"].exists, "the card stays open")
        }
        app.swipeDown(velocity: .fast)
    }

    func test8e_otherWaysAreFoundByTheMacAndOneIsPicked() {
        // 17 Dec, the user chose the Mac's Other ways for the phone: found by the Mac's planner one at a time, through
        // the link, each a card as it comes; Pick this plans the week its way, as the Mac's does
        XCTAssert(app.tabBars.buttons["Calendar"].waitForExistence(timeout: 60))
        app.tabBars.buttons["Calendar"].tap()
        app.buttons["View"].tap()
        app.buttons["Other ways…"].tap()
        XCTAssert(app.staticTexts["Other ways"].waitForExistence(timeout: 5), "the sheet")
        let pick = app.buttons.matching(identifier: "way.pick").firstMatch
        let none = app.staticTexts["No other way would change much."]
        let ended = NSPredicate { _, _ in pick.exists || none.exists }
        wait(for: [XCTNSPredicateExpectation(predicate: ended, object: nil)], timeout: 400)
        shot("8e-other-ways")
        if pick.exists {
            pick.tap()
            XCTAssertFalse(app.staticTexts["Other ways"].waitForExistence(timeout: 3), "picked: the sheet closes, as the Mac's")
        }
    }

    func test7c_lookingForTheMacItsRingTurns() {
        // 12 Dec, the user: "when it says looking for friday on your mac, there should be some sort of loading
        // animation": a link that doesn't answer yet keeps the phone looking
        app.terminate()
        let (silent, port) = silentPort()
        defer { close(silent) }
        app.launchEnvironment["FRIDAY_STANDIN"] = "http://127.0.0.1:\(port)/"  // takes the call, never answers: looking
        app.launch()
        let looking = app.descendants(matching: .any)["looking"]
        XCTAssert(looking.waitForExistence(timeout: 10))
        XCTAssert(looking.label.hasPrefix("Looking for Friday on your Mac"), looking.label)
        let first = XCUIScreen.main.screenshot().pngRepresentation
        usleep(350_000)
        shot("7c-looking")
        XCTAssertNotEqual(first, XCUIScreen.main.screenshot().pngRepresentation, "the ring going round")
        let hinted = NSPredicate(format: "label CONTAINS %@", "Open Friday on a Mac")
        wait(for: [XCTNSPredicateExpectation(predicate: hinted, object: looking)], timeout: 15)
    }

    func test7d_aReadThatFailsSaysWhyAndOffersTheSample() {
        // 13 Dec, the review: a first read that failed (offline, iCloud) looked forever, with the wrong advice
        app.terminate()
        app.launchEnvironment["FRIDAY_STANDIN"] = "http://127.0.0.1:9/"  // refused at once
        app.launch()
        let said = app.staticTexts["icloud.unavailable"]
        XCTAssert(said.waitForExistence(timeout: 15))
        XCTAssertEqual(said.label, "The stand-in for iCloud can't be reached. Friday keeps trying.")  // why, said once
        XCTAssert(app.buttons["sample.open"].exists && app.links["privacy"].exists, "the sample to try, the privacy link")
    }

    func test7_withNoMacItSaysHowToGetFriday() {
        app.terminate()
        app.launchEnvironment["FRIDAY_STANDIN"] = ""
        app.launch()
        XCTAssert(app.staticTexts["Friday lives on your Mac"].waitForExistence(timeout: 10))
        shot("7-no-mac")
        // 12 Dec: without a Mac, a sample week to try every screen with (App Review's way in)
        app.buttons["sample.open"].tap()
        XCTAssert(app.staticTexts["calendar.day"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["calendar.day"].label, "Thursday, Nov 12")
        XCTAssert(app.descendants(matching: .any)["sample.banner"].exists, "said to be a sample")
        XCTAssertEqual(app.staticTexts["now.title"].label, "Math homework 9")
        shot("7b-sample")
        app.staticTexts["now.title"].tap()  // the Now bar opens
        XCTAssert(app.staticTexts["now.sheet.title"].waitForExistence(timeout: 5))
        app.swipeDown(velocity: .fast)
        // a block dragged an hour later: pinned there, answered at once, kept here
        let planned = app.descendants(matching: .any).matching(NSPredicate(format: "identifier == 'block' AND label ENDSWITH %@", ", Gym")).firstMatch  // 7:15pm
        XCTAssert(planned.waitForExistence(timeout: 5) && scrolled(to: planned))
        let from = planned.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.15))
        from.press(forDuration: 0.8, thenDragTo: from.withOffset(CGVector(dx: 0, dy: 60)))
        let answered = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@ OR label BEGINSWITH %@", "Pinned", "Locked")).firstMatch
        XCTAssert(answered.waitForExistence(timeout: 5), "answered at once, in the Mac's words")
        XCTAssert(!app.buttons["Undo"].exists, "no Mac to undo against")
        app.buttons["sample.leave"].tap()
        XCTAssert(app.staticTexts["Friday lives on your Mac"].waitForExistence(timeout: 5), "left: as before")
    }
}
