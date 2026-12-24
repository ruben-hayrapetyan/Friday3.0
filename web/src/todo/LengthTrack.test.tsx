// @vitest-environment happy-dom
// The track under a to-do's estimate (24 Dec, change 7): Friday's range as a bar, the length as a mark, each twice as
// long as far on as the last (a log scale), so half an hour's doubt shows on a short one.
import { cleanup, render } from "@testing-library/react"
import { afterEach, expect, it } from "vitest"
import { LengthTrack } from "./LengthTrack"

afterEach(cleanup)
const drawn = (low: number, mark: number, high: number) => {
  const { container } = render(<LengthTrack low={low} mark={mark} high={high} />)
  const [bar, at] = [...container.querySelectorAll<HTMLElement>("[data-track] > *")].map((e) => e.style)
  cleanup()
  return { from: parseFloat(bar.left), wide: parseFloat(bar.width), at: parseFloat(at.left) }
}

it("30 minutes to 10 hours, evenly by how many times as long", () => {
  const { from, wide, at } = drawn(60, 120, 240)
  expect(at - from).toBeCloseTo(from + wide - at)
  expect(drawn(30, 60, 600)).toMatchObject({ from: 0, wide: 100 })
})

it("wider for what doesn't fit, and never off it", () => {
  for (const [low, mark, high] of [[15, 15, 30], [300, 1200, 2400], [180, 15, 315], [15, 15, 15]]) {
    const { from, wide, at } = drawn(low, mark, high)
    for (const n of [from, from + wide, at]) expect(n).toBeGreaterThanOrEqual(0), expect(n).toBeLessThanOrEqual(100.001)
    expect(wide).toBeGreaterThanOrEqual(1)
  }
})
