// The due label beside its diamond (30 Nov, the user's screenshot: "Exam Sun 13" began on the diamond's corner).
import { describe, expect, it } from "vitest"
import { FLAG_CLEAR, flagAt } from "./Deadlines"

const DIAMOND = 5 * Math.SQRT2 + 2 // half its turned width, and its ring

describe("the due label is clear of its diamond", () => {
  it("starts past the diamond, ring and a gap", () => {
    expect(FLAG_CLEAR).toBeGreaterThan(DIAMOND + 2)
    expect(flagAt(40)).toEqual({ left: `calc(40% + ${FLAG_CLEAR}px)` })
  })

  it("near the end, ends before the diamond rather than at the edge over it", () => {
    expect(flagAt(95)).toEqual({ right: `calc(5% + ${FLAG_CLEAR}px)` })
  })

  it("for any day on the timeline, sits on one side of the diamond, never on it", () => {
    for (let pct = 0; pct <= 100; pct += 0.5) {
      const at = flagAt(pct)
      const offset = Number(("left" in at ? at.left : at.right).match(/\+ (\d+)px/)?.[1])
      expect(offset, `${pct}%`).toBeGreaterThan(DIAMOND)
      expect("left" in at ? at.left.startsWith(`calc(${pct}%`) : at.right.startsWith(`calc(${100 - pct}%`)).toBe(true)
    }
  })
})
