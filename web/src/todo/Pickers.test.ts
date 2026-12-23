import { describe, expect, it } from "vitest"
import { everyN, onDaysToo, quickDues, readRelative, repeatDays, repeatEnd, repeatLabel, repeatSummary, stepLength } from "./Pickers"

describe("a repeat in words", () => {
  it("says every other week, every month and every few days", () => {
    expect(everyN("rrule:FREQ=WEEKLY;INTERVAL=2")).toBe("Every other week")
    expect(everyN("rrule:FREQ=WEEKLY;INTERVAL=4")).toBe("Every 4 weeks")
    expect(everyN("rrule:FREQ=MONTHLY")).toBe("Every month")
    expect(everyN("rrule:FREQ=DAILY;INTERVAL=3")).toBe("Every 3 days")
    expect(everyN("rrule:FREQ=WEEKLY;BYDAY=MO")).toBeNull()
    expect(repeatLabel({ every: "rrule:FREQ=MONTHLY", perWindow: null })).toBe("Every month")
  })
})

describe("− and + on a length", () => {
  it("step by a quarter hour, half an hour or an hour as the length grows, landing on the step", () => {
    const up = (m: number) => stepLength(m, true)
    const down = (m: number) => stepLength(m, false)
    expect([up(60), up(105), up(120), up(150), up(300), up(315), up(600)]).toEqual([75, 120, 150, 180, 360, 360, 660])
    expect([down(75), down(120), down(150), down(300), down(315), down(360), down(30), down(15)]).toEqual([60, 105, 120, 270, 300, 300, 15, 15])
  })

  it("come back to where they started, from a length on the step", () => {
    for (const m of [15, 45, 120, 150, 300, 420, 900]) expect(stepLength(stepLength(m, true), false)).toBe(m)
  })
})

describe("plain days are read at once, as the server reads them", () => {
  // Wednesday 28 Oct 2026, 11am. The server's readings of that morning: a day is its next one, today included.
  const now = "2026-10-28T11:00"
  const at = (text: string) => readRelative(text, now)
  it("today, tomorrow and their short forms", () => {
    expect([at("today"), at("Today "), at("tonight"), at("eod")]).toEqual(Array(4).fill("2026-10-28T23:59"))
    expect([at("tomorrow"), at("tmrw"), at("tmr"), at("tom")]).toEqual(Array(4).fill("2026-10-29T23:59"))
  })
  it("a weekday is its next one, today's own included", () => {
    expect(at("wed")).toBe("2026-10-28T23:59")
    expect(at("wednesday")).toBe("2026-10-28T23:59")
    expect(at("thu")).toBe("2026-10-29T23:59")
    expect(at("thurs")).toBe("2026-10-29T23:59")
    expect(at("fri")).toBe("2026-10-30T23:59")
    expect(at("this fri")).toBe("2026-10-30T23:59")
    expect(at("sat")).toBe("2026-10-31T23:59")
    expect(at("sun")).toBe("2026-11-01T23:59")
    expect(at("mon")).toBe("2026-11-02T23:59")
    expect(at("Tuesday")).toBe("2026-11-03T23:59")
  })
  it("leaves the rest to the server", () => {
    for (const text of ["next fri", "fri 5pm", "today 5pm", "oct 30", "friday-ish", "monk"]) expect(at(text)).toBeNull()
  })
})

// 23 Dec, the audit: at 1:10am, before the day start, "Today" in the due picker was 11:59pm of the day before, already
// past, so the to-do was late at once; the same words in the add line gave the day that had begun (core/quickadd.py).
describe("a due picked or typed after midnight, before your day starts", () => {
  const now = "2026-12-24T01:10" // Thursday; Friday's day is still Wednesday the 23rd
  const today = "2026-12-23"
  it("typed, is never already past: today and tonight are the day that's begun, a weekday gone is next week's", () => {
    for (const text of ["today", "tonight", "eod", "midnight"]) expect(readRelative(text, now, today)).toBe("2026-12-24T23:59")
    expect(readRelative("tomorrow", now, today)).toBe("2026-12-24T23:59") // as the server reads it at that hour
    expect(readRelative("wed", now, today)).toBe("2026-12-30T23:59")
    expect(readRelative("thu", now, today)).toBe("2026-12-24T23:59")
    expect(readRelative("in 3 days", now, today)).toBe("2026-12-26T23:59")
  })
  it("picked, offers that day once, and none that's over", () => {
    const offered = quickDues(null, today, now)
    expect(offered.map(([label]) => label)).toEqual(["Tomorrow", "Fri 25", "In a week", "No due date"])
    for (const [, due] of offered) if (due) expect(due > now).toBe(true)
  })
  it("the rest of the day is as it was", () => {
    expect(readRelative("today", "2026-12-23T23:58", today)).toBe("2026-12-23T23:59")
    expect(quickDues(null, today, "2026-12-23T23:58").map(([label, due]) => [label, due])).toEqual([
      ["Today", "2026-12-23T23:59"], ["Tomorrow", "2026-12-24T23:59"], ["Fri 25", "2026-12-25T23:59"], ["In a week", "2026-12-30T23:59"], ["No due date", null],
    ])
  })
})

