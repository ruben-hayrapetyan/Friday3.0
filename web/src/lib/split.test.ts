// @vitest-environment happy-dom
// A split's place is kept per split (20 Dec, the user: the line between a break day's hours and its list "should be a
// slider that saves position ... and the position of that slider shouldn't affect other sliders' positions wether it
// is activly being shown or not").
import { afterEach, describe, expect, it } from "vitest"
import { laneWidth, loadSplit, saveSplit, type SplitSpec } from "./split"

const DAY: SplitSpec = { key: "break-lane-day", fallback: 0.42, min: 240, maxShare: 0.6 }
const OTHER: SplitSpec = { key: "some-other-split", fallback: 0.3, min: 200, maxShare: 0.5 }

afterEach(() => localStorage.clear())

describe("a split", () => {
  it("starts where it's meant to, and where it was left after that", () => {
    expect(loadSplit(DAY)).toBe(0.42)
    saveSplit(DAY, 0.55)
    expect(loadSplit(DAY)).toBe(0.55)
  })

  it("is its own: moving one moves no other, shown or not, nor the to-do drawer's width", () => {
    localStorage.setItem("friday-drawer-width", "400")
    saveSplit(OTHER, 0.45)
    saveSplit(DAY, 0.5)
    expect([loadSplit(DAY), loadSplit(OTHER), localStorage.getItem("friday-drawer-width")]).toEqual([0.5, 0.45, "400"])
  })

  it("keeps a place that makes sense: something saved wrong is the start again", () => {
    for (const bad of ["", "abc", "-1", "0", "1.5", "NaN"]) {
      localStorage.setItem(`friday-split-${DAY.key}`, bad)
      expect(loadSplit(DAY)).toBe(0.42)
    }
  })

  it("never leaves the list under its least width, nor the hours under their share", () => {
    expect(laneWidth(DAY, 0.42, 1000)).toBe(420)
    expect(laneWidth(DAY, 0.1, 1000)).toBe(240) // the list's least
    expect(laneWidth(DAY, 0.9, 1000)).toBe(600) // the hours keep 40%
    expect(laneWidth(DAY, 0.42, 300)).toBe(180) // too narrow for both: the hours keep theirs
  })
})
