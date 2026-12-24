// @vitest-environment happy-dom
// "Lighten that week" stays on the week it was opened for (24 Dec, the audit; the calendar's "Lighten that day" is in
// plan/PlanPage.test.tsx): a replan that let the week fit took the window away, and it opened by itself for the next.
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react"
import { useEffect } from "react"
import { useNavigate } from "react-router"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { InsightsPage } from "./InsightsPage"

const TODAY = "2026-12-22"
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})
function Trends() {
  const go = useNavigate()
  useEffect(() => void go("/insights?tab=trends"), [go])
  return <InsightsPage />
}
const insights = { done: 3, weeks: 4, hours: 10, estimate_ratio: null, timed: 0, by_kind: [], heat: [], best_hours: null }
const week = (start: string, hours: number) => ({ start, hours, capacity: 20, due: [], forecast: false })

it("stays on that week until it's closed, whatever the plan says meanwhile", async () => {
  const option = { action: "Move Essay", hours_moved: 2, steps: [{ command: "edit", input: { id: 5 } }] }
  let weeks = [week("2026-12-21", 18), week("2026-12-28", 25)]
  const page = onePage(TODAY, <Trends />, { insights, load: () => weeks, status: { ready: true, late_items: [] }, lighten: { options: [option] }, settings: {} })
  const settle = () => act(() => new Promise((r) => setTimeout(r, 40)))
  const replanned = async (next: typeof weeks) => {
    weeks = next
    await act(() => page.client.invalidateQueries({ queryKey: ["load"] }))
    await settle()
  }
  await settle()
  fireEvent.click(await screen.findByRole("button", { name: "Lighten that week" }))
  const dialog = await screen.findByRole("dialog")
  const label = dialog.getAttribute("aria-label")
  for (const next of [[week("2026-12-21", 30), week("2026-12-28", 25)], [week("2026-12-21", 18), week("2026-12-28", 18)]]) {
    await replanned(next)
    expect(screen.getAllByRole("dialog")).toEqual([dialog])
    expect(dialog.getAttribute("aria-label")).toBe(label)
    expect(dialog.textContent).toContain("25 h planned, 5 h past your usual 20 h")
  }
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }))
  await replanned([week("2026-12-21", 30), week("2026-12-28", 18)])
  expect(screen.getByRole("button", { name: "Lighten that week" })).toBeTruthy()
  expect(screen.queryByRole("dialog"), "nor by itself after").toBeNull()
})
