import EventKit
import Foundation
import OSAKit
import UserNotifications

// What the Mac app takes from Calendar, Reminders and Things and gives back, and what a device tells you (23 Dec, the
// audit): the decisions, apart from macOS. Nothing here asks macOS for your calendars, reminders or another app; an
// EKEvent made here is on no calendar of yours.

let newYork = gregorian("America/New_York")

func gregorian(_ zone: String) -> Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: zone)!
    return calendar
}

/// An event as EventKit gives one, on a calendar of nobody's.
func madeUp(_ store: EKEventStore, _ title: String, _ start: Date, _ end: Date, allDay: Bool = false) -> EKEvent {
    let event = EKEvent(eventStore: store)
    event.calendar = EKCalendar(for: .event, eventStore: store)
    event.title = title
    event.isAllDay = allDay
    event.startDate = start
    event.endDate = end
    return event
}

/// One the organizer called off: EventKit alone sets that.
final class CalledOff: EKEvent {
    override var status: EKEventStatus { .canceled }
}

/// Run by a test below as this program on a Mac whose Language & Region has another calendar.
func onAnotherCalendar() {
    let noon = Date(timeIntervalSince1970: 1_792_771_200)  // 23 Oct 2026, noon in New York
    print("this Mac's: \(Calendar.current.identifier)")
    print(MacPayload.day(noon))
    print(MacPayload.day(MacPayload.allDayEnd(start: noon, end: noon)))
    print(MacWriter.moment("2026-10-23", allDay: true).map { "\(Int($0.timeIntervalSince1970))" } ?? "none")
    print(ThingsScript.day(NSAppleEventDescriptor(date: noon)) ?? "none")
}

