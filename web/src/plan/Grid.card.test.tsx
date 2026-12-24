// @vitest-environment happy-dom
// The open card and the plan under it (23 Dec, the audit): a replan moved the block, and the card kept the old time, so
// "Pin here" pinned the work back where it no longer was. The card follows its block. And what the calendar scrolls to
// or cuts short: time just shoved, under the sticky day names; a running timer's and a ghost's words.
import { act, cleanup, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { setGhosts } from "@/api/events"
import { setDayStart } from "@/lib/dayStart"
import { addDays, toMin } from "@/lib/time"
import { markShoved } from "@/pops/shoved"
import { onePage } from "@/test/onePage"
import { followed, Grid } from "./Grid"

const DAY = "2026-12-22" // it's 10am
const NEXT = "2026-12-23"
const block = (from: string, to: string, day = DAY, id = 5, extra: Partial<Block> = {}) => ({ key: `T${id}@${day}T${from}`, item_id: id, title: "Essay", start: `${day}T${from}`, end: `${day}T${to}`, cost: {}, ...extra }) as Block
const calendar = { now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: [DAY, NEXT].map((date) => ({ date, cap_hours: 8, pace: null, bedtime: `${date}T23:30`, core: `${date}T23:45`, wake: `${addDays(date, 1)}T07:00` })), dues: [] } as unknown as Schemas["CalendarOut"]

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 10, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

let replan: (blocks: Block[]) => void
function Page({ blocks, fixed = [] }: { blocks: Block[]; fixed?: Item[] }) {
  const [now, set] = useState({ blocks, plan_id: 1 })
  replan = (next) => set({ blocks: next, plan_id: now.plan_id + 1 })
  return <Grid dates={[DAY, NEXT]} calendar={calendar} plan={{ ...now, fixed, day_hours: {}, sessions: [] } as unknown as Schemas["PlanOut"]} marginRight={0} />
}
const open = (blocks: Block[], extra: { fixed?: Item[]; answers?: Record<string, unknown> } = {}) => onePage(DAY, <Page blocks={blocks} fixed={extra.fixed} />, { items: [], meals: { on: false }, ...extra.answers })

describe("which block a card goes on with after a replan", () => {
  const now = toMin(`${DAY}T10:00`)
  const was = block("14:00", "15:00")
  const next = (blocks: Block[], from = was) => followed(from, blocks, [DAY, NEXT], now)?.key ?? null
  it("the same to-do's nearest to where it was, of those still ahead", () => {
    expect(next([block("08:00", "09:00"), block("16:00", "17:00"), block("20:00", "21:00"), block("14:00", "15:00", DAY, 6)])).toBe(`T5@${DAY}T16:00`)
    expect(next([block("09:00", "10:00", NEXT)])).toBe(`T5@${NEXT}T09:00`)
    expect(next([block("13:30", "14:30", DAY, 5, { state: "done" }), block("18:00", "19:00")])).toBe(`T5@${DAY}T18:00`)
  })
  it("none when it has none ahead, or was itself over, or its day isn't shown", () => {
    expect(next([block("08:00", "09:00")])).toBeNull()
    expect(next([])).toBeNull()
    expect(next([block("16:00", "17:00")], block("08:00", "09:00", DAY, 5, { state: "missed" }))).toBeNull()
    expect(next([block("16:00", "17:00")], block("14:00", "15:00", "2026-12-30"))).toBeNull()
  })
})

// 24 Dec, the audit: a block under way is cut at now, its first piece keeping its key. After Start and Pause from its card
// the card stood on the hour just worked, "Planned · Friday decides", and offered to pin it there.
describe("a block cut at now while its card is open", () => {
  const now = toMin(`${DAY}T15:00`)
  const was = block("14:00", "17:00")
  const next = (blocks: Block[], from = was) => followed(from, blocks, [DAY, NEXT], now)?.key ?? null
  const piece = (state: Block["state"]) => block("14:00", "15:00", DAY, 5, { state })
  it("goes on with what's left of it, however the first piece went", () => {
    for (const state of ["timed", "done", "missed"] as const) expect(next([piece(state), block("20:00", "21:00"), block("15:00", "17:00")]), state).toBe(`T5@${DAY}T15:00`)
  })
  it("timed with the rest planned elsewhere, goes to the work's next block", () => {
    expect(next([piece("timed"), block("09:00", "11:00", NEXT), block("15:00", "17:00", DAY, 6)])).toBe(`T5@${NEXT}T09:00`)
  })
  it("with none left, or over and marked, stays: its card says what became of it", () => {
    expect(next([piece("timed")])).toBe(was.key)
    expect(next([piece("missed"), block("20:00", "21:00")])).toBe(was.key) // "I did it" is on its card
    expect(next([piece("done"), block("20:00", "21:00")])).toBe(was.key)
    expect(next([piece("timed"), block("15:00", "17:00")], piece("timed")), "a piece already over when it was opened").toBe(was.key)
  })
  it("in the open card, after Start and then Pause", () => {
    vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
    const { shell } = open([was])
    act(() => shell().select(was))
    act(() => replan([piece("timed"), block("15:00", "17:00")]))
    expect(shell().selected).toMatchObject({ key: `T5@${DAY}T15:00`, start: `${DAY}T15:00`, end: `${DAY}T17:00` })
    expect(shell().selected?.state).toBeFalsy()
  })
})

describe("the open card, its block moved by a replan", () => {
  it("follows it, so what it says and pins is where the work is now", () => {
    const { shell } = open([block("14:00", "15:00")])
    act(() => shell().select(block("14:00", "15:00")))
    act(() => replan([block("16:00", "17:30")]))
    expect(shell().selected).toMatchObject({ key: `T5@${DAY}T16:00`, start: `${DAY}T16:00`, end: `${DAY}T17:30` })
  })
  it("stays open where it was when the work has no block left, done for one", () => {
    const { shell } = open([block("14:00", "15:00")])
    act(() => shell().select(block("14:00", "15:00")))
    act(() => replan([]))
    expect(shell().selected?.key).toBe(`T5@${DAY}T14:00`)
  })
  it("takes the block's own changes with the time the same, as before", () => {
    const { shell } = open([block("14:00", "15:00")])
    act(() => shell().select(block("14:00", "15:00")))
    act(() => replan([block("14:00", "15:00", DAY, 5, { pinned: "preferred" }), block("18:00", "19:00")]))
    expect(shell().selected).toMatchObject({ key: `T5@${DAY}T14:00`, pinned: "preferred" })
  })
})

describe("time you just shoved", () => {
  it("scrolls to the middle, not to the top edge, which is under the day names", () => {
    const scrolled = vi.fn()
    HTMLElement.prototype.scrollIntoView = scrolled
    open([], { fixed: [{ id: 30, title: "Your time", start: `${DAY}T07:00`, end: `${DAY}T08:00`, event_kind: "shove", status: "todo", tags: [] } as unknown as Item] })
    act(() => markShoved([30]))
    expect(scrolled.mock.calls.map(([to]) => to.block)).toEqual(["center"])
  })
})

describe("words too long for a narrow column", () => {
  it("a running timer's title ends in an ellipsis and its time stays whole", async () => {
    open([], { answers: { status: { timer: { item_id: 9, title: "Read chapters nine to twelve", elapsed_s: 3600 }, alongside: [] }, now: { current_source: "timer", current: { title: "Read chapters nine to twelve" } } } })
    const title = await screen.findByText(/Read chapters nine to twelve/)
    expect(title.style.textOverflow).toBe("ellipsis")
    const time = screen.getByText(/1:00:00/)
    expect(time).not.toBe(title)
    expect(time.style.flex).toMatch(/^(none|0 0 auto)$/)
  })
  it("a ghost's too", async () => {
    const { client } = open([])
    await act(() => new Promise((r) => setTimeout(r, 30)))
    act(() => setGhosts(client, [block("16:00", "17:00")]))
    expect((await screen.findByText("Essay")).style.textOverflow).toBe("ellipsis")
  })
})
