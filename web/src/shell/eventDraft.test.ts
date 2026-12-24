// An event open in the drawer (eventDraft.ts): what saving it sends, what it takes from the event meanwhile, and what
// a change to its times does (23 Dec, the audit).
import { describe, expect, it } from "vitest"
import { allOf, changedOf, draftAt, draftOf, refreshedDraft, restaged, saidTimes, unsaved, withAllDay, withEnd } from "./eventDraft"

const item = (more: object = {}) =>
  ({ id: 7, title: "Gym", start: "2026-11-12T14:00", end: "2026-11-12T15:00", series_id: null, color: null, notes: "", calendar: null, saves_to_calendar: false, location: null, alert_min: 10, ...more }) as Parameters<typeof draftOf>[0]
const open = (more: object = {}) => draftOf(item(more))

describe("saving an event sends what you changed (a note typed on one dragged meanwhile put it back to its old time)", () => {
  it("a note alone, not its time or color", () => {
    expect(changedOf({ ...open(), notes: "Bring shoes" })).toEqual({ notes: "Bring shoes" })
  })

  it("nothing when nothing changed, spaces around it aside", () => {
    expect(changedOf(open())).toEqual({})
    expect(changedOf({ ...open({ location: "Teagle" }), title: " Gym ", location: "Teagle " })).toEqual({})
  })

  it("its time as a pair, whichever end moved", () => {
    expect(changedOf({ ...open(), end: "2026-11-12T16:00" })).toEqual({ start: "2026-11-12T14:00", end: "2026-11-12T16:00" })
    expect(changedOf({ ...open(), start: "2026-11-12T13:00" })).toEqual({ start: "2026-11-12T13:00", end: "2026-11-12T15:00" })
  })

  it("whether it keeps its time from work only with all day, its alert only when set, a place cleared as none", () => {
    expect(changedOf({ ...open(), allDay: true, start: "2026-11-12T00:00", end: "2026-11-13T00:00" })).toEqual({ start: "2026-11-12T00:00", end: "2026-11-13T00:00", blocks_time: false })
    expect(changedOf({ ...open(), alert: null })).toEqual({ alert_min: null })
    expect(changedOf({ ...open({ location: "Teagle" }), location: "" })).toEqual({ location: null })
    expect(changedOf({ ...open(), color: "blue" })).toEqual({ color: "blue" })
  })

  it("everything for a new one", () => {
    const all = allOf({ ...draftAt("2026-11-12T14:00"), title: "New " })
    expect(all).toEqual({ title: "New", start: "2026-11-12T14:00", end: "2026-11-12T15:00", color: null, notes: "", location: null, blocks_time: true })
    expect(changedOf({ ...draftAt("2026-11-12T14:00"), title: "New " })).toEqual(all)
  })
})

describe("an open event changed elsewhere", () => {
  it("takes its new time, and keeps what you typed", () => {
    const typed = { ...open(), notes: "Bring shoes" }
    const now = refreshedDraft(typed, item({ start: "2026-11-12T16:00", end: "2026-11-12T17:00", title: "Gym with Sam", notes: "From the phone" }))
    expect(now).toMatchObject({ start: "2026-11-12T16:00", end: "2026-11-12T17:00", title: "Gym with Sam", notes: "Bring shoes" })
    expect(changedOf(now)).toEqual({ notes: "Bring shoes" })
  })

  it("keeps the time you gave it, both ends", () => {
    const moved = { ...open(), end: "2026-11-12T18:00" }
    const now = refreshedDraft(moved, item({ start: "2026-11-12T16:00", end: "2026-11-12T17:00" }))
    expect([now.start, now.end]).toEqual(["2026-11-12T14:00", "2026-11-12T18:00"])
    expect(changedOf(now)).toEqual({ start: "2026-11-12T14:00", end: "2026-11-12T18:00" })
  })

  it("goes to all day and back with it", () => {
    expect(refreshedDraft(open(), item({ start: "2026-11-12T00:00", end: "2026-11-13T00:00" }))).toMatchObject({ allDay: true, end: "2026-11-13T00:00" })
  })

  it("is the same draft when nothing changed, so nothing is drawn again, and still the one opened", () => {
    const draft = open()
    expect(refreshedDraft(draft, item())).toBe(draft)
    expect(refreshedDraft(draft, item({ title: "Swim" })).opened).toBe(draft.opened)
  })
})

describe("each opening is its own", () => {
  it("the same event opened twice, and two new ones, are told apart", () => {
    expect(open().opened).not.toBe(open().opened)
    expect(draftAt("2026-11-12T14:00").opened).not.toBe(draftAt("2026-11-12T14:00").opened)
  })
})

describe("its end typed", () => {
  const end = (start: string, was: string, time: string) => withEnd({ ...open(), start, end: was }, time).end
  it("stays on its last day for one of a day or more (a trip to Sunday 2pm, ended 3pm, had ended on Saturday)", () => {
    expect(end("2026-11-06T17:00", "2026-11-08T14:00", "15:00")).toBe("2026-11-08T15:00")
    expect(end("2026-11-06T17:00", "2026-11-07T18:00", "16:00")).toBe("2026-11-07T16:00")
  })

  it("is the next such time after the start for a shorter one, past midnight or back from it", () => {
    expect(end("2026-11-06T17:00", "2026-11-06T18:00", "19:30")).toBe("2026-11-06T19:30")
    expect(end("2026-11-06T23:00", "2026-11-06T23:30", "01:00")).toBe("2026-11-07T01:00")
    expect(end("2026-11-06T23:00", "2026-11-07T01:00", "23:30")).toBe("2026-11-06T23:30")
    expect(end("2026-11-06T17:00", "2026-11-06T18:00", "17:00")).toBe("2026-11-07T17:00")
  })
})

