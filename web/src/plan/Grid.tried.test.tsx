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

describe("a to-do What if moved", () => {
  // 25 Dec, looked at in a browser: Tuesday's work, done, "moved from Fri 8:15am"
  it("says from where on the block that moved, and on no other of it", () => {
    const block = (at: string, more: object = {}) => ({ key: `T3@${DAY}T${at}`, item_id: 3, title: "Essay draft", preset: "Assignment", start: `${DAY}T${at}`, end: `${DAY}T${String(Number(at.slice(0, 2)) + 1).padStart(2, "0")}:00`, ...more })
    const tried = { made: new Set(), changed: new Set(), gone: new Set(), goneBy: new Map(), moved: new Map([[`T3@${DAY}T14:00`, "2026-12-23T08:15"]]), pending: false }
    const plan = { plan_id: 1, fixed: [], day_hours: {}, sessions: [], tried, blocks: [block("08:00", { state: "done" }), block("14:00"), block("17:00")] } as unknown as TrialPlan
    onePage(DAY, <Grid dates={[DAY]} calendar={calendar} plan={plan} marginRight={0} />, { items: [], meals: { on: false } })
    const said = [...document.querySelectorAll<HTMLElement>("[data-block-key]")].filter((e) => e.textContent?.includes("moved from")).map((e) => e.dataset.blockKey)
    expect(said).toEqual([`T3@${DAY}T14:00`])
  })
})

describe("a block that says where it moved from", () => {
  // 25 Dec, looked at in a browser: an hour's dinner had its third line cut through at the bottom
  const lines = (length: number) => {
    cleanup()
    const end = `${DAY}T${String(14 + Math.floor(length / 60)).padStart(2, "0")}:${String(length % 60).padStart(2, "0")}`
    const dinner = { key: `T3@${DAY}T14:00`, item_id: 3, title: "Dinner", preset: "Meal", start: `${DAY}T14:00`, end }
    const tried = { made: new Set(), changed: new Set(), gone: new Set(), goneBy: new Map(), moved: new Map([[dinner.key, "2026-12-23T08:15"]]), pending: false }
    onePage(DAY, <Grid dates={[DAY]} calendar={calendar} plan={{ plan_id: 1, fixed: [], day_hours: {}, sessions: [], tried, blocks: [dinner] } as unknown as TrialPlan} marginRight={0} />, { items: [], meals: { on: false } })
    const box = document.querySelector<HTMLElement>("[data-block-key]") as HTMLElement
    return { said: box.textContent, px: Number.parseFloat(box.style.height) }
  }
  it("has a line for it, and one for its time where both fit", () => {
    for (const length of [45, 60, 75, 90, 120]) {
      const { said, px } = lines(length)
      const fits = px >= 4 + 12 * 1.3 + 2 * 11 * 1.3 // Pieces.tsx: its top's padding, the title, two lines under it
      expect(said, String(length)).toContain("moved from Wed 8:15am")
      expect(said?.includes("2pm–"), String(length)).toBe(fits)
    }
  })
})

describe("an event drawn before Friday has it", () => {
  it("isn't opened, edited or dragged until it's Friday's", () => {
    const { box, state, click, edit } = open(gym(-1766570000000))
    click()
    edit()
    expect(state()).toEqual([null, null])
    expect(box.style.touchAction).toBe("") // nothing takes hold of it
    expect(box.querySelectorAll("[style*='ns-resize']").length).toBe(0)
  })
  it("Friday's own opens its card, and its pane with two clicks", () => {
    const { box, state, click, edit } = open(gym(7))
    expect(box.style.touchAction).toBe("pan-y")
    click()
    expect(state()).toEqual([7, null])
    edit()
    expect(state()).toEqual([null, 7])
  })
  it("one tried in What if is changed at once, before its answer too", () => {
    trying("add", { title: "Gym", when: "fixed", start: `${DAY}T14:00`, end: `${DAY}T15:00` }, [])
    const { box, state, click } = open(gym(placeholder(0)), [placeholder(0)])
    expect(box.style.touchAction).toBe("pan-y")
    click()
    expect(state()).toEqual([null, placeholder(0)])
  })
})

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