func calendarTests() {
    let store = EKEventStore()

    test("a repeat says whose clock it keeps, for its days far ahead (24 Dec)") {
        let nine = gregorian("Asia/Tokyo").date(from: DateComponents(year: 2026, month: 10, day: 19, hour: 9))!
        let standup = madeUp(store, "Standup", nine, nine.addingTimeInterval(3600))
        standup.timeZone = TimeZone(identifier: "Asia/Tokyo")
        check(MacPayload.event(standup)?["zone"] == nil, "once: its moment says it all")
        standup.addRecurrenceRule(EKRecurrenceRule(recurrenceWith: .weekly, interval: 1, end: nil))
        check(MacPayload.event(standup)?["zone"] as? String == "Asia/Tokyo", "its own zone: \(MacPayload.event(standup) ?? [:])")
        standup.timeZone = nil
        check(MacPayload.event(standup)?["zone"] == nil, "one that keeps the time wherever you are has none")
        standup.isAllDay = true
        check(MacPayload.event(standup)?["zone"] == nil, "nor has a whole day")
    }

    test("a whole day of a repeat is the same event in every time zone (23 Dec)") {
        let midnight = { (zone: String) in gregorian(zone).date(from: DateComponents(year: 2026, month: 10, day: 23))! }
        let ids = ["America/New_York", "America/Chicago", "Europe/Vienna", "Asia/Tokyo", "UTC"].map {
            MacPayload.occurrenceID("mom", at: midnight($0), allDay: true, calendar: gregorian($0))
        }
        check(Set(ids) == ["mom@1792713600"], "its date's midnight in UTC, wherever the Mac is: \(ids)")
        let ten = Date(timeIntervalSince1970: 1_792_764_000)
        check(MacPayload.occurrenceID("lab", at: ten, allDay: false, calendar: gregorian("Asia/Tokyo")) == "lab@1792764000",
              "a timed one is its moment")
        let birthday = madeUp(store, "Mom's birthday", midnight("America/New_York"), midnight("America/New_York"), allDay: true)
        let sent = MacPayload.event(birthday)?["id"] as? String ?? ""
        check(sent.hasSuffix("@1792713600"), "as it's sent: \(sent)")
        guard let (identifier, at) = MacWriter.parts(sent) else { return check(false, "its parts") }
        check(MacWriter.names(birthday, identifier, at: at), "and found by that")
        check(MacWriter.names(birthday, identifier, at: midnight("America/New_York")), "or by the id it had before")
        check(!MacWriter.names(birthday, identifier, at: at.addingTimeInterval(86400)), "not the next day's")
        check(!MacWriter.names(birthday, "dad", at: at), "nor another event's")
    }

    test("a Mac on the Buddhist calendar reads and writes whole days in the right year (23 Dec)") {
        let process = Process(), pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
        process.arguments = ["--on-another-calendar", "-AppleLocale", "th_TH@calendar=buddhist"]
        process.standardOutput = pipe
        try? process.run()
        let said = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        process.waitUntilExit()
        let lines = said.split(separator: "\n").map(String.init)
        check(lines.first == "this Mac's: buddhist", "the calendar it runs under: \(lines.first ?? "nothing")")
        check(lines.dropFirst() == ["2026-10-23", "2026-10-24", "1792728000", "2026-10-23"], "\(lines)")
    }

    test("a meeting called off isn't sent to Friday (23 Dec)") {
        let start = Date(timeIntervalSince1970: 1_792_764_000)
        let meeting = madeUp(store, "Budget review", start, start.addingTimeInterval(3600))
        check(MacPayload.event(meeting) != nil, "on: sent")
        object_setClass(meeting, CalledOff.self)
        check(MacPayload.event(meeting) == nil, "called off by its organizer: it takes none of your time")
    }

    test("the plan's own events are never read back, whatever calendar they're on (23 Dec)") {
        let start = Date(timeIntervalSince1970: 1_792_764_000)
        let block = madeUp(store, "Essay", start, start.addingTimeInterval(3600))
        block.url = URL(string: "https://example.com/essay")
        check(MacPayload.event(block) != nil, "another link: an event of yours")
        block.url = URL(string: PlanCalendar.scheme + "T4@2026-10-23T10:00")
        check(MacPayload.event(block) == nil, "Friday's plan isn't something it plans around")
    }

    // What Friday can't take along to another account's calendar, which its Calendar menu says (24 Dec)
    test("an event says how many guests it has, without you or a room, and that its link is a call") {
        // EventKit gives nobody a made-up guest, so who counts is asked of the function alone
        check(MacPayload.guests([(true, .person), (false, .person), (false, .unknown), (false, .group)]) == 3, "not you")
        check(MacPayload.guests([(true, .person), (false, .room), (false, .resource)]) == 0, "nor a room")
        let start = Date(timeIntervalSince1970: 1_792_764_000)
        let dinner = madeUp(store, "Dinner", start, start.addingTimeInterval(3600))
        check(MacPayload.event(dinner)?["call"] == nil, "no link, no call")
        for (link, call) in [("https://cornell.zoom.us/j/1", true), ("https://meet.google.com/abc", true),
                             ("https://teams.microsoft.com/l/x", true), ("https://facetime.apple.com/join", true),
                             ("https://example.com/zoom.us", false), ("https://notzoom.us/j", false)] {
            dinner.url = URL(string: link)
            check((MacPayload.event(dinner)?["call"] as? Bool ?? false) == call, link)
        }
        let alone = madeUp(store, "Reading", start, start.addingTimeInterval(3600))
        check(MacPayload.event(alone)?["guests"] == nil, "nobody asked: nothing said")
    }

    test("a whole day's alert on the day itself keeps its time (23 Dec)") {
        let day = newYork.date(from: DateComponents(year: 2026, month: 10, day: 23))!
        let fair = madeUp(store, "Career fair", day, day, allDay: true)
        fair.alarms = [EKAlarm(relativeOffset: 9 * 3600)]
        check(MacPayload.alertMinutes(fair) == -540, "9am on the day: \(String(describing: MacPayload.alertMinutes(fair)))")
        check(MacPayload.event(fair)?["alert_min"] as? Int == -540, "as it's sent")
        fair.alarms = [EKAlarm(absoluteDate: day.addingTimeInterval(8 * 3600))]
        check(MacPayload.alertMinutes(fair) == -480, "one at a moment: from its midnight")
        fair.alarms = [EKAlarm(relativeOffset: -15 * 3600)]
        check(MacPayload.alertMinutes(fair) == 900, "the day before at 9am")
        fair.alarms = [EKAlarm(relativeOffset: 9 * 3600), EKAlarm(relativeOffset: -15 * 3600)]
        check(MacWriter.change(fair, to: ["alerts": [900]]) && fair.alarms?.count == 1, "the nearer goes for the one you set")
        let start = Date(timeIntervalSince1970: 1_792_764_000)
        let timed = madeUp(store, "Lab", start, start.addingTimeInterval(3600))
        timed.alarms = [EKAlarm(relativeOffset: 300)]
        check(MacPayload.alertMinutes(timed) == 0, "a timed event's is never after its start")
    }

    test("a repeat goes to the calendar whole: its month days, months, which of them, numbered weekdays (23 Dec)") {
        for rule in ["FREQ=MONTHLY;BYMONTHDAY=15", "FREQ=MONTHLY;BYDAY=2TU", "FREQ=MONTHLY;BYDAY=-1FR",
                     "FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=1,-1", "FREQ=YEARLY;BYDAY=4TH;BYMONTH=11",
                     "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1", "FREQ=WEEKLY;BYDAY=MO,WE", "FREQ=DAILY;COUNT=5"] {
            let back = MacWriter.recurrence(rule).map(MacPayload.rrule)
            check(back == rule, "\(rule) read back: \(back ?? "nothing")")
        }
        check(MacWriter.recurrence("FREQ=MONTHLY;BYDAY=XX") != nil, "a weekday it can't read is left out, as before")
    }

    test("what Friday had made is remembered only until Friday knows (23 Dec)") {
        let name = "friday-tests-\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defer { defaults.removePersistentDomain(forName: name) }
        defaults.set(["1": ["OLD@1761000000", "home"]], forKey: "fridayMadeEvents")
        let made = Made(defaults: defaults)
        check(made.event(for: 1) == nil, "kept from before, when nothing was forgotten: a new Friday's change 1 is new")
        check(defaults.object(forKey: "fridayMadeEvents") == nil, "and cleared")
        made.keep(1, occurrence: "ABC@1792764000", calendar: "home")
        made.keep(2, occurrence: "DEF@1792764000", calendar: "home")
        check(Made(defaults: defaults).event(for: 1)?.occurrence == "ABC@1792764000", "its answer lost: still known at the next look")
        made.forget(1)
        check(made.event(for: 1) == nil && Made(defaults: defaults).event(for: 1) == nil, "Friday has it: forgotten")
        check(made.event(for: 2) != nil, "only that one")
        made.forget(7)
    }

    test("a change asked for again answers with what was made of it, a move too (23 Dec)") {
        let name = "friday-tests-\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defer { defaults.removePersistentDomain(forName: name) }
        let made = Made(defaults: defaults), start = Date(timeIntervalSince1970: 1_792_764_000)
        let there = madeUp(store, "Dentist", start, start.addingTimeInterval(3600))
        var looked: [String] = []
        let find = { (occurrence: String, calendar: String) -> EKEvent? in
            looked.append("\(occurrence) on \(calendar)")
            return there
        }
        check(MacWriter.again(5, made: made, find: find) == nil && looked.isEmpty, "never made: nothing to answer with")
        made.keep(5, occurrence: "ABC@1792764000", calendar: "work")
        let answer = MacWriter.again(5, made: made, find: find)
        check(answer?["ok"] as? Bool == true && (answer?["event"] as? [String: Any])?["title"] as? String == "Dentist",
              "the event it made or moved: \(String(describing: answer))")
        check(looked == ["ABC@1792764000 on work"], "looked for where it put it: \(looked)")
        check(MacWriter.again(5, made: made, find: { _, _ in nil }) == nil, "gone since: made afresh")
    }

    test("an event moved off the Mac brings its description along; one deleted says nothing of it (24 Dec)") {
        let event = madeUp(store, "Dentist", Date(timeIntervalSince1970: 1_792_764_000), Date(timeIntervalSince1970: 1_792_767_600))
        event.notes = "Join: https://meet.example/abc"
        check(MacWriter.leaving(event, job: ["op": "delete", "moving": true])["notes"] as? String == "Join: https://meet.example/abc", "moved: sent back")
        check(MacWriter.leaving(event, job: ["op": "delete", "moving": false]).isEmpty, "deleted: its words stay on the Mac")
        check(MacWriter.leaving(event, job: ["op": "delete"]).isEmpty, "an older Friday, which doesn't ask")
        event.notes = nil
        check(MacWriter.leaving(event, job: ["op": "delete", "moving": true]).isEmpty, "none to send")
    }

    test("an event moved off the Mac whose answer was lost still brings its description (24 Dec)") {
        // gone from the calendar by the next look, it was answered "gone already", its description with it
        let name = "friday-tests-\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: name)!
        defer { defaults.removePersistentDomain(forName: name) }
        let event = madeUp(store, "Dentist", Date(timeIntervalSince1970: 1_792_764_000), Date(timeIntervalSince1970: 1_792_767_600))
        event.notes = "Join: https://meet.example/abc"
        let job: [String: Any] = ["id": 9, "op": "delete", "moving": true, "calendar": "no-such-calendar", "event": "ABC@1792764000"]
        _ = MacWriter.leaving(event, job: job, made: Made(defaults: defaults))  // taken off, and the answer never arrived
        let again = MacWriter.apply(job, in: EKEventStore(), made: Made(defaults: defaults))
        check(again["ok"] as? Bool == true && again["notes"] as? String == "Join: https://meet.example/abc", "asked again: \(again)")
        let another = MacWriter.apply(job.merging(["id": 10]) { $1 }, in: EKEventStore(), made: Made(defaults: defaults))
        check(another["ok"] as? Bool == true && another["notes"] == nil, "only that one's: \(another)")
        Made(defaults: defaults).forget(9)
        let known = MacWriter.apply(job, in: EKEventStore(), made: Made(defaults: defaults))
        check(known["ok"] as? Bool == true && known["notes"] == nil, "Friday has it: forgotten")
        _ = MacWriter.leaving(event, job: job.merging(["moving": false]) { $1 }, made: Made(defaults: defaults))
        check(defaults.dictionaryRepresentation().keys.filter { $0.hasPrefix("fridayLeft") }.allSatisfy { (defaults.dictionary(forKey: $0) ?? [:]).isEmpty },
              "one you deleted is written down nowhere")
    }

    test("the calendars allowed later, in System Settings, are read then (23 Dec)") {
        let step = CalendarAccess.step
        check(step(.fullAccess, false) == .go && step(.fullAccess, true) == .go, "allowed: read")
        check(step(.notDetermined, false) == .ask, "never asked: asked")
        check(step(.notDetermined, true) == .wait, "its question is up: waited for, not a refusal")
        for status in [EKAuthorizationStatus.denied, .restricted, .writeOnly] {
            check(step(status, false) == .refused && step(status, true) == .refused, "\(status.rawValue): refused, looked at again")
        }
    }

    test("calendars or reminders allowed later are read afresh, not from a store that knew of none (24 Dec)") {
        onMain {
            var status = EKAuthorizationStatus.denied, resets = 0, asked = 0, may = false
            let access = StoreAccess(status: { status }, ask: { asked += 1; return false }, reset: { resets += 1 })
            may = await access.allowed()
            check(!may && access.refused && resets == 0, "refused")
            status = .fullAccess
            may = await access.allowed()
            check(may && !access.refused && resets == 1, "allowed in System Settings: read afresh")
            may = await access.allowed()
            check(may && resets == 1, "once")
            status = .denied
            may = await access.allowed()
            check(!may && access.refused, "switched off again")
            status = .fullAccess
            may = await access.allowed()
            check(may && resets == 2, "and on: afresh again")
            check(asked == 0, "macOS isn't asked what it has answered")

            var answer = false
            status = .notDetermined
            let new = StoreAccess(status: { status }, ask: { asked += 1; return answer }, reset: { resets += 1 })
            may = await new.allowed()
            check(!may && new.refused && asked == 1, "asked, and you said no")
            may = await new.allowed()
            check(!may && new.refused && asked == 1, "once a launch")
            answer = true
            let other = StoreAccess(status: { status }, ask: { asked += 1; return answer }, reset: { resets += 1 })
            may = await other.allowed()
            check(may && !other.refused && resets == 2, "a yes: nothing to read afresh")
        }
        for bridge in ["CalendarBridge", "RemindersBridge"] {
            let source = (try? String(contentsOfFile: "Sources/\(bridge).swift", encoding: .utf8)) ?? ""
            check(source.contains("reset: { [store] in store.reset() })") && source.contains("await access.allowed()"), "\(bridge) goes by it")
        }
    }

    test("a change to a calendar that isn't on this Mac for now waits for it (24 Dec)") {
        // its account signed out for a moment: a delete was answered "gone already", and the event stayed there for good
        let jobs = ["save", "delete", "delete_from", "move", "create", "repeat", "end_repeat"].enumerated().flatMap { n, op in
            [["id": n, "op": op, "calendar": "home", "event": "ABC@1792764000"], ["id": n + 100, "op": op, "calendar": "away", "event": "ABC@1792764000"]]
        } as [[String: Any]]
        let ids = { (has: @escaping (String) -> Bool) in MacWriter.ready(jobs, has: has).compactMap { $0["id"] as? Int } }
        check(ids { $0 == "home" } == Array(0 ... 6), "every kind of change, and not answered: \(ids { $0 == "home" })")
        check(ids { _ in true } == jobs.compactMap { $0["id"] as? Int }, "back: made, in the order asked")
        check(ids { _ in false }.isEmpty, "calendars kept back by macOS: all wait")
        check(MacWriter.ready([["id": 7, "op": "save"]], has: { _ in false }).count == 1, "one that names none is answered, as before")
        let source = (try? String(contentsOfFile: "Sources/CalendarBridge.swift", encoding: .utf8)) ?? ""
        check(source.contains("let ready = MacWriter.ready(jobs, has: { self.store.calendar(withIdentifier: $0) != nil })"), "asked of the Mac")
    }

    test("a reading and Friday's changes take turns (23 Dec)") {
        onMain {
            let turns = InTurn()
            var log: [String] = []
            let work = { (name: String) in
                await turns.run {
                    log.append("\(name) starts")
                    try? await Task.sleep(for: .milliseconds(30))
                    log.append("\(name) ends")
                }
            }
            async let first: Void = work("write")
            async let second: Void = work("read")
            async let third: Void = work("write")
            _ = await (first, second, third)
            check(log.count == 6 && stride(from: 0, to: 6, by: 2).allSatisfy {
                log[$0].hasSuffix("starts") && log[$0 + 1] == log[$0].replacingOccurrences(of: "starts", with: "ends")
            }, "one ends before the next starts: \(log)")
        }
    }
}