// 23 Dec, the audit: due yesterday at 2pm, "Today" pressed at 4pm made it due today at 2pm, late still.
describe("a quick pick keeps the due's time of day", () => {
  const due = (value: string, now: string) => Object.fromEntries(quickDues(value, "2026-12-23", now))
  it("while that's still to come", () => {
    expect(due("2026-12-22T14:00", "2026-12-23T11:00").Today).toBe("2026-12-23T14:00")
    expect(due("2026-12-22T14:00", "2026-12-23T16:00").Tomorrow).toBe("2026-12-24T14:00")
  })
  it("else it's the end of that day", () => {
    expect(due("2026-12-22T14:00", "2026-12-23T16:00").Today).toBe("2026-12-23T23:59")
    expect(due("2026-12-22T14:00", "2026-12-23T14:00").Today).toBe("2026-12-23T23:59")
  })
  it("a step's empty choice is its project's due", () => {
    expect(quickDues(null, "2026-12-23", "2026-12-23T11:00", true).at(-1)).toEqual(["With its project", null])
  })
})

// 23 Dec, the audit: "read ch 4 every other tue" and "gym every fri until dec 30" said only "Repeats", with no day lit
// and "Never" lit under Ends, and pressing a day made every other week every week and dropped the end.
describe("a repeat every few weeks, or with a last day", () => {
  const other = "rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU"
  const until = "rrule:FREQ=WEEKLY;BYDAY=FR;UNTIL=20261230T235959"
  const say = (every: string) => repeatSummary({ every, perWindow: null })
  it("is said in words, on the chip too", () => {
    expect(say(other)).toBe("Every other Tue.")
    expect(say("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH")).toBe("Every other week on Tue, Thu.")
    expect(say("rrule:FREQ=WEEKLY;INTERVAL=3;BYDAY=TU")).toBe("Every 3 weeks on Tue.")
    expect(say(until)).toBe("Every Fri, until Dec 30.")
    expect(say("rrule:FREQ=WEEKLY;UNTIL=20261230T235959")).toBe("Every week, until Dec 30.")
    expect(say("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU;COUNT=5")).toBe("Every other Tue, 5 times.")
    expect(repeatLabel({ every: other, perWindow: null })).toBe("Every other Tue")
    expect(repeatLabel({ every: until, perWindow: null })).toBe("Every Fri, until Dec 30")
  })
  it("lights its days, and its end isn't never", () => {
    expect(repeatDays(other)).toEqual([1])
    expect(repeatDays(until)).toEqual([4])
    expect(repeatEnd(until)).toBe(";UNTIL=20261230T235959")
    expect(repeatEnd("rrule:FREQ=WEEKLY;BYDAY=FR;COUNT=5")).toBe(";COUNT=5")
    expect(repeatEnd(other)).toBe("")
    expect(repeatEnd("fri")).toBe("")
  })
  it("keeps how many weeks apart and its end when a day is added", () => {
    expect(onDaysToo(other, [1, 3], "")).toBe("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH")
    expect(onDaysToo(until, [3, 4], ";UNTIL=20261230T235959")).toBe("rrule:FREQ=WEEKLY;BYDAY=TH,FR;UNTIL=20261230T235959")
    expect(onDaysToo("rrule:FREQ=WEEKLY;INTERVAL=2", [3], "")).toBe("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TH")
  })
  it("leaves the plain ones in the add line's own words", () => {
    expect(onDaysToo("fri", [3, 4], "")).toBe("thu,fri")
    expect(onDaysToo("rrule:FREQ=MONTHLY", [3], "")).toBe("thu") // months apart aren't weeks
    expect(onDaysToo("fri", [], ";COUNT=5")).toBeNull()
    expect(onDaysToo("day", [0, 1, 2, 3, 4, 5], ";COUNT=5")).toBe("rrule:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR,SA;COUNT=5")
    expect(say("fri")).toBe("Every Fri.")
    expect(say("weekdays")).toBe("Every weekday.")
  })
})
