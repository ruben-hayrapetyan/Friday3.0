// @vitest-environment happy-dom
// The sidebar's mini month follows the main calendar (the audit, 12 Nov: "mini month doesn't follow the main
// calendar"): moved to another week or month, the mini month shows that month; its own arrows still look around. No
// server here: the days aren't tinted, which isn't what's tested.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { followedMonth, fullness, MiniMonth } from "./MiniMonth"
import { type CalendarPlace, ShellProvider, useShell } from "./ShellContext"

vi.mock("@/theme/LookProvider", () => ({ useLook: () => ({ light: true, look: { showing: [], showFiltered: false } }) }))

const TODAY = "2026-11-12"

describe("the month it follows (followedMonth)", () => {
  it("is today's month while the calendar is on today", () => {
    expect(followedMonth({ view: 7, first: null }, TODAY)).toBe("2026-11-01")
    expect(followedMonth({ view: "month", first: null }, TODAY)).toBe("2026-11-01")
  })

  it("is the month of the day a day, three days or a week are centered on", () => {
    expect(followedMonth({ view: 7, first: "2026-12-03" }, TODAY)).toBe("2026-12-01")
    expect(followedMonth({ view: 3, first: "2026-10-31" }, TODAY)).toBe("2026-10-01")
    expect(followedMonth({ view: 1, first: "2027-01-01" }, TODAY)).toBe("2027-01-01")
  })

  it("is the month the month view shows", () => {
    expect(followedMonth({ view: "month", first: "2027-02-01" }, TODAY)).toBe("2027-02-01")
  })
})

let move: (place: CalendarPlace) => void = () => {}
function Mover() {
  move = useShell().setPlace
  return null
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 10, 12, 14, 0)) // TODAY's afternoon: the mini month follows the calendar's date
  window.innerWidth = 1440
  vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise(() => {})) // nothing answers: no tints
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function open(today = TODAY) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ShellProvider today={today}>
          <Mover />
          <MiniMonth />
        </ShellProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return userEvent.setup()
}

const heading = () => document.querySelector(".fr-h")?.textContent

describe("the mini month, beside the calendar", () => {
  it("shows the month the calendar moves to, a week or a month at a time, and back to today", () => {
    open()
    expect(heading()).toBe("November 2026")
    act(() => move({ view: 7, first: "2026-12-03" }))
    expect(heading()).toBe("December 2026")
    act(() => move({ view: "month", first: "2027-01-01" }))
    expect(heading()).toBe("January 2027")
    act(() => move({ view: "month", first: null }))
    expect(heading()).toBe("November 2026")
  })

  it("still looks around with its own arrows, and follows the calendar again when it moves", async () => {
    const user = open()
    await user.click(screen.getByRole("button", { name: "Next month" }))
    await user.click(screen.getByRole("button", { name: "Next month" }))
    expect(heading()).toBe("January 2027")
    act(() => move({ view: 7, first: "2026-11-19" }))
    expect(heading()).toBe("November 2026")
  })

  it("stays on the month you looked at while the calendar stays in its month", async () => {
    const user = open()
    await user.click(screen.getByRole("button", { name: "Previous month" }))
    expect(heading()).toBe("October 2026")
    act(() => move({ view: 7, first: null })) // the same place again: nothing moved
    expect(heading()).toBe("October 2026")
  })
})

describe("today's mark", () => {
  afterEach(() => vi.useRealTimers())

  it("is the calendar's date, turning at midnight, while the planning day runs on to your day start", () => {
    vi.useFakeTimers({ toFake: ["Date"] })
    vi.setSystemTime(new Date(2026, 10, 15, 0, 30)) // 12:30am on the 15th, the 14th's planning day until its day start
    open("2026-11-14")
    expect(screen.getByRole("button", { name: "Sunday, November 15" }).getAttribute("aria-current")).toBe("date")
    expect(screen.getByRole("button", { name: "Saturday, November 14" }).getAttribute("aria-current")).toBeNull()
  })
})

// 24 Dec, the audit: a day was read out as "2026-12-24", and the one shown was told only by its color
describe("a day of it, read out", () => {
  it("is its name, and says it's the day shown", async () => {
    const user = open()
    const day = (name: string) => screen.getByRole("button", { name })
    expect(day("Thursday, November 12").getAttribute("aria-pressed")).toBe("true")
    await user.click(day("Friday, November 20"))
    expect(day("Friday, November 20").getAttribute("aria-pressed")).toBe("true")
    expect(day("Thursday, November 12").getAttribute("aria-pressed")).toBe("false")
    expect(day("Thursday, November 12").getAttribute("aria-current")).toBe("date") // still today
  })
})

// 24 Dec, the audit: an event you're not going to still shaded its day, and a trip's 45 hours were all its first day's
describe("how full a day is", () => {
  const event = (start: string, end: string, more: object = {}) => ({ id: 1, title: "Trip", start, end, event_kind: "other", left_out: null, ...more })
  const plan = (fixed: object[], day_hours: Record<string, number> = {}) => ({ blocks: [], sessions: [], fixed, day_hours }) as unknown as Schemas["PlanOut"]
  const full = (date: string, p: Schemas["PlanOut"] | undefined, day: object = {}) => fullness(date, p, { date, cap_hours: 8, ...day } as unknown as Schemas["CalendarOut"]["days"][number])
  it("counts each day's own hours of an event over several", () => {
    const trip = plan([event("2026-11-13T17:00", "2026-11-15T14:00")])
    expect(full("2026-11-13", trip)).toBeCloseTo(7 / 12)
    expect(full("2026-11-14", trip)).toBe(1)
    expect(full("2026-11-15", trip)).toBe(1) // 14 of its hours
    expect(full("2026-11-16", trip)).toBe(0)
    const late = plan([event("2026-11-13T22:00", "2026-11-14T01:00")]) // a night out is its first day's alone, as on its list
    expect([full("2026-11-13", late), full("2026-11-14", late)]).toEqual([3 / 12, 0])
  })
  it("leaves out what the day's list does: skipped, paused for a break, time shoved, and whole days", () => {
    const six = (more: object) => plan([event("2026-11-14T10:00", "2026-11-14T16:00", more)])
    expect(full("2026-11-14", six({}))).toBe(0.5)
    expect(full("2026-11-14", six({ left_out: "skipped" }))).toBe(0)
    expect(full("2026-11-14", six({ event_kind: "shove" }))).toBe(0)
    expect(full("2026-11-14", six({ left_out: "paused" }), { vacation: { name: "Winter" } })).toBe(0)
    expect(full("2026-11-14", plan([event("2026-11-14T00:00", "2026-11-15T00:00")]))).toBe(0)
  })
  it("with the work planned that day; nothing read yet, nothing", () => {
    expect(full("2026-11-14", plan([event("2026-11-14T10:00", "2026-11-14T13:00")], { "2026-11-14": 3 }))).toBe(0.5)
    expect(full("2026-11-14", undefined)).toBe(0)
  })
})
