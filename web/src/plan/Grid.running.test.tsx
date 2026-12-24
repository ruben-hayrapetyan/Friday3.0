// @vitest-environment happy-dom
// 11 Dec, the user: "i'm timing laundry now and i did some chem prep, then got breakfast, then did more chem prep but
// none of that shows cuz the current timinig is overshadowwing all of that". What you're timing is laid out with what
// you timed and ate in the same hours, side by side, never drawn over them. The grid on a page with no server: the
// plan, the timer and the meals are given.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Schemas } from "@/api/client"
import { mealsKey } from "@/hooks/queries"
import { setDayStart } from "@/lib/dayStart"
import { ShellProvider } from "@/shell/ShellContext"
import { LookProvider } from "@/theme/LookProvider"
import { Grid } from "./Grid"

const DAY = "2026-12-11"
const calendar = { now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: [{ date: DAY, cap_hours: 8, pace: null, bedtime: `${DAY}T23:30`, core: `${DAY}T23:45`, wake: "2026-12-12T07:00" }], dues: [] } as unknown as Schemas["CalendarOut"]
const sitting = (start: string, end: string) => ({ key: `S60@${DAY}T${start}`, item_id: 60, title: "CHEM 2090 prep", start: `${DAY}T${start}`, end: `${DAY}T${end}`, cost: {} }) as Block
const SITTINGS = [sitting("08:30", "09:00"), sitting("09:30", "09:50")]
const BREAKFAST = { id: 1, kind: "breakfast", date: DAY, start: `${DAY}T09:00`, end: `${DAY}T09:20`, minutes: 20, skipped: false, item_id: null, nth: 1 }
const LAUNDRY = { item_id: 50, title: "Laundry", elapsed_s: 2 * 3600 } // since 8am

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 11, 10, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
  vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise(() => {}))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function open({ timer = LAUNDRY, alongside = [] as (typeof LAUNDRY)[], sessions = SITTINGS, meals = [BREAKFAST] } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  client.setQueryData(["status"], { timer, alongside, generation: 1, decisions: [], late_items: [] })
  client.setQueryData(["now"], { current_source: timer ? "timer" : null, current: timer ? { title: timer.title } : null })
  client.setQueryData(mealsKey(2), { on: true, days: [{ date: DAY, meals }], eating: null })
  const plan = { plan_id: 1, blocks: [], fixed: [], day_hours: {}, sessions } as unknown as Schemas["PlanOut"]
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <LookProvider>
          <ShellProvider today={DAY}>
            <Grid dates={[DAY]} calendar={calendar} plan={plan} marginRight={0} />
          </ShellProvider>
        </LookProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

/** Where a box sits across its day column, as fractions: from its left edge to its right. */
function across(words: string | RegExp, nth = 0): [number, number] {
  let at: HTMLElement | null = screen.getAllByText(words)[nth]
  while (at && at.style.position !== "absolute") at = at.parentElement
  if (!at) throw new Error(`no box for ${words}`)
  const share = (css: string) => {
    const percent = css.match(/calc\(([\d.]+)%/) // a lane's: calc(50% + 3px)
    const times = css.match(/calc\(100% \* ([\d.]+)/) // a block's: calc(100% * 0.5 + 3px)
    return times ? Number(times[1]) : percent ? Number(percent[1]) / 100 : Number.NaN
  }
  const left = share(at.style.left)
  return [left, left + share(at.style.width)]
}

const apart = (a: [number, number], b: [number, number]) => a[1] <= b[0] + 1e-9 || b[1] <= a[0] + 1e-9

describe("what you're timing, with what else you did meanwhile", () => {
  it("sits beside the sittings and the meal in its hours, never over them", () => {
    open()
    const laundry = across(/Laundry/)
    expect(laundry[1] - laundry[0]).toBeLessThan(1) // it shares its hours
    expect(apart(laundry, across("CHEM 2090 prep", 0))).toBe(true)
    expect(apart(laundry, across("CHEM 2090 prep", 1))).toBe(true)
    expect(apart(laundry, across("Breakfast"))).toBe(true)
  })

  it("takes the whole width when nothing else happened in its hours", () => {
    open({ sessions: [], meals: [] })
    const laundry = across(/Laundry/)
    expect(laundry[0]).toBe(0)
    expect(laundry[1]).toBe(1)
  })

  it("and two things timed at once sit beside each other and beside the rest", () => {
    open({ alongside: [{ item_id: 61, title: "Reading", elapsed_s: 45 * 60 }] }) // since 9:15
    const laundry = across(/Laundry/)
    const reading = across(/Reading/)
    expect(apart(laundry, reading)).toBe(true)
    expect(apart(reading, across("CHEM 2090 prep", 1))).toBe(true) // 9:30–9:50, in Reading's time too
    expect(apart(laundry, across("Breakfast"))).toBe(true)
  })

  it("one just started isn't drawn over the block that begins in a few minutes", () => {
    // 22 Dec, on a real Ubuntu: "Essay draft · 0:08" lay over the title of the block at the next quarter hour
    open({ timer: { ...LAUNDRY, elapsed_s: 60 }, sessions: [sitting("10:05", "11:00")], meals: [] })
    expect(apart(across(/Laundry/), across("CHEM 2090 prep"))).toBe(true)
  })

  // 25 Dec: beside a class its box showed "· 3:20:0" and nothing of what was timed
  it("beside something else its title has the first line to itself, and its time the next", () => {
    open()
    const [title, time] = [...(document.querySelector("[data-timer-lane]")?.children ?? [])]
    expect([title.textContent, time.textContent]).toEqual(["● Laundry", "2:00:00"])
    expect(getComputedStyle(title.parentElement as Element).flexDirection).toBe("column")
  })

  it("too short for two lines, or alone, it keeps them in one", () => {
    open({ timer: { ...LAUNDRY, elapsed_s: 60 } })
    expect(document.querySelector("[data-timer-lane]")?.textContent).toMatch(/Laundry · 1:00$/)
    cleanup()
    open({ sessions: [], meals: [] })
    expect(document.querySelector("[data-timer-lane]")?.textContent).toMatch(/Laundry · 2:00:00$/)
  })

  it("still counts its time", () => {
    open({ sessions: [], meals: [] })
    expect(document.querySelector("[data-timer-lane]")?.textContent).toMatch(/Laundry · 2:00:00$/) // title and time each their own (23 Dec)
  })
})
