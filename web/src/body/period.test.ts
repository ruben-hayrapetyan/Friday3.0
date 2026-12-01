import { describe, expect, it } from "vitest"
import { lastWeeks } from "./period"

describe("lastWeeks", () => {
  it("says the period picked, as the picker does", () => {
    expect(lastWeeks(2)).toBe("The last 2 weeks")
    expect(lastWeeks(4)).toBe("The last 4 weeks")
    expect(lastWeeks(12)).toBe("The last 12 weeks")
  })
  it("one week is a week", () => {
    expect(lastWeeks(1)).toBe("The last week")
  })
  it("never spells a number another place writes in figures", () => {
    for (let w = 1; w <= 52; w++) expect(lastWeeks(w)).not.toMatch(/\b(two|four|twelve)\b/)
  })
})