describe("all day, switched on and off again", () => {
  it("has its own time back, on the day it's on now", () => {
    const on = { ...open({ start: "2026-11-12T14:00", end: "2026-11-12T16:00" }), ...withAllDay(open({ start: "2026-11-12T14:00", end: "2026-11-12T16:00" }), true) }
    expect(on).toMatchObject({ allDay: true, start: "2026-11-12T00:00", end: "2026-11-13T00:00" })
    expect(withAllDay(on, false)).toMatchObject({ allDay: false, start: "2026-11-12T14:00", end: "2026-11-12T16:00" })
    const later = { ...on, start: "2026-11-14T00:00", end: "2026-11-15T00:00" }
    expect(withAllDay(later, false)).toMatchObject({ start: "2026-11-14T14:00", end: "2026-11-14T16:00" })
  })

  it("is nine to ten for one that never had a time", () => {
    expect(withAllDay(open({ start: "2026-11-12T00:00", end: "2026-11-13T00:00" }), false)).toMatchObject({ allDay: false, start: "2026-11-12T09:00", end: "2026-11-12T10:00" })
  })
})

// 24 Dec, the audit: a weekend away, Friday 5pm to Sunday 2pm, became its Friday alone; and an all-day one of several
// days, looked at with times, too. The phone's says the same (iPhone/Tests/main.swift).
describe("all day, for an event of several days", () => {
  const trip = { ...open(), start: "2026-11-06T17:00", end: "2026-11-08T14:00" }
  const both = (d: { start?: string; end?: string }) => [d.start, d.end]
  it("covers every day it's on, and comes back to its times", () => {
    const on = { ...trip, ...withAllDay(trip, true) }
    expect(both(on)).toEqual(["2026-11-06T00:00", "2026-11-09T00:00"])
    expect(both(withAllDay(on, false))).toEqual([trip.start, trip.end])
  })

  it("isn't the day after one that ends at midnight, nor two days for an evening's", () => {
    expect(both(withAllDay({ ...trip, end: "2026-11-08T00:00" }, true))).toEqual(["2026-11-06T00:00", "2026-11-08T00:00"])
    expect(both(withAllDay({ ...trip, end: "2026-11-07T01:30" }, true))).toEqual(["2026-11-06T00:00", "2026-11-07T00:00"])
  })

  it("that never had a time runs from nine on its first day to ten on its last", () => {
    const holiday = { ...open(), allDay: true, start: "2026-11-06T00:00", end: "2026-11-09T00:00" }
    expect(both(withAllDay(holiday, false))).toEqual(["2026-11-06T09:00", "2026-11-08T10:00"])
  })
})

describe("its times in words", () => {
  it("name the day it ends when that's a day or more on", () => {
    expect(saidTimes({ start: "2026-11-06T17:00", end: "2026-11-08T14:00", allDay: false })).toBe("Fri 6, 5pm–Sun 8, 2pm · 45 h")
    expect(saidTimes({ start: "2026-11-06T23:00", end: "2026-11-07T01:30", allDay: false })).toBe("Fri 6, 11pm–1:30am · 2 h 30 min")
    expect(saidTimes({ start: "2026-11-06T00:00", end: "2026-11-09T00:00", allDay: true })).toBe("Fri 6 to Sun 8, all day")
  })
})

describe("a tried event saved again (a weekly one changed once was then tried, and kept, as a single one)", () => {
  const input = { title: "Yoga", when: "fixed", start: "2026-11-11T10:00", end: "2026-11-11T11:00", calendar: "home", every: "rrule:FREQ=WEEKLY;BYDAY=WE", alert_min: 30, color: "green", notes: "Mat" }
  // opened from the calendar's stand-in, which knows only its title and times
  const draft = draftOf({ id: -1, title: "Yoga", start: input.start, end: input.end, color: null, notes: "" } as never)
  it("keeps its repeat, its calendar, and what the drawer didn't know", () => {
    expect(restaged(input, { ...draft, title: "Hot yoga" })).toMatchObject({ ...input, title: "Hot yoga" })
  })

  it("moves its repeat with its day", () => {
    expect(restaged(input, { ...draft, start: "2026-11-12T10:00", end: "2026-11-12T11:00" })).toMatchObject({ start: "2026-11-12T10:00", every: "rrule:FREQ=WEEKLY;BYDAY=TH" })
  })

  it("is said in fields once it was tried in words", () => {
    expect(restaged({ text: "yoga wed 10am" }, { ...draft, title: "Hot yoga" })).toEqual({ title: "Hot yoga", when: "fixed", start: input.start, end: input.end, color: null, notes: "", location: null })
  })
})

describe("what's set aside when the to-do list takes its place", () => {
  it("is one with something typed or changed, not one only looked at", () => {
    expect(unsaved(open())).toBe(false)
    expect(unsaved({ ...open(), notes: "x" })).toBe(true)
    expect(unsaved({ ...open(), every: "rrule:FREQ=DAILY" })).toBe(true)
    expect(unsaved(draftAt("2026-11-12T14:00"))).toBe(false)
    expect(unsaved({ ...draftAt("2026-11-12T14:00"), title: "Dentist" })).toBe(true)
  })
})
