// @vitest-environment happy-dom
// The sidebar agenda's Today is the calendar's date, turning at midnight (15 Nov: "Split at midnight"), as the
// calendar's columns are: at 12:30am on the 15th it shows the 15th, though the planning day is still the 14th. No
// server here: what it asks for is what's checked.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter, useLocation } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { LookProvider } from "@/theme/LookProvider"
import { DayAgenda } from "./DayAgenda"
import { ShellProvider } from "./ShellContext"

let asked: string[] = []
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 10, 15, 0, 30))
  asked = []
  vi.spyOn(globalThis, "fetch").mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
    asked.push(`${String(input)} ${String(init?.body ?? "")}`)
    return new Promise(() => {})
  })
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe("the agenda's Today", () => {
  it("is the calendar's date at 12:30am, not the planning day still running", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <LookProvider>
            <ShellProvider today="2026-11-14">
              <DayAgenda />
            </ShellProvider>
          </LookProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.getByText("Today")).toBeTruthy()
    const plans = asked.filter((a) => a.includes("plan"))
    expect(plans.some((a) => a.includes("2026-11-15T00"))).toBe(true)
    expect(plans.some((a) => a.includes("2026-11-14T00"))).toBe(false)
  })
})

// 24 Dec, the audit: a meal eaten was listed at the time it was planned, beside a calendar that has it when you ate it
describe("a meal on the day's list", () => {
  const DAY = "2026-11-15"
  const lunch = (more: object = {}) => ({ key: `T5@${DAY}T11:30`, item_id: 5, title: "Lunch", start: `${DAY}T11:30`, end: `${DAY}T12:00`, state: "done", cost: {}, ...more })
  const eaten = (id: number, start: string, end: string | null, more: object = {}) => ({ id, kind: "lunch", start: `${DAY}T${start}`, end: end && `${DAY}T${end}`, item_id: 5, nth: 1, skipped: false, ...more })
  const plan = { plan_id: 1, blocks: [lunch(), { ...lunch(), key: `T6@${DAY}T14:00`, item_id: 6, title: "Essay", start: `${DAY}T14:00`, end: `${DAY}T15:00`, state: null }], fixed: [], sessions: [], day_hours: {} }
  function open(meals: object, days: object[] = []) {
    vi.setSystemTime(new Date(2026, 10, 15, 13, 30))
    const Where = () => <output>{useLocation().pathname + useLocation().search}</output>
    return onePage(DAY, <><DayAgenda /><Where /></>, { plan, calendar: { now: `${DAY}T13:30`, today: DAY, days, dues: [] }, meals })
  }
  const rows = () => screen.getAllByRole("button").map((b) => `${b.children[0].textContent} ${b.title}`)

  it("is when you ate it, one with no routine and a second one too, and opens where it's changed", async () => {
    open({ on: true, eating: null, days: [{ date: DAY, meals: [eaten(1, "12:35", "13:05"), eaten(2, "08:10", "08:30", { kind: "breakfast", item_id: null })] }] })
    await waitFor(() => expect(rows()).toEqual(["8:10am Breakfast", "12:35pm Lunch", "2pm Essay"]))
    fireEvent.click(screen.getByTitle("Lunch"))
    expect(document.querySelector("output")?.textContent).toBe("/insights?tab=meals")
  })
  it("you haven't eaten is where it's planned", async () => {
    open({ on: true, eating: null, days: [] })
    await waitFor(() => expect(rows()).toEqual(["11:30am Lunch", "2pm Essay"]))
  })
  it("on a break day is there when you ate it, without the day's planned work", async () => {
    open({ on: true, eating: null, days: [{ date: DAY, meals: [eaten(1, "12:35", "13:05")] }] }, [{ date: DAY, cap_hours: 0, vacation: { name: "Fall break" } }])
    await waitFor(() => expect(rows()).toEqual(["12:35pm Lunch"]))
  })
})
