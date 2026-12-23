// @vitest-environment happy-dom
// "X is planned after it's due", of a soft due, leads to the to-do (23 Dec, the audit: it opened what gives, which is
// worked out for hard deadlines only and said "Everything fits. Nothing is going late.").
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import { useLocation } from "react-router"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { followServer } from "@/hooks/useClock"
import { setDayStart } from "@/lib/dayStart"
import { addDays } from "@/lib/time"
import { onePage } from "@/test/onePage"
import { PlanPage } from "./PlanPage"

const TODAY = "2026-12-22" // a Tuesday; it's 3pm

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
  followServer(`${TODAY}T15:00`)
  setDayStart("04:00")
  window.innerWidth = 1600
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const slips = (...titles: string[]) => titles.map((title, i) => ({ item_id: i + 7, title, due: `${TODAY}T09:00`, hours: 22, planned: true, waits_for: null }))
const Where = () => {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

async function open(status: Partial<Schemas["StatusOut"]>) {
  const days = ({ params }: { params: URLSearchParams }) => ({
    now: `${TODAY}T15:00`, today: TODAY, axis_start_min: 450, axis_end_min: 1425, dues: [],
    days: Array.from({ length: Number(params.get("days")) }, (_, i) => addDays(params.get("start") as string, i)).map((date) => ({ date, cap_hours: 4, pace: null, bedtime: `${date}T23:30`, core: `${date}T23:45`, wake: `${addDays(date, 1)}T07:00` })),
  })
  const page = onePage(TODAY, <><PlanPage /><Where /></>, {
    status: { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1, decisions: [], late_items: [], slipping: [], problems: [], ...status },
    calendar: days, plan: { plan_id: 1, blocks: [], fixed: [], sessions: [], day_hours: {} }, settings: {}, meals: { on: false }, items: [],
  })
  act(() => page.shell().setPlace({ view: 7, first: null }))
  await act(() => new Promise((r) => setTimeout(r, 40)))
  fireEvent.click(document.querySelector('[data-tour="attention"]') as HTMLElement)
  return page
}
const where = () => screen.getByTestId("where").textContent

it("one opens that to-do", async () => {
  const page = await open({ slipping: slips("Reading response") as never })
  expect(screen.getAllByText("Reading response is planned after it's due").length).toBeGreaterThan(0)
  fireEvent.click(screen.getByRole("button", { name: "Open it" }))
  expect([where(), page.shell().dialog]).toEqual(["/todo?item=7", null])
})

it("several open the list of them", async () => {
  const page = await open({ slipping: slips("Reading response", "Laundry") as never })
  fireEvent.click(screen.getByRole("button", { name: "See them" }))
  expect([where(), page.shell().dialog]).toEqual(["/todo", null])
})

it("late work still opens what gives", async () => {
  const page = await open({ late_items: [{ item_id: 9, title: "Lab report", due: `${TODAY}T12:00`, hours: 9, waits_for: null }] as never })
  fireEvent.click(screen.getByRole("button", { name: "See options" }))
  expect(page.shell().dialog).toBe("triage")
})
