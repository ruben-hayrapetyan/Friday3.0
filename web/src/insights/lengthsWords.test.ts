import { describe, expect, it } from "vitest"
import { soFarWords, switchWords, timedWords } from "./lengthsWords"

describe("what Insights says of lengths from what you timed", () => {
  it("nothing timed yet: how to, and why some don't count", () => {
    expect(soFarWords(null, {})).toBe("Nothing timed yet. Use Start on a task to time it.")
    expect(soFarWords(null, { have: 0, aside: 11 })).toBe("Nothing timed yet. Use Start on a task to time it. 11 timed on a break don't count.")
    expect(soFarWords(null, { have: 0, aside: 1 })).toBe("Nothing timed yet. Use Start on a task to time it. 1 timed on a break doesn't count.")
  })

  it("from the first one timed: in use, or not since you switched it off", () => {
    expect(soFarWords({ in_use: true, n: 1 }, {})).toBe("In use from 1 finished thing you timed")
    expect(soFarWords({ in_use: false, n: 14 }, {})).toBe("Off: 14 finished things timed, not used")
  })

  // 25 Dec, looked at in a browser: "32 of 32 finished things were timed; the rest were checked off without a time"
  it("how many were timed, with a rest only when there is one", () => {
    expect(timedWords(12, 32)).toBe("12 of 32 finished things were timed; the rest were checked off without a time.")
    expect(timedWords(31, 32)).toBe("31 of 32 finished things were timed; the other was checked off without a time.")
    expect(timedWords(32, 32)).toBe("All 32 finished things were timed.")
    expect(timedWords(0, 32)).toBe("None of the 32 finished things were timed; they were checked off without a time.")
    expect(timedWords(1, 1)).toBe("The one finished thing was timed.")
    expect(timedWords(0, 1)).toBe("The one finished thing was checked off without a time.")
  })

  it("the switch says what a new length comes from", () => {
    expect(switchWords(true, { in_use: true, n: 14 })).toBe("From the 14 finished things you timed, those most like it first.")
    expect(switchWords(true, { in_use: true, n: 1 })).toBe("From the 1 finished thing you timed, those most like it first.")
    expect(switchWords(true, null)).toBe("Each kind’s usual length until you've timed something.")
    expect(switchWords(false, { in_use: false, n: 14 })).toBe("Off: each kind’s usual length.")
  })
})
