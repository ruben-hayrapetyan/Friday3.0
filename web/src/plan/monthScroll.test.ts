// The month as one long scroll of weeks (22 Dec, the user: "the scrolling on the months, on the friday app is really
// bad"): which weeks there are, which month a place in them is, and where a glide stands, frame by frame.
import { describe, expect, it } from "vitest"
import { addDays } from "@/lib/time"
import { glideAt, monthOfWeek, monthsApart, near, weekAt, weeksAround, weekStart } from "./monthScroll"

describe("the weeks", () => {
  it("run on without a gap for years either way, each starting on your first weekday", () => {
    for (const offset of [0, 5, 6]) {
      const weeks = weeksAround("2026-12-01", offset)
      expect(weeks.length).toBeGreaterThan(500)
      for (let i = 1; i < weeks.length; i++) expect(weeks[i]).toBe(addDays(weeks[i - 1], 7))
      expect((new Date(`${weeks[0]}T00:00Z`).getUTCDay() + 6) % 7).toBe(offset)
      expect(weeks).toContain(weekStart("2026-12-01", offset))
      expect(weeks[0] < "2022-01-01" && weeks[weeks.length - 1] > "2031-11-01").toBe(true)
    }
  })

  it("each belongs to one month: the week holding a month's 1st is that month's first", () => {
    for (let m = 0; m < 48; m++) {
      const month = new Date(Date.UTC(2025, m, 1)).toISOString().slice(0, 10)
      for (const offset of [0, 6]) {
        const first = weekStart(month, offset)
        expect(monthOfWeek(first)).toBe(month)
        expect(monthOfWeek(addDays(first, -7))).not.toBe(month)
        // and all of its weeks are among the 42 days read for it
        for (let w = 0; w < 6; w++) if (monthOfWeek(addDays(first, 7 * w)) === month) expect(w).toBeLessThan(6)
        expect(monthOfWeek(addDays(first, 42))).not.toBe(month)
      }
    }
  })

  it("the months filled in: the one shown, the one before and the two after", () => {
    expect(near("2026-12-01")).toEqual(["2026-11-01", "2026-12-01", "2027-01-01", "2027-02-01"])
    expect(monthsApart("2026-12-01", "2027-02-01")).toBe(2)
    expect(monthsApart("2026-12-01", "2025-11-01")).toBe(-13)
  })
})

describe("the week at a height", () => {
  it("is the last one starting at or above it, whatever each one's height", () => {
    const tops = [0, 132, 300, 432, 610]
    const at = (y: number) => weekAt((i) => tops[i], tops.length, y)
    expect([at(-50), at(0), at(131), at(132), at(299.9), at(431), at(500), at(9999)]).toEqual([0, 0, 0, 1, 1, 2, 3, 4])
  })
})

describe("a glide", () => {
  it("starts where the page is, ends exactly on the month, and never passes it", () => {
    expect(glideAt(1000, 600, 0)).toBe(400)
    expect(glideAt(1000, 600, 1)).toBe(1000)
    let last = -Infinity
    for (let k = 0; k <= 1; k += 0.05) {
      const y = glideAt(1000, 600, k)
      expect(y >= last && y <= 1000).toBe(true)
      last = y
    }
  })

  it("lands on the month even when the weeks above it grow on the way", () => {
    // its place is read again each frame: the month moved down 80px as the weeks above filled in
    expect(glideAt(1080, 600, 1)).toBe(1080)
    expect(glideAt(1080, 600, 0.5) - glideAt(1000, 600, 0.5)).toBeCloseTo(80)
  })
})
