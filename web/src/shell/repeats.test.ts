import { describe, expect, it } from "vitest"
import { dayOf, daysIn, movedRule, onDays, repeatChoices, sayRepeat, splitCount, withCount } from "./repeats"

const FRIDAY = "2026-10-30T18:15"

describe("how an event repeats", () => {
  it("offers the choices with the event's own day", () => {
    expect(dayOf(FRIDAY)).toBe(4)
    expect(repeatChoices(FRIDAY).map((c) => c.label)).toEqual([
      "Doesn't repeat",
      "Every day",
      "Every week on Friday",
      "Every other Friday",
      "Every weekday (Mon–Fri)",
      "Every month on the 30th",
    ])
    expect(repeatChoices("2026-11-01T10:00").at(-1)?.label).toBe("Every month on the 1st")
    expect(repeatChoices("2026-11-22T10:00").at(-1)?.label).toBe("Every month on the 22nd")
    expect(repeatChoices("2026-11-12T10:00").at(-1)?.label).toBe("Every month on the 12th")
  })

  it("says a rule in words, with how many times", () => {
    expect(sayRepeat(null, FRIDAY)).toBe("Doesn't repeat")
    expect(sayRepeat("rrule:FREQ=WEEKLY;BYDAY=FR;COUNT=10", FRIDAY)).toBe("Every week on Friday, 10 times")
    expect(sayRepeat("rrule:FREQ=DAILY;COUNT=1", FRIDAY)).toBe("Every day, 1 time") // 23 Dec, the audit: "1 times"
    expect(sayRepeat("rrule:FREQ=WEEKLY;BYDAY=TU,TH", FRIDAY)).toBe("Every Tue, Thu")
    expect(sayRepeat("rrule:FREQ=WEEKLY", FRIDAY)).toBe("Every week on Friday") // as the old list made them
  })

  it("builds and reads chosen days and an end", () => {
    expect(onDays([3, 1])).toBe("rrule:FREQ=WEEKLY;BYDAY=TU,TH")
    expect(daysIn("rrule:FREQ=WEEKLY;BYDAY=TU,TH;COUNT=5")).toEqual([1, 3])
    expect(daysIn("rrule:FREQ=DAILY")).toBeNull()
    expect(withCount("rrule:FREQ=DAILY", 5)).toBe("rrule:FREQ=DAILY;COUNT=5")
    expect(withCount("rrule:FREQ=DAILY", null)).toBe("rrule:FREQ=DAILY")
    expect(splitCount("rrule:FREQ=DAILY;COUNT=5")).toEqual({ base: "rrule:FREQ=DAILY", count: 5, until: null })
  })

  it("ends on a day, the end said in words, and keeps it when its days change (4 Dec: a repeating event's stop date)", () => {
    expect(withCount("rrule:FREQ=WEEKLY;BYDAY=TU,TH", null, "2026-12-10")).toBe("rrule:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959")
    expect(splitCount("rrule:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959")).toEqual({ base: "rrule:FREQ=WEEKLY;BYDAY=TU,TH", count: null, until: "2026-12-10" })
    expect(withCount("rrule:FREQ=DAILY", 3, "2026-12-10")).toBe("rrule:FREQ=DAILY;COUNT=3") // a count wins: one end only
    expect(sayRepeat("rrule:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261210T235959", "2026-12-01T10:00")).toBe("Every Tue, Thu, until Dec 10")
    expect(movedRule("rrule:FREQ=WEEKLY;BYDAY=TU;UNTIL=20261210T235959", "2026-12-01", "2026-12-02")).toBe("rrule:FREQ=WEEKLY;BYDAY=WE;UNTIL=20261210T235959")
  })

  it("moves a weekly rule with the event's day, and leaves others", () => {
    expect(movedRule("rrule:FREQ=WEEKLY;BYDAY=FR", FRIDAY, "2026-10-31T18:15")).toBe("rrule:FREQ=WEEKLY;BYDAY=SA")
    expect(movedRule("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=FR;COUNT=4", FRIDAY, "2026-11-02T18:15")).toBe("rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO;COUNT=4")
    expect(movedRule("rrule:FREQ=WEEKLY;BYDAY=TU,TH", FRIDAY, "2026-10-31T18:15")).toBe("rrule:FREQ=WEEKLY;BYDAY=TU,TH")
    expect(movedRule(null, FRIDAY, "2026-10-31T18:15")).toBeNull()
  })

  it("moves a monthly rule on the event's own date with it, and says any other's day (23 Dec, the audit)", () => {
    // on the 20th, "Every month on the 20th", moved to the 21st: the first was on the 21st and all the others on the
    // 20th, and the pane said only "Repeats"
    const monthly = "rrule:FREQ=MONTHLY;BYMONTHDAY=20"
    expect(movedRule(monthly, "2026-10-20T10:00", "2026-10-21T10:00")).toBe("rrule:FREQ=MONTHLY;BYMONTHDAY=21")
    expect(movedRule(`${monthly};COUNT=6`, "2026-10-20T10:00", "2026-11-03T10:00")).toBe("rrule:FREQ=MONTHLY;BYMONTHDAY=3;COUNT=6")
    expect(movedRule(monthly, "2026-10-05T10:00", "2026-10-21T10:00")).toBe(monthly) // not its own date: as it was
    expect(movedRule("rrule:FREQ=MONTHLY;BYMONTHDAY=1,15", "2026-10-15T10:00", "2026-10-21T10:00")).toBe("rrule:FREQ=MONTHLY;BYMONTHDAY=1,15")
    expect(sayRepeat(monthly, "2026-10-05T10:00")).toBe("Every month on the 20th")
    expect(sayRepeat(`${monthly};COUNT=6`, "2026-10-05T10:00")).toBe("Every month on the 20th, 6 times")
  })
})

describe("a repeat from before the choices said its day", () => {
  it("is said with the event's own day, with how many times when it ends", () => {
    expect(sayRepeat("rrule:FREQ=WEEKLY", FRIDAY)).toBe("Every week on Friday")
    expect(sayRepeat("rrule:FREQ=WEEKLY;INTERVAL=2;COUNT=4", FRIDAY)).toBe("Every other Friday, 4 times")
    expect(sayRepeat("rrule:FREQ=MONTHLY", FRIDAY)).toBe("Every month on the 30th")
    expect(sayRepeat("rrule:FREQ=YEARLY", FRIDAY)).toBe("Repeats")
    expect(sayRepeat(null, FRIDAY)).toBe("Doesn't repeat")
  })
})
