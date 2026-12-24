// @vitest-environment happy-dom
// An estimate nudged in What if is only tried: Friday's own never changes, and after 8 seconds the card gave up waiting
// for it and went back to the old length, so the next tap counted from there (24 Dec, the audit: +30m, then +15m, tried
// 15 minutes more, not 45).
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { whatIf } from "@/whatif/store"
import { EstimateNudge } from "./EstimateNudge"

beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }))
afterEach(() => {
  cleanup()
  whatIf.stop()
  whatIf.here(false)
  vi.useRealTimers()
  vi.restoreAllMocks()
})
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const said = () => screen.getByTestId("estimate-text").textContent
const tap = (name: string) => act(async () => void fireEvent.click(screen.getByRole("button", { name })))

it("the length tried stays, and the next tap adds to it", async () => {
  const item = { id: 5, title: "Essay", amount: "fixed", duration_min: 60, done_min: 0 }
  const { asked } = onePage("2026-12-23", <EstimateNudge itemId={5} />, { item: { item }, areas: [], settings: {}, "*": {} })
  await screen.findByTestId("estimate-text")
  act(() => (whatIf.start(), whatIf.here(true)))
  await tap("30 minutes more")
  await wait(1000) // tried
  await wait(10_000)
  expect(said()).toContain("1h 30m expected")
  await tap("15 minutes more")
  await wait(1000)
  expect(whatIf.get().changes.map((c) => c.input)).toEqual([{ id: 5, duration_min: 90 }, { id: 5, duration_min: 105 }])
  expect(asked.some((a) => a.name === "edit")).toBe(false)
  act(() => whatIf.stop()) // discarded: Friday's own again
  await wait(10)
  expect(said()).toContain("1h expected")
})
