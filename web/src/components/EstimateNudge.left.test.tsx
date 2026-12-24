// @vitest-environment happy-dom
// What's left beside the estimate while you work (24 Dec, change 7): past a guess of Friday's there's still some left,
// as the plan says; past a length you typed it's over, as ever.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { EstimateNudge } from "./EstimateNudge"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const item = { id: 5, title: "Essay", status: "todo", amount: "fixed", duration_min: 60, done_min: 0, remaining_min: 60, length_by: "friday", left_after: [60, 48, 38, 31, 27, 25, 24, 25] }
const said = async (more: object, runningMin: number) => {
  onePage("2026-12-24", <EstimateNudge itemId={5} runningMin={runningMin} />, { item: { item: { ...item, ...more } }, areas: [], settings: {}, "*": {} })
  const words = (await screen.findByTestId("estimate-text")).textContent
  cleanup()
  return words
}

it("Friday's length grows with the work, and is never over", async () => {
  expect(await said({}, 0)).toBe("1h expected · 1h left")
  expect(await said({}, 90)).toBe("2h expected · about 30m left")
})

it("yours is over once it's past", async () => {
  expect(await said({ length_by: "you", left_after: null }, 90)).toBe("1h expected · 30m over")
  expect(await said({ length_by: "you", left_after: null }, 60)).toBe("1h expected · none left")
})
