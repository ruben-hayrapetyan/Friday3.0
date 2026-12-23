import { describe, expect, it } from "vitest"
import { sameMealDays } from "./shapes"

// 23 Dec, the audit: "5 of 4 days recorded", a full meter, and nothing learned: any day with any meal counted, while a
// meal is learned from days of that meal, weekdays and weekends apart (learn/meals.py)
const day = (date: string, ...kinds: string[]) => ({ date, meals: kinds.map((kind) => ({ kind, skipped: kind === "breakfast" })) })
describe("days toward learning a meal", () => {
  it("are of one meal, weekdays and weekends apart", () => {
    // Monday, Tuesday, Wednesday lunch; Thursday, Friday dinner; Saturday lunch
    const days = [day("2026-10-19", "lunch"), day("2026-10-20", "lunch"), day("2026-10-21", "lunch"), day("2026-10-22", "dinner"), day("2026-10-23", "dinner"), day("2026-10-24", "lunch")]
    expect(sameMealDays(days)).toBe(3)
  })
  it("a day counts once however often it was eaten, and a skipped one counts", () => {
    expect(sameMealDays([day("2026-10-19", "dinner", "dinner"), day("2026-10-20", "breakfast"), day("2026-10-21", "breakfast")])).toBe(2)
  })
  it("weekends of their own", () => {
    expect(sameMealDays([day("2026-10-24", "lunch"), day("2026-10-25", "lunch"), day("2026-10-26", "lunch")])).toBe(2)
  })
  it("none is none", () => {
    expect(sameMealDays([])).toBe(0)
    expect(sameMealDays([{ date: "2026-10-19" }])).toBe(0)
  })
})
