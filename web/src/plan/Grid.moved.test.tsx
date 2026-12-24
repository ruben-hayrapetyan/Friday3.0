// @vitest-environment happy-dom
// "moved from", under a block a replan moved, for ten seconds. 24 Dec, the audit: with "Friday's past plan" off, a block
// under way or just over isn't among those drawn, so the work's next one was taken for it: blocks that never moved said
// "moved from 2pm" each time a session began or ended; and so did next week's, compared with this week's.
import { act, cleanup } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { addDays } from "@/lib/time"
import { onePage } from "@/test/onePage"
import { Grid } from "./Grid"

const DAY = "2026-12-22"
const WEEK = Array.from({ length: 7 }, (_, i) => addDays(DAY, i))
const NEXT_WEEK = WEEK.map((d) => addDays(d, 7))
const block = (start: string, end: string, extra: Partial<Block> = {}, id = 5) => ({ key: `T${id}@${start}`, item_id: id, title: "Essay", start, end, cost: {}, ...extra }) as Block
const LATER = block("2026-12-23T17:30", "2026-12-23T18:30")
const at = (h: number, m = 0) => vi.setSystemTime(new Date(2026, 11, 22, h, m))
const calendarOf = (dates: string[]) => ({ now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: dates.map((date) => ({ date, cap_hours: 8, pace: null, bedtime: `${date}T23:30`, core: `${date}T23:45`, wake: `${addDays(date, 1)}T07:00` })), dues: [] }) as unknown as Schemas["CalendarOut"]

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  at(13, 50)
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

type Shown = { blocks: Block[]; plan_id: number; dates: string[] }
let show: (next: Partial<Shown>) => void
function Page({ blocks }: { blocks: Block[] }) {
  const [now, set] = useState<Shown>({ blocks, plan_id: 1, dates: WEEK })
  show = (next) => act(() => set({ ...now, ...next }))
  return <Grid dates={now.dates} calendar={calendarOf(now.dates)} plan={{ plan_id: now.plan_id, blocks: now.blocks, fixed: [], day_hours: {}, sessions: [] } as unknown as Schemas["PlanOut"]} marginRight={0} />
}
const open = (blocks: Block[]) => onePage(DAY, <Page blocks={blocks} />, { items: [], meals: { on: false } })
/** Every caption on the calendar, with the block it's under. */
const captions = () => [...document.querySelectorAll<HTMLElement>("[data-block-key]")].flatMap((b) => (/moved from .*/.exec(b.textContent ?? "") ?? []).map((said) => `${b.dataset.blockKey}: ${said}`))

describe("with Friday's past plan off, nothing moved says nothing", () => {
  it("in the middle of a block, cut at now by a replan", () => {
    open([block(`${DAY}T14:00`, `${DAY}T17:00`), LATER])
    at(14, 40)
    show({ plan_id: 2, blocks: [block(`${DAY}T14:30`, `${DAY}T17:00`), LATER] }) // its first half hour is over, and not drawn
    expect(captions()).toEqual([])
  })
  it("once it's over, of the work's next one", () => {
    open([block(`${DAY}T14:30`, `${DAY}T17:00`), LATER])
    at(17, 1)
    show({ plan_id: 2, blocks: [LATER] })
    expect(captions()).toEqual([])
  })
})

describe("one still to come that moved", () => {
  const SIX = block(`${DAY}T18:00`, `${DAY}T19:00`)
  const EIGHT = block(`${DAY}T20:00`, `${DAY}T21:00`)
  it("says from where, later or earlier", () => {
    open([SIX, LATER])
    show({ plan_id: 2, blocks: [EIGHT, LATER] })
    expect(captions()).toEqual([`${EIGHT.key}: moved from 6pm`])
    show({ plan_id: 3, blocks: [SIX, LATER] })
    expect(captions()).toEqual([`${SIX.key}: moved from 8pm`])
  })
  it("beside a block of the same work under way, which didn't, and says nothing", () => {
    open([block(`${DAY}T14:00`, `${DAY}T17:00`), LATER])
    at(14, 40)
    const tomorrow = block("2026-12-24T09:00", "2026-12-24T10:00")
    show({ plan_id: 2, blocks: [block(`${DAY}T14:00`, `${DAY}T14:30`, { state: "done" }), block(`${DAY}T14:30`, `${DAY}T17:00`), tomorrow] })
    expect(captions()).toEqual([`${tomorrow.key}: moved from Wed 5:30pm`])
  })
  it("not twice of the same plan drawn again, a change on its way to Friday", () => {
    open([SIX])
    show({ blocks: [EIGHT] })
    expect(captions()).toEqual([])
  })
})

describe("another week, planned since", () => {
  const nextWeek = block("2026-12-29T09:00", "2026-12-29T10:00")
  it("says nothing moved: only the week shown changed", () => {
    open([block(`${DAY}T18:00`, `${DAY}T19:00`)])
    show({ plan_id: 2, dates: NEXT_WEEK, blocks: [nextWeek] })
    expect(captions()).toEqual([])
    show({ plan_id: 1, dates: WEEK, blocks: [block(`${DAY}T18:00`, `${DAY}T19:00`)] })
    expect(captions()).toEqual([])
  })
  it("nor keeps the words of the week left; there, what moves after still says so", () => {
    const eight = block(`${DAY}T20:00`, `${DAY}T21:00`)
    open([block(`${DAY}T18:00`, `${DAY}T19:00`)])
    show({ plan_id: 2, blocks: [eight] })
    expect(captions()).toHaveLength(1)
    show({ plan_id: 2, dates: NEXT_WEEK, blocks: [nextWeek] })
    expect(captions()).toEqual([])
    const moved = block("2026-12-30T09:00", "2026-12-30T10:00")
    show({ plan_id: 3, blocks: [moved] })
    expect(captions()).toEqual([`${moved.key}: moved from Tue, Dec 29, 9am`])
  })
})
