import { describe, expect, it } from "vitest"
import { dayLabel, dueDay, dueLabel, greeting, hours, lateBy, monthDay, named, parseLength, sittings, startWhen, when } from "./format"
import { setDayStart } from "./dayStart"
import { toMin } from "./time"

describe("rule lengths", () => {
  it("read as hours", () => {
    expect([hours("2h"), hours("1.5h"), hours("1h30m"), hours("90m"), hours("soon")]).toEqual([2, 1.5, 1.5, 1.5, 0])
  })
})

describe("when", () => {
  it("says the time today, the weekday this week, and the date further off", () => {
    expect(when("2026-10-19T14:00", "2026-10-19")).toBe("2pm")
    expect(when("2026-10-23T17:00", "2026-10-19")).toBe("Fri 5pm")
    expect(when("2026-11-06T17:00", "2026-10-19")).toBe("Fri, Nov 6, 5pm")
    expect(when("2026-10-23", "2026-10-19")).toBe("Fri")
  })

  // 24 Nov, the user's Inbox: Laundry "due Mon 8pm, about 2 days late" and another Laundry "due Mon 8pm, about 4h
  // late": yesterday's Monday and next Monday read the same. A weekday alone is only for the days ahead.
  it("names a day that has passed by its date, never its weekday alone", () => {
    expect(when("2026-11-23T20:00", "2026-11-24")).toBe("Mon, Nov 23, 8pm")
    expect(when("2026-11-30T20:00", "2026-11-24")).toBe("Mon 8pm")
    expect(when("2026-11-23", "2026-11-24")).toBe("Mon, Nov 23")
  })

  it("reads a repeat's window ending at the day start as the end of the day before", () => {
    expect(when("2026-10-27T04:00", "2026-10-20")).toBe("Mon, end of day")
  })

  // 24 Dec, the audit: it was listed under Tuesday, a day more than there was
  it("puts a due at the day start on the day before, and no other", () => {
    expect([dueDay("2026-10-27T04:00"), dueDay("2026-10-27T03:59"), dueDay("2026-10-27T23:59"), dueDay("2026-10-27")]).toEqual(["2026-10-26", "2026-10-27", "2026-10-27", "2026-10-27"])
    expect(dueDay("2026-11-01T04:00")).toBe("2026-10-31")
  })
})

// 13 Dec, the user chose US dates ("Thursday, Nov 12"): the month before the day, a comma after the weekday, the
// time and the year each after a comma; within the week the weekday stays alone, as it was.
describe("dates in US order", () => {
  it("put the month before the day and a comma after the weekday", () => {
    expect(dayLabel("2026-11-12")).toBe("Thu, Nov 12")
    expect(dayLabel("2026-11-12", { long: true })).toBe("Thursday, November 12")
    expect(monthDay("2026-11-06")).toBe("Nov 6")
    expect(monthDay("2026-11-06", { long: true })).toBe("November 6")
  })

  it("say a year after the day, with a comma", () => {
    expect(monthDay("2027-11-06", { year: true })).toBe("Nov 6, 2027")
    expect(monthDay("2026-11-09", { long: true, year: true })).toBe("November 9, 2026")
  })

  it("put a time further off than a week after the date and a comma; within the week the weekday stays alone", () => {
    expect(when("2026-11-06T17:00", "2026-10-19")).toBe("Fri, Nov 6, 5pm")
    expect(when("2026-11-06", "2026-10-19")).toBe("Fri, Nov 6")
    expect(when("2026-10-20T14:00", "2026-10-19")).toBe("Tue 2pm")
    expect(when("2026-10-20", "2026-10-19")).toBe("Tue")
    expect(when("2026-10-25T14:30", "2026-10-19")).toBe("Sun 2:30pm") // six days on: still this week
    expect(when("2026-10-26T14:00", "2026-10-19")).toBe("Mon, Oct 26, 2pm") // seven: the date
    expect(when("2026-10-19T14:00", "2026-10-19")).toBe("2pm")
  })

  it("keep the end of day after the date", () => {
    expect(when("2026-11-07T04:00", "2026-10-19")).toBe("Fri, Nov 6, end of day")
    expect(when("2026-10-23T04:00", "2026-10-19")).toBe("Thu, end of day")
  })
})

