import { describe, expect, it } from "vitest"
import { along, usual, usualNights } from "./Sleep"

describe("a night on the timeline", () => {
  it("runs from 8pm to the next 1pm", () => {
    expect(along("2026-10-24", "2026-10-24T20:00")).toBe(0)
    expect(along("2026-10-24", "2026-10-25T13:00")).toBe(100)
    expect(Math.round(along("2026-10-24", "2026-10-25T04:30"))).toBe(50)
    expect(along("2026-10-24", "2026-10-24T18:00")).toBe(0) // clamped
  })

  it("takes the usual bedtime across midnight, and the usual wake time", () => {
    expect(usual(["2026-10-24T23:00", "2026-10-26T01:00", "2026-10-26T00:10"], true)).toBe("00:15")
    expect(usual(["2026-10-25T08:10", "2026-10-26T07:50", "2026-10-27T09:00"], false)).toBe("08:15")
    expect(usual([], false)).toBeNull()
  })
})

// 30 Nov, a tester: the sleep figures matched no way of counting the nights shown, breaks in or out
describe("what's usual is read from the nights that count", () => {
  it("leaves out the nights of a break that doesn't count them, keeping the rest in order", () => {
    const nights = [{ date: "2026-10-16", left_out: true }, { date: "2026-10-09", left_out: false }, { date: "2026-10-08" }]
    expect(usualNights(nights).map((n) => n.date)).toEqual(["2026-10-09", "2026-10-08"])
  })
})
