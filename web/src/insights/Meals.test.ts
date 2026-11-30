import { describe, expect, it } from "vitest"
import { mealAlong, skipSaid } from "./Meals"

describe("a day of meals on the timeline", () => {
  it("runs from 6am to 2am the next day", () => {
    expect(mealAlong("2026-10-24", "2026-10-24T06:00")).toBe(0)
    expect(mealAlong("2026-10-24", "2026-10-25T02:00")).toBe(100)
    expect(mealAlong("2026-10-24", "2026-10-24T16:00")).toBe(50)
    expect(mealAlong("2026-10-24", "2026-10-24T05:00")).toBe(0) // clamped
  })

  // 30 Nov, a tester: "skipped 88% of days" matched no counting of the days shown
  it("says how often a meal is skipped as a count that can be checked", () => {
    expect(skipSaid(null)).toBe("")
    expect(skipSaid(0, 12, "weekdays")).toBe("never skipped")
    expect(skipSaid(0.88, 17, "weekdays")).toBe("skipped on 15 of 17 weekdays")
    expect(skipSaid(0.25, 8, "weekends")).toBe("skipped on 2 of 8 weekends")
    expect(skipSaid(1, 9, "weekdays")).toBe("skipped on all 9 weekdays")
  })

  it("for any share of any days, the count is the share of those days", () => {
    for (let days = 1; days <= 40; days++)
      for (let skipped = 0; skipped <= days; skipped++) {
        const share = Math.round((skipped / days) * 100) / 100 // as the server rounds it
        const said = skipSaid(share, days, "weekdays")
        if (skipped === 0) expect(said).toBe("never skipped")
        else if (skipped === days) expect(said).toBe(`skipped on all ${days} weekdays`)
        else expect(said).toBe(`skipped on ${skipped} of ${days} weekdays`)
      }
  })
})
