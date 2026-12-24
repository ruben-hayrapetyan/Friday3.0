// @vitest-environment happy-dom
// Which events on the calendar open what (24 Dec, the audit): one just added, drawn before Friday has it, opened a card
// and a pane whose every change was refused; and one What if made by a repeat or by Shove opened the drawer of an event
// it tried, where Update broke the change.
import { act, cleanup, fireEvent } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { onePage } from "@/test/onePage"
import { placeholder, type TrialPlan, whatIf } from "@/whatif/store"
import { Grid } from "./Grid"

const DAY = "2026-12-22"
const calendar = { now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: [{ date: DAY, cap_hours: 8, pace: null, bedtime: `${DAY}T23:30`, core: `${DAY}T23:45`, wake: "2026-12-23T07:00" }], dues: [] } as unknown as Schemas["CalendarOut"]
const gym = (id: number, more: object = {}) => ({ id, title: "Gym", when: "fixed", start: `${DAY}T14:00`, end: `${DAY}T15:00`, event_kind: "other", status: "todo", tags: [], left_out: null, series_id: null, ...more }) as unknown as Item

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 10, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  act(() => (whatIf.stop(), whatIf.here(false)))
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function open(event: Item, made: number[] = []) {
  const plan = { plan_id: 1, blocks: [], fixed: [event], day_hours: {}, sessions: [], ...(made.length ? { tried: { made: new Set(made), changed: new Set(), gone: new Set(), goneBy: new Map(), moved: new Map(), pending: false } } : {}) } as unknown as TrialPlan
  const page = onePage(DAY, <Grid dates={[DAY]} calendar={calendar} plan={plan} marginRight={0} />, { items: [], meals: { on: false } })
  const box = document.querySelector<HTMLElement>(`[data-block-key="F${event.id}"]`) as HTMLElement
  const state = () => [page.shell().selected?.item_id ?? null, page.shell().event?.id ?? null]
  return { ...page, box, state, click: () => fireEvent.click(box), edit: () => fireEvent.doubleClick(box) }
}
function trying(command: string, input: Record<string, unknown>, created: number[]) {
  act(() => {
    whatIf.start()
    whatIf.here(true)
    whatIf.stage(command, input)
    if (created.length) whatIf.learned(whatIf.get().changes, { plan: {}, changes: [{ said: "", created, changed: [] }], verdict: "fits", said: "" } as unknown as Schemas["WhatIfOut"])
  })
}

describe("time kept free with Shove while trying", () => {
  it("opens its card, not an event's drawer", () => {
    trying("shove", { range: "14:00-15:00 +0d" }, [501])
    const { state, click, edit } = open(gym(501, { event_kind: "shove", title: "Your time" }), [501])
    click()
    expect(state()).toEqual([501, null])
    edit()
    expect(state()).toEqual([501, null])
  })
})