func planCalendarTests() {
    typealias Place = PlanCalendar.Place
    let icloud = Place(id: "i", title: "iCloud", kind: .calDAV, isDefault: false)
    let google = Place(id: "g", title: "you@example.com", kind: .calDAV, isDefault: true)
    let exchange = Place(id: "e", title: "University", kind: .exchange, isDefault: false)
    let local = Place(id: "l", title: "On My Mac", kind: .local, isDefault: false)

    test("the plan's calendar goes to iCloud, else where new ones go, else on this Mac (23 Dec)") {
        check(PlanCalendar.order([local, exchange, google, icloud]) == ["i", "g", "l"], "in that order, and nowhere else")
        check(PlanCalendar.order([google, local]) == ["g", "l"], "no iCloud")
        check(PlanCalendar.order([Place(id: "i", title: "iCloud", kind: .calDAV, isDefault: true), local]) == ["i", "l"], "each once")
        check(PlanCalendar.order([exchange]).isEmpty, "never an account you didn't choose for new events")
    }

    test("an account that takes no calendar from apps is passed over (23 Dec)") {
        struct Refused: Error { let by: String }
        var tried: [String] = []
        let one = try? PlanCalendar.first(of: ["i", "g", "l"]) { place in
            tried.append(place)
            if place != "l" { throw Refused(by: place) }
        }
        check(one == "l" && tried == ["i", "g", "l"], "the first that takes it: \(tried)")
        check((try? PlanCalendar.first(of: ["i"]) { _ in throw Refused(by: "i") }) == .none, "none does: it says so")
        check((try? PlanCalendar.first(of: [String]()) { _ in }) == .some(nil), "no account at all")
    }

    test("a block on the plan's calendar says which it is, and whose plan (24 Dec)") {
        let event = madeUp(EKEventStore(), "Essay", Date(), Date().addingTimeInterval(3600))
        for key in ["T4@2026-10-23T14:00:00Z", "break:3"] {
            event.url = URL(string: PlanCalendar.link(key, mac: "mac-1a2b3c4d"))
            let read = PlanCalendar.block(event.url?.absoluteString)
            check(read?.key == key && read?.mac == "mac-1a2b3c4d", "\(String(describing: read))")
            check(MacPayload.event(event) == nil, "and is never read back as your time")
        }
        let before = PlanCalendar.block("friday-block:T4@2026-10-23T14:00:00Z")
        check(before?.key == "T4@2026-10-23T14:00:00Z" && before?.mac == nil, "one from before they said")
        check(PlanCalendar.block("https://example.com/mac-1a2b3c4d") == nil && PlanCalendar.block(nil) == nil, "any other link")
        // which is how a calendar of its own is known, whatever its id is now: one taken for it is removed with the switch
        let mine = PlanCalendar.link("a", mac: "mac-1"), other = PlanCalendar.link("a", mac: "mac-2")
        check(PlanCalendar.ours([mine, mine], mac: "mac-1") && PlanCalendar.ours([mine, "friday-block:old"], mac: "mac-1"), "its own")
        check(!PlanCalendar.ours([other], mac: "mac-1"), "another Mac's, in the same iCloud")
        check(!PlanCalendar.ours([mine, nil], mac: "mac-1") && !PlanCalendar.ours([mine, "https://example.com"], mac: "mac-1"),
              "your own calendar called Friday, a block dragged to it: yours")
        check(!PlanCalendar.ours(["friday-block:old"], mac: "mac-1") && !PlanCalendar.ours([], mac: "mac-1"), "nobody's it can tell")
        let start = Date(timeIntervalSince1970: 1_792_764_000), end = Date(timeIntervalSince1970: 1_792_767_600)
        let wanted = [PlanCalendar.Wanted(key: "a", title: "Essay", start: start, end: end)]
        let have = { (mine: Bool) in [PlanCalendar.Have(key: "a", title: "Essay", start: start, end: end, id: "1", mine: mine)] }
        check(PlanCalendar.changes(have: have(false), wanted: wanted).change.count == 1, "it's made to say whose it is")
        check(PlanCalendar.changes(have: have(true), wanted: wanted).change.isEmpty, "once")
    }

    test("the plan waits for its calendar's account, and knows its calendar when it's back (24 Dec)") {
        // iCloud signed out for a while: a second "Friday" was made elsewhere, and the iPhone's kept the old plan for good
        let away = { (id: String?, name: String?, places: [Place]) in PlanCalendar.away(id: id, name: name, places: places) }
        let empty = Place(id: "i2", title: "iCloud", kind: .calDAV, isDefault: false, holds: false)
        let again = Place(id: "i2", title: "iCloud", kind: .calDAV, isDefault: false)
        check(!away("i", "iCloud", [icloud, local]), "there")
        check(away("i", "iCloud", [google, local]) && away("i", nil, [google, local]), "signed out")
        check(away("i", "iCloud", [empty, local]), "signed in again, its calendars still to come")
        check(!away("i", "iCloud", [again, local]), "back under another id: by its name")
        check(!away("l", "On My Mac", [Place(id: "l", title: "On My Mac", kind: .local, isDefault: true, holds: false)]),
              "you deleted it from this Mac itself: not away")
        check(!away(nil, nil, []), "never made")

        let home = PlanCalendar.home(known:mine:away:)
        check(home("a", [], false) == .keep("a") && home("a", ["b"], true) == .keep("a"), "known by its id")
        check(home(nil, [], true) == .wait, "its account away: none made elsewhere")
        check(home(nil, ["b"], false) == .keep("b"), "back under another id: the same one, by its blocks")
        check(home(nil, ["b"], true) == .keep("b"), "there after all")
        check(home(nil, [], false) == .make, "none yet, or you deleted it: made")
        check(CalendarBridge.away("iCloud").hasPrefix("Your “Friday” calendar is in iCloud, which isn't on this Mac for now."),
              CalendarBridge.away("iCloud"))
        check(CalendarBridge.away(nil).hasPrefix("Your “Friday” calendar is in an account that isn't on this Mac for now."), CalendarBridge.away(nil))
        check(CalendarBridge.away("iCloud").count < 300, "short enough for the server to take")
    }

    test("the plan's calendar is forgotten only once it's gone (23 Dec)") {
        let forgets = PlanCalendar.forgets(found:removed:accountThere:)
        check(forgets(true, true, true), "removed")
        check(!forgets(true, false, true), "its account wouldn't remove it: kept, to try again, and still never read back")
        check(forgets(false, false, true), "you deleted it yourself")
        check(!forgets(false, false, false), "its account isn't there for now: it may come back")
    }
}