// 24 Dec, the audit: "problem set every friday" is due as Saturday starts (4am), and said "Fri, end of day", but the
// To-do drawer, the sections by when and a break's "Due in it" had it on Saturday
describe("dueDay", () => {
  it("one due as your day starts belongs to the day before; any other to its own", () => {
    expect(dueDay("2026-10-24T04:00")).toBe("2026-10-23")
    expect(["2026-10-24T03:45", "2026-10-24T04:15", "2026-10-24T23:59", "2026-10-24T00:00", "2026-10-24"].map(dueDay)).toEqual(Array(5).fill("2026-10-24"))
    expect(dueDay("2026-11-01T04:00")).toBe("2026-10-31")
  })
  it("goes by your own day start, and says the day `when` says", () => {
    setDayStart("06:30")
    try {
      expect(dueDay("2026-10-24T06:30")).toBe("2026-10-23")
      expect(dueDay("2026-10-24T04:00")).toBe("2026-10-24")
      expect(when("2026-10-24T06:30", "2026-10-21")).toBe("Fri, end of day")
    } finally {
      setDayStart("04:00")
    }
  })
})

describe("typed lengths", () => {
  it("reads minutes and hours the way people type them", () => {
    // personal's reading: a bare number is hours up to 8, minutes above.
    const read = ["5", "45", "5m", "10 min", "45 minutes", "1h", "1h30", "1h 30m", "1.5h", "2 hrs", "1:15", "an hour and a half"].map(parseLength)
    expect(read).toEqual([300, 45, 5, 10, 45, 60, 90, 90, 90, 120, 75, 90])
  })
  it("refuses what isn't a length", () => {
    expect(["", "soon", "0", "2 days"].map(parseLength)).toEqual([null, null, null, null])
  })
})

describe("due labels", () => {
  const at = (local: string) => toMin(local)
  it("show the date a day out, count down within the day, and count up once past", () => {
    expect(dueLabel("2026-10-30T17:00", at("2026-10-23T09:00"), "2026-10-23")).toEqual({ text: "Fri, Oct 30, 5pm", tone: "plain" })
    expect(dueLabel("2026-10-23T17:00", at("2026-10-23T13:48"), "2026-10-23")).toEqual({ text: "in 3h 12m", tone: "soon" })
    expect(dueLabel("2026-10-23T09:00", at("2026-10-23T11:05"), "2026-10-23")).toEqual({ text: "2h 5m over", tone: "over" })
    expect(dueLabel("2026-10-20T09:00", at("2026-10-23T11:00"), "2026-10-23")).toEqual({ text: "3d 2h over", tone: "over" })
  })
})

describe("how late, roughly", () => {
  it("rounds to the quarter hour, at least a quarter, and says days past a day", () => {
    expect([lateBy(0.1), lateBy(1.4), lateBy(3), lateBy(25), lateBy(59)]).toEqual(["15m", "1h 30m", "3h", "1 day", "2 days"])
  })
})

describe("timed sittings", () => {
  it("are a day's timer rows in order, each from its start for as long as it ran", () => {
    const rows = [
      { source: "timer", minutes: 19, start: "2026-10-25T15:11" },
      { source: "timer", minutes: 3, start: "2026-10-25T14:45" },
      { source: "review", minutes: 30, start: "2026-10-25T16:00" },
      { source: "timer", minutes: 40, start: "2026-10-25T11:40" },
      { source: "timer", minutes: 10, start: "2026-10-24T09:00" },
      { source: "timer", minutes: 6, start: "2026-10-25T15:30" }, // picks up where 3:11 left off: one sitting
    ]
    expect(sittings(rows, "2026-10-25")).toBe("11:40am–12:20pm, 2:45–2:48pm, 3:11–3:36pm")
    expect(sittings(rows, "2026-10-23")).toBe("")
  })
})

