// Settings → Schedule's pickers: the half-hours offered, with a time saved off them shown among them; and the number
// boxes, saved only when they read as a number in range.
import { describe, expect, it } from "vitest"
import { heldNumber } from "./Held"
import { marginChoices, timesWith } from "./Schedule"

describe("the day's start and bedtime", () => {
  it("offers the half-hours, and a time saved between them in its place", () => {
    expect(timesWith(5, 11, "07:00")).toHaveLength(13)
    expect(timesWith(5, 11, "07:15").slice(4, 7)).toEqual(["07:00", "07:15", "07:30"])
    // past midnight sorts after the evening
    expect(timesWith(21, 26, "02:30").slice(-2)).toEqual(["02:00", "02:30"])
    expect(timesWith(21, 26, "20:45")[0]).toBe("20:45")
  })
})

describe("a number box", () => {
  it("saves only a number in range: empty is not 0", () => {
    expect(heldNumber("", 0, 16)).toBeNull()
    expect(heldNumber("  ", 0, 16)).toBeNull()
    expect(heldNumber("108", 0, 16)).toBeNull()
    expect(heldNumber("8", 0, 16)).toBe(8)
    expect(heldNumber("0", 0, 16)).toBe(0)
    expect(heldNumber("6.5", 0, 16)).toBe(6.5)
  })
})

// 24 Dec, the audit: By day sets any quarter hour up to four, and "Past bedtime" then marked none of its choices
describe("how far past bedtime", () => {
  it("offers its four, and the one saved among them, 0 as None", () => {
    expect(marginChoices(45).map((o) => o.value)).toEqual([30, 45, 60, 90])
    expect(marginChoices(0)[0]).toEqual({ value: 0, label: "None" })
    expect(marginChoices(75).map((o) => o.value)).toEqual([30, 45, 60, 75, 90])
    expect(marginChoices(120).at(-1)!.value).toBe(120)
  })
})
