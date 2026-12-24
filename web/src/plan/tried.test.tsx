// @vitest-environment happy-dom
// What if's changes on the calendar (24 Dec, the audit): a deleted holiday in the row under the dates, or any event
// deleted in the month, looked just as before; a click opened its card, whose Delete staged it a second time. In both,
// as in the hours: deleted is faded and struck through and a click brings it back, one you're trying is dashed and
// opens in the drawer, one changed is outlined.
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { addDays, dayRange } from "@/lib/time"
import { given } from "@/test/given"
import { never, onePage } from "@/test/onePage"
import { whatIf } from "@/whatif/store"
import { Grid } from "./Grid"
import { MonthView } from "./MonthView"
import { useShownPlan } from "./shown"

const DAY = "2026-12-22"
const WEEK = dayRange("2026-12-19", 7)
const event = (id: number, title: string, start: string, end: string) => ({ id, title, when: "fixed", start, end, status: "todo", tags: [] }) as unknown as Item
const HOLIDAY = event(20, "Holiday", `${DAY}T00:00`, "2026-12-23T00:00")
const LECTURE = event(21, "Lecture", `${DAY}T13:00`, `${DAY}T14:00`)
const ESSAY = { key: `T5@${DAY}T16:00`, item_id: 5, title: "Essay", start: `${DAY}T16:00`, end: `${DAY}T17:00`, cost: {} } as Block
const PLAN = { plan_id: 1, blocks: [ESSAY], fixed: [HOLIDAY, LECTURE], sessions: [], day_hours: {} } as unknown as Schemas["PlanOut"]
const calendarOf = (dates: string[]) => ({ now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: dates.map((date) => ({ date, cap_hours: 8, pace: null, bedtime: `${date}T23:30`, core: `${date}T23:45`, wake: `${addDays(date, 1)}T07:00` })), dues: [] }) as unknown as Schemas["CalendarOut"]

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 10, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
  whatIf.stop()
})
afterEach(() => {
  whatIf.stop()
  whatIf.here(false)
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const Week = () => {
  const plan = useShownPlan(`${WEEK[0]}T00:00`, `${addDays(WEEK[6], 1)}T12:00`).data
  return plan ? <Grid dates={WEEK} calendar={calendarOf(WEEK)} plan={plan} marginRight={0} /> : null
}
const Month = () => <MonthView at={{ view: "month", first: null }} first="2026-12-01" onPlace={() => {}} onDay={() => {}} />
const VIEWS = [["the week", Week], ["the month", Month]] as const

/** The view with What if on, before any answer: what's tried is drawn at once. */
async function open(View: () => React.ReactNode) {
  const page = onePage(DAY, <View />, { plan: PLAN, calendar: calendarOf(WEEK), settings: {}, items: [], meals: { on: false }, whatif: never, whatif_ready: {} })
  await act(() => new Promise((r) => setTimeout(r, 40)))
  act(() => (whatIf.start(), whatIf.here(true)))
  return page
}
/** The box a title is in: the bar, the block or the month's line. */
const box = (title: string) => screen.getAllByText(title)[0].closest<HTMLElement>("button, [role=button], [data-month-item]") as HTMLElement
const faded = (title: string) => [Number(box(title).style.opacity || 1) < 0.5, box(title).style.textDecoration]
const stage = (command: string, input: Record<string, unknown>) => act(() => void whatIf.stage(command, input))
const tried = () => whatIf.get().changes.map((c) => [c.command, c.input])

for (const [view, View] of VIEWS)
  describe(`trying a change in ${view}`, () => {
    it("a deleted event is faded and struck through, and a click brings it back rather than open its card", async () => {
      const { shell } = await open(View)
      for (const [id, title] of [[20, "Holiday"], [21, "Lecture"]] as const) {
        expect(faded(title)).toEqual([false, ""])
        stage("drop", { id })
        expect(faded(title), title).toEqual([true, "line-through"])
        fireEvent.click(box(title))
        expect(tried(), title).toEqual([])
        expect(shell().selected).toBeNull()
        expect(faded(title)).toEqual([false, ""])
      }
    })
    it("one the try makes is dashed, and opens in the drawer to change it", async () => {
      const { shell } = await open(View)
      stage("add", { title: "Snow day", when: "fixed", start: `${DAY}T00:00`, end: "2026-12-23T00:00" })
      stage("add", { title: "Tutoring", when: "fixed", start: `${DAY}T10:00`, end: `${DAY}T11:00` })
      for (const title of ["Snow day", "Tutoring"]) {
        if (view === "the month" && title === "Tutoring") stage("drop", { id: 21 }) // room for it among the day's three
        expect(given(box(title)).outline, title).toContain("dashed")
        fireEvent.click(box(title))
        expect([shell().selected, shell().event?.title]).toEqual([null, title])
      }
    })
    it("one it changes is outlined, and opens its card as ever; one it doesn't is as it was", async () => {
      const { shell } = await open(View)
      stage("edit", { id: 20, title: "Long holiday" })
      expect(given(box("Long holiday")).outline).toContain("solid")
      expect(given(box("Lecture")).outline).toBeUndefined()
      fireEvent.click(box("Long holiday"))
      expect(shell().selected?.key).toBe("F20")
      act(() => shell().select(null))
      act(() => whatIf.stop())
      expect(given(box("Holiday")).outline).toBeUndefined()
      fireEvent.click(box("Holiday"))
      expect(shell().selected?.key).toBe("F20")
    })
    it("a to-do deleted is faded too, until the plan without it is in", async () => {
      await open(View)
      stage("drop", { id: 5 })
      expect(faded("Essay")).toEqual([true, "line-through"])
    })
  })

it("a deleted to-do's block brings it back in the week, as an event's does", async () => {
  const { shell } = await open(Week)
  stage("drop", { id: 5 })
  fireEvent.click(box("Essay"))
  expect([tried(), shell().selected]).toEqual([[], null])
  fireEvent.click(box("Essay"))
  expect(shell().selected?.key).toBe(ESSAY.key)
})