func reminderAndThingsTests() {
    let store = EKEventStore()

    test("a reading of Reminders that failed isn't an empty one (23 Dec)") {
        let home = EKCalendar(for: .reminder, eventStore: store)
        home.title = "Home"
        let milk = EKReminder(eventStore: store)
        milk.title = "Milk"
        check(RemindersPayload.body(found: nil, lists: [home]) == nil, "nothing came back: nothing to say")
        check((RemindersPayload.body(found: [], lists: [home])?["reminders"] as? [Any])?.isEmpty == true, "none open: said")
        check((RemindersPayload.body(found: [milk], lists: [home])?["reminders"] as? [Any])?.count == 1, "one open")
    }

    test("your reminders are sent whole again once macOS lets Friday read them, or Friday has no reading (24 Dec)") {
        // the audit: macOS said no, then yes again, and with nothing changed in Reminders nothing was sent for an hour;
        // nor was it on Connect again within the twenty seconds between two looks
        check(RemindersPayload.still("sent", allowed: true, unread: false) == "sent", "as it was")
        check(RemindersPayload.still("sent", allowed: false, unread: false) == nil, "macOS said no since")
        check(RemindersPayload.still("sent", allowed: true, unread: true) == nil, "connected again: Friday has none")
        check(RemindersPayload.still(String?.none, allowed: true, unread: false) == nil, "nothing sent yet")
    }

    test("Things is read afresh, opened if it must be, only when what was sent is gone from Friday (24 Dec)") {
        check(ThingsScript.afresh(unread: true, delivered: true), "connected again between two looks")
        check(!ThingsScript.afresh(unread: true, delivered: false), "not answering yet: not opened every twenty seconds")
        check(!ThingsScript.afresh(unread: false, delivered: true) && !ThingsScript.afresh(unread: false, delivered: false), "read")
    }

    test("a timed reminder says whose clock its due is on (24 Dec)") {
        // due 5pm in New York, read in Vienna: "17:00", six hours early
        let due = { (zone: String?, hour: Int?) in
            RemindersPayload.due(DateComponents(timeZone: zone.flatMap(TimeZone.init(identifier:)), year: 2026, month: 11, day: 20, hour: hour, minute: hour.map { _ in 5 }))
        }
        check(due("America/New_York", 17) == "2026-11-20T17:05:00-05:00", "\(due("America/New_York", 17) ?? "none")")
        check(due("Europe/Vienna", 9) == "2026-11-20T09:05:00+01:00" && due("UTC", 9) == "2026-11-20T09:05:00+00:00", "anywhere")
        check(due(nil, 17) == "2026-11-20T17:05", "5pm wherever you are: as it was")
        check(due("Asia/Tokyo", nil) == "2026-11-20", "a whole day is that day")
        let summer = DateComponents(timeZone: TimeZone(identifier: "America/New_York"), year: 2026, month: 7, day: 1, hour: 17)
        check(RemindersPayload.due(summer) == "2026-07-01T17:00:00-04:00", "that day's offset, not today's")
    }

    test("why Reminders or Things can't be read is said whenever its box doesn't (24 Dec)") {
        // disconnected and connected again, macOS still refusing: "Reading for the first time…" for up to ten minutes
        check(MacAppBox.lacks("denied", ["wanted": true]) && MacAppBox.lacks("denied", ["problem": NSNull()]), "cleared: said again, at once")
        check(!MacAppBox.lacks("denied", ["problem": "denied"]), "said: not again")
        check(MacAppBox.lacks("denied", ["problem": "missing"]), "something else now: said")
        for bridge in ["RemindersBridge", "ThingsBridge"] {
            let source = (try? String(contentsOfFile: "Sources/\(bridge).swift", encoding: .utf8)) ?? ""
            check(source.contains("MacAppBox.lacks(") && !source.contains("lastDenied") && !source.contains("lastSaid"), "\(bridge) goes by it")
        }
    }

    test("Things is asked for its to-dos directly, by its lists' names or their ids (23 Dec)") {
        // `set found to to dos of list "Inbox"` then `{id, name, …} of found` is error -1728 in AppleScript, whatever the
        // app: a list value has no properties, so not one to-do ever came
        for list in ThingsScript.lists {
            let script = ThingsScript.source(list)
            check(script.contains("of to dos of list \"\(list)\""), "\(list), of the app itself: \(script)")
            check(!script.contains("set "), "nothing kept in a variable first")
            check(script.contains("on error number -1728") && script.contains("of to dos of list id \"\(ThingsScript.ids[list] ?? "?")\""),
                  "in another language, by its id")
        }
        check(ThingsScript.ids["Today"] == "TMTodayListSource" && Set(ThingsScript.ids.values).count == 4, "\(ThingsScript.ids)")
    }

    let list = { (items: [NSAppleEventDescriptor]) -> NSAppleEventDescriptor in
        let out = NSAppleEventDescriptor.list()
        for (n, item) in items.enumerated() { out.insert(item, at: n + 1) }
        return out
    }

    test("what Things answers: its to-dos, a refusal, or anything else a failure (23 Dec)") {
        let empty = list((0 ..< 6).map { _ in list([]) })
        let error = { (n: Int) in [OSAScriptErrorNumberKey: n] as [String: Any] }
        func name(_ r: ThingsScript.Reading) -> String {
            switch r {
            case .read(let todos): "read \(todos.count)"
            case .refused: "refused"
            case .failed: "failed"
            }
        }
        check(name(ThingsScript.reading(empty, error: nil, list: "Today")) == "read 0", "an empty list is a reading")
        check(name(ThingsScript.reading(list([]), error: nil, list: "Today")) == "failed", "an answer of another shape isn't")
        check(name(ThingsScript.reading(NSAppleEventDescriptor(string: "no"), error: nil, list: "Today")) == "failed", "nor words")
        check(name(ThingsScript.reading(nil, error: error(-1743), list: "Today")) == "refused", "macOS said no")
        check(name(ThingsScript.reading(nil, error: error(-1744), list: "Today")) == "refused", "it couldn't ask")
        for n in [-1728, -1712, -600] {
            check(name(ThingsScript.reading(nil, error: error(n), list: "Today")) == "failed", "\(n): said, not taken for none")
        }
    }

    test("Things is opened by Friday once, when you connect it, then read while it's open (23 Dec)") {
        let now = Date()
        let due = { (running: Bool, opened: Bool, ago: TimeInterval?) in
            ThingsScript.due(running: running, opened: opened, last: ago.map { now.addingTimeInterval(-$0) }, now: now)
        }
        check(due(false, false, nil), "just connected: read, though it's closed")
        check(!due(false, true, nil), "Friday opened again: Things isn't opened with it")
        check(due(true, true, nil), "open: read")
        check(!due(true, true, 60) && due(true, true, 601), "again ten minutes after a reading, or one that failed")
        check(!due(false, true, 6000), "closed since: never opened again")
    }

    test("its scripts run beside the window, one at a time (23 Dec)") {
        // the main thread waits here, as the window's would have: one that needed it would never end
        let (answer, error) = waited { await ThingsScript.run("return {{\"a\", \"b\"}, 3}") }
        check(answer?.numberOfItems == 2 && answer?.atIndex(1)?.atIndex(2)?.stringValue == "b" && error == nil, "\(String(describing: answer))")
        let (none, why) = waited { await ThingsScript.run("error \"no\" number -1728") }
        check(none == nil && ThingsScript.number(why) == -1728, "its error's number: \(String(describing: why))")
        let counted = waited { () -> [Int] in
            await withTaskGroup(of: Int.self) { group in
                for n in 1 ... 4 { group.addTask { Int(await ThingsScript.run("delay 0.05\nreturn \(n)").0?.int32Value ?? 0) } }
                return await group.reduce(into: []) { $0.append($1) }.sorted()
            }
        }
        check(counted == [1, 2, 3, 4], "several asked at once: each its own answer: \(counted)")
    }
}

