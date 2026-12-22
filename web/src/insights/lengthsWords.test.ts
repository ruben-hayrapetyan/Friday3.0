import { describe, expect, it } from "vitest"
import { soFarWords, switchWords } from "./lengthsWords"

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

  it("the switch says what a new length comes from", () => {
    expect(switchWords(true, { in_use: true, n: 14 })).toBe("From the 14 finished things you timed, those most like it first.")
    expect(switchWords(true, { in_use: true, n: 1 })).toBe("From the 1 finished thing you timed, those most like it first.")
    expect(switchWords(true, null)).toBe("Each kind’s usual length until you've timed something.")
    expect(switchWords(false, { in_use: false, n: 14 })).toBe("Off: each kind’s usual length.")
  })
})
