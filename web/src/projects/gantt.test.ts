import { describe, expect, it } from "vitest"
import { ahead, dueAt, finishWords, frame, place } from "./gantt"

describe("the timeline's frame", () => {
  it("runs from today through the due date, showing 7am to 11pm", () => {
    expect(frame("2026-10-24", "2026-10-31T23:59", [])).toEqual({ first: "2026-10-24", days: 8, from: 420, to: 1380 })
  })

  it("is at least three days, and takes in a session past the due date", () => {
    expect(frame("2026-10-24", null, []).days).toBe(3)
    expect(frame("2026-10-24", "2026-10-25", [{ start: "2026-10-28T14:00", end: "2026-10-28T15:00" }]).days).toBe(5)
  })

  it("widens the hours to a session outside them, to the whole night when one crosses midnight", () => {
    expect(frame("2026-10-24", null, [{ start: "2026-10-25T06:30", end: "2026-10-25T08:00" }])).toMatchObject({ from: 360, to: 1380 })
    expect(frame("2026-10-24", null, [{ start: "2026-10-25T23:00", end: "2026-10-26T00:00" }])).toMatchObject({ days: 3, to: 1440 })
  })
})

describe("place", () => {
  const f = frame("2026-10-24", "2026-10-25", []) // three days, 7am to 11pm
  it("puts a time in its day's column, proportionally through the hours shown", () => {
    expect(place(f, "2026-10-24T07:00")).toBe(0)
    expect(place(f, "2026-10-25T15:00")).toBeCloseTo(1.5 / 3)
    expect(place(f, "2026-10-26T23:00")).toBe(1)
  })

  it("puts the folded night at the edge of its day, and clamps outside the frame", () => {
    expect(place(f, "2026-10-25T03:00")).toBeCloseTo(1 / 3)
    expect(place(f, "2026-10-25T23:59")).toBeCloseTo(2 / 3)
    expect(place(f, "2026-10-20T12:00")).toBe(0)
    expect(place(f, "2026-11-20T12:00")).toBe(1)
  })
})

describe("ahead", () => {
  it("says one day, not one days", () => {
    expect([ahead(20), ahead(60), ahead(300), ahead(1500), ahead(4000)]).toEqual(["under an hour", "1 hour", "5 hours", "1 day", "3 days"])
  })
})

describe("dueAt", () => {
  it("reads a bare due date as the end of that day", () => {
    expect([dueAt("2026-10-31"), dueAt("2026-10-31T17:00")]).toEqual(["2026-10-31T23:59", "2026-10-31T17:00"])
  })
})

// 23 Dec, the audit: work past the plan's detailed days has only the day it ends, read as that day's midnight, so a
// finish on Sunday for a due on Monday 11:59pm was "2 days before it's due".
describe("how long before its due a project finishes", () => {
  it("counts a finish that's only a day from that day's end", () => {
    expect(finishWords("2026-10-25", "2026-10-26T23:59")).toBe("1 day before it's due")
    expect(finishWords("2026-10-25", "2026-10-26T17:00")).toBe("17 hours before it's due")
    expect(finishWords("2026-10-20", "2026-10-26T23:59")).toBe("6 days before it's due")
  })
  it("on the due's own day is the day it's due, whatever the due's time; a day after is after", () => {
    expect(finishWords("2026-10-26", "2026-10-26T23:59")).toBe("the day it's due")
    expect(finishWords("2026-10-26", "2026-10-26T17:00")).toBe("the day it's due")
    expect(finishWords("2026-10-27", "2026-10-26T17:00")).toBe("after it's due")
  })
  it("a finish with a time is measured from it", () => {
    expect(finishWords("2026-10-26T14:00", "2026-10-26T17:00")).toBe("3 hours before it's due")
    expect(finishWords("2026-10-26T18:30", "2026-10-26T17:00")).toBe("after it's due")
    expect(finishWords("2026-10-26T17:00", "2026-10-26T17:00")).toBe("the day it's due")
  })
})