func tellingTests() {
    let dentist = { (at: String, allDay: Bool) in
        Telling.Event(id: 7, title: "Dentist", start: allDay ? "2026-10-23T00:00" : "2026-10-23T13:00", at: at,
                      allDay: allDay, location: "Baker 200")
    }

    test("an alert on another day says which day it's for (23 Dec)") {
        let body = { (at: String, clock: String) in Telling.banner(dentist(at, false), clock: clock).body }
        check(body("2026-10-23T12:50:00-04:00", "12h") == "1pm · Baker 200", "the same day: only its time")
        check(body("2026-10-22T13:00:00-04:00", "12h") == "Fri 1pm · Baker 200", "a day before: \(body("2026-10-22T13:00:00-04:00", "12h"))")
        check(body("2026-10-21T13:00:00-04:00", "24h") == "Fri 13:00 · Baker 200", "two days, on a 24-hour clock")
        check(body("2026-10-17T13:00:00-04:00", "12h") == "Fri 1pm · Baker 200", "six days: that Friday")
        check(body("2026-10-16T13:00:00-04:00", "12h") == "Oct 23, 1pm · Baker 200", "a week before is a Friday too: the date")
        let day = { (at: String) in Telling.banner(dentist(at, true), clock: "12h").body }
        check(day("2026-10-22T09:00:00-04:00") == "Fri, all day · Baker 200", "a whole day, as it was")
        check(day("2026-10-23T09:00:00-04:00") == "Fri, all day · Baker 200", "on the day")
        check(day("2026-10-15T09:00:00-04:00") == "Oct 23, all day · Baker 200", "a week or more before: the date")
        let winter = Telling.Event(id: 8, title: "New Year", start: "2027-01-01T00:30", at: "2026-12-31T23:30:00-05:00", allDay: false, location: nil)
        check(Telling.banner(winter, clock: "12h").body == "Fri 12:30am", "over midnight, and the year: \(Telling.banner(winter, clock: "12h").body)")
    }

    test("an alert rings at its moment, wherever the phone is by then (23 Dec)") {
        let soon = Date(timeIntervalSince1970: (Date().timeIntervalSince1970 / 60).rounded(.up) * 60 + 7200)
        let parts = Telling.parts(soon)
        check(parts.timeZone == TimeZone(identifier: "UTC"), "its own zone said: \(parts)")
        let trigger = UNCalendarNotificationTrigger(dateMatching: parts, repeats: false)
        let home = NSTimeZone.default
        defer { NSTimeZone.default = home }
        for zone in ["America/Los_Angeles", "Europe/Vienna", "Asia/Tokyo"] {
            NSTimeZone.default = TimeZone(identifier: zone)!
            check(trigger.nextTriggerDate() == soon, "in \(zone): \(String(describing: trigger.nextTriggerDate())), not \(soon)")
        }
    }

    test("the alerts waiting from before, on the clock on the wall, are set again (23 Dec)") {
        let e = dentist("2026-10-23T12:50:00-04:00", false)
        let old = "friday.event.7.2026-10-23T12:50:00-04:00.Dentist.1pm · Baker 200"
        let (remove, add) = Telling.reschedule([e], clock: "12h", waiting: [old])
        check(remove == [old] && add == [e], "taken away and set again: \(remove) \(add)")
        check(Telling.reschedule([e], clock: "12h", waiting: [Telling.id(e, clock: "12h")]) == ([], []), "once: then left waiting")
    }

    test("macOS is asked about notifications once there's one to tell (23 Dec)") {
        let e = dentist("2026-10-23T12:50:00-04:00", false), late = Telling.Waiting(key: "decision:late", title: "Late work")
        let asks = { (inbox: Bool, events: [Telling.Event], waiting: [Telling.Waiting]) in
            Telling.asks(Telling.Said(inbox: inbox, events: events, waiting: waiting))
        }
        check(!asks(true, [], []), "a new Friday: nothing to tell, though the switch is on")
        check(asks(true, [], [late]) && asks(false, [e], []), "something in the Inbox, or an alert")
        check(!asks(false, [], [late]), "the Inbox's switched off")
    }
}