// 4 Dec, the user: "everything should have the associated project/exam name with it"
describe("a task said with whose it is", () => {
  it("adds its project or exam after a colon", () => {
    expect(named("Prep", "Math 1920 Final")).toBe("Prep: Math 1920 Final")
    expect(named("Contribution A Revision", "Psych Final Portfolio")).toBe("Contribution A Revision: Psych Final Portfolio")
  })
  it("leaves a name that already says it, and one that belongs to nothing", () => {
    expect(named("Prep: CS Final", "CS Final")).toBe("Prep: CS Final")
    expect(named("Prep: cs final", "CS Final")).toBe("Prep: cs final")
    expect(named("Laundry", null)).toBe("Laundry")
    expect(named("Laundry", undefined)).toBe("Laundry")
  })
  // 24 Dec, the audit: "Email the TA" for the project "AI" was shown with no project, as "Email" has "ai" in it
  it("a short name inside another word isn't said already", () => {
    expect(named("Email the TA", "AI")).toBe("Email the TA: AI")
    expect(named("Start outline", "Art")).toBe("Start outline: Art")
    expect(named("Kapitel überarbeiten", "Über")).toBe("Kapitel überarbeiten: Über")
    expect(named("Unit 12 notes", "Unit 1")).toBe("Unit 12 notes: Unit 1")
  })
  it("as words of its own it is, wherever it stands and whatever is around it", () => {
    for (const title of ["AI: outline", "Read about ai", "Slides (AI)", "AI", "pre-AI survey"]) expect(named(title, " AI ")).toBe(title)
    expect(named("Homework for C++ (draft)", "C++")).toBe("Homework for C++ (draft)") // not read as a pattern
    expect(named("Homework", "C++")).toBe("Homework: C++")
  })
  // 24 Dec, the audit: "Email Sam", a step of "AI", was shown without it
  it("isn't said by letters inside another word", () => {
    expect(named("Email Sam", "AI")).toBe("Email Sam: AI")
    expect(named("Start sketch", "Art")).toBe("Start sketch: Art")
    expect(named("Read C++ notes", "C++")).toBe("Read C++ notes")
    expect(named("AI: email Sam", "ai")).toBe("AI: email Sam")
    expect(named("Précis", "Pr")).toBe("Précis: Pr")
  })
})

// 23 Dec, the audit: a flight on Thursday at 4am (the usual day start) was "Wed, end of day" in Search and the Now bar:
// right for a due or the end of a repeat's window, wrong for anything that starts then
describe("startWhen", () => {
  it("something that starts at your day start starts that day, at that time", () => {
    expect(startWhen("2026-12-24T04:00", "2026-12-23")).toBe("Thu 4am")
    expect(startWhen("2026-12-24T04:00", "2026-12-24")).toBe("4am")
    expect(startWhen("2027-01-08T04:00", "2026-12-24")).toBe("Fri, Jan 8, 4am")
    setDayStart("07:00")
    try {
      expect(startWhen("2026-12-24T07:00", "2026-12-23")).toBe("Thu 7am") // a 7am class each day
      expect(when("2026-12-24T07:00", "2026-12-23")).toBe("Wed, end of day") // a due then still is
    } finally {
      setDayStart("04:00")
    }
  })
  it("is when() for every other time", () => {
    for (const at of ["2026-12-24T04:01", "2026-12-23T14:00", "2026-12-22T14:00", "2027-02-01T09:30", "2026-12-24"]) expect(startWhen(at, "2026-12-23")).toBe(when(at, "2026-12-23"))
  })
})

// 25 Dec: the brief, opened from the Plan menu in the evening, said "Good morning"
describe("greeting", () => {
  it.each([
    ["03:59", "Good evening"],
    ["04:00", "Good morning"],
    ["11:59", "Good morning"],
    ["12:00", "Good afternoon"],
    ["16:59", "Good afternoon"],
    ["17:00", "Good evening"],
    ["23:30", "Good evening"],
    ["00:10", "Good evening"],
  ])("at %s: %s", (time, said) => expect(greeting(`2026-12-25T${time}`)).toBe(said))
})
