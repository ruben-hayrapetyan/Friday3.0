// @vitest-environment happy-dom
// 24 Dec, the audit: with a bedtime after midnight, work Friday planned at 12:15am on the eve of a break was drawn
// nowhere: the calendar went by the date (the break's first), Friday by the planning day, which runs to your day start.
// So the night before a break is drawn, the night after its last day isn't, and every list of the day says the same.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { addDays, dayRange } from "@/lib/time"
import { DayAgenda } from "@/shell/DayAgenda"
import { onePage } from "@/test/onePage"
import { DayAside } from "./DayAside"
import { Grid } from "./Grid"
import { MonthView } from "./MonthView"

const TODAY = "2026-10-22" // a Thursday; the break is Friday and Saturday
const BREAK = ["2026-10-23", "2026-10-24"]
const SUNDAY = "2026-10-25"
const block = (id: number, title: string, start: string, end: string) => ({ key: `T${id}@${start}`, item_id: id, title, start, end, cost: {} }) as Block
const EVE = block(1, "Finish essay", "2026-10-22T21:00", "2026-10-23T00:00")
const EVE_NIGHT = block(1, "Finish essay", "2026-10-23T00:15", "2026-10-23T02:15")
const IN_BREAK = block(2, "Reading", "2026-10-23T14:00", "2026-10-23T15:00")
const LAST_NIGHT = block(3, "Lab", "2026-10-25T00:30", "2026-10-25T01:30") // Saturday's planning day, the break's last
const AFTER = block(4, "Outline", "2026-10-25T10:00", "2026-10-25T11:00")
const BLOCKS = [EVE, EVE_NIGHT, IN_BREAK, LAST_NIGHT, AFTER]

const away = { id: 1, name: "Fall break", mode: "off", things: 0, days: 2 }
const calendarOf = (start: string, days: number) => {
  if (days > 42) throw new Error("the server answers six weeks at most") // asked for 43, the month had no days at all
  return {
    now: `${TODAY}T20:00`, today: TODAY, axis_start_min: 450, axis_end_min: 1425, dues: [],
    days: dayRange(start, days).map((date) => ({ date, cap_hours: 8, pace: null, bedtime: `${addDays(date, 1)}T02:30`, core: `${addDays(date, 1)}T02:45`, wake: `${addDays(date, 1)}T09:00`, ...(BREAK.includes(date) ? { vacation: { ...away, day_n: BREAK.indexOf(date) + 1 } } : {}) })),
  } as unknown as Schemas["CalendarOut"]
}
/** What overlaps the days asked for, as the server answers. */
const planOf = (start: string, end: string) => ({ plan_id: 1, blocks: BLOCKS.filter((b) => b.start < end && b.end > start), fixed: [], sessions: [], day_hours: {} }) as unknown as Schemas["PlanOut"]
const ANSWERS = {
  calendar: ({ params }: { params: URLSearchParams }) => calendarOf(params.get("start") as string, Number(params.get("days"))),
  plan: ({ params }: { params: URLSearchParams }) => planOf(params.get("start") as string, params.get("end") as string),
  settings: {}, items: [], meals: { on: false },
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 9, 22, 20, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})
const settle = () => act(() => new Promise((r) => setTimeout(r, 40)))

describe("work after midnight beside a break", () => {
  it("in the week: the eve's night is drawn, the break's own work and its last night's isn't", async () => {
    const dates = dayRange("2026-10-20", 7)
    onePage(TODAY, <Grid dates={dates} calendar={calendarOf("2026-10-19", 8)} plan={planOf("2026-10-20T00:00", "2026-10-27T12:00")} marginRight={0} />, ANSWERS)
    await settle()
    expect([...new Set([...document.querySelectorAll<HTMLElement>("[data-block-key]")].map((b) => b.dataset.blockKey))].sort()).toEqual([EVE.key, EVE_NIGHT.key, AFTER.key].sort())
  })
  it("in the day's panel, read on the day it's on", async () => {
    const titles = async (date: string) => {
      onePage(TODAY, <DayAside date={date} calendar={calendarOf(addDays(date, -1), 2)} plan={planOf(`${date}T00:00`, `${addDays(date, 2)}T12:00`)} />, ANSWERS)
      await settle()
      const rows = within(screen.getByText("In order").parentElement as HTMLElement).queryAllByRole("button").map((r) => `${r.children[0].textContent} ${r.children[2].children[0].textContent}`)
      cleanup()
      return rows
    }
    expect(await titles("2026-10-23")).toEqual(["12:15am Finish essay"])
    expect(await titles(SUNDAY)).toEqual(["10am Outline"]) // the day before it is the break's last
  })
  it("in the sidebar's day", async () => {
    const titles = async (date: string) => {
      const page = onePage(TODAY, <DayAgenda />, ANSWERS)
      act(() => page.shell().setAgendaDay(date))
      await settle()
      const rows = [...document.querySelectorAll<HTMLElement>("[data-pick]")].map((r) => r.title)
      cleanup()
      return rows
    }
    expect(await titles("2026-10-23")).toEqual(["Finish essay"])
    expect(await titles("2026-10-24")).toEqual([])
    expect(await titles(SUNDAY)).toEqual(["Outline"])
  })
  it("in the month, its first square too", async () => {
    const lines = (date: string) => [...document.querySelectorAll<HTMLElement>(`[data-drop-day="${date}"] [data-month-item]`)].map((l) => l.textContent)
    onePage(TODAY, <MonthView at={{ view: "month", first: null }} first="2026-10-01" onPlace={() => {}} onDay={() => {}} />, ANSWERS)
    await waitFor(() => expect(lines("2026-10-22")).toEqual(["9pmFinish essay"]))
    expect(lines("2026-10-23")).toEqual(["12:15amFinish essay"])
    expect(lines(SUNDAY)).toEqual(["10amOutline"])
    cleanup()
    // the month's page opens on Monday the 28th, the day after a break ends
    const night = block(5, "Lab", "2026-09-28T00:30", "2026-09-28T01:30")
    onePage(TODAY, <MonthView at={{ view: "month", first: null }} first="2026-10-01" onPlace={() => {}} onDay={() => {}} />, {
      ...ANSWERS,
      calendar: ({ params }: { params: URLSearchParams }) => {
        const c = calendarOf(params.get("start") as string, Number(params.get("days")))
        return { ...c, days: c.days.map((d) => ({ ...d, vacation: d.date === "2026-09-27" ? { ...away, day_n: 2 } : null })) }
      },
      plan: { ...planOf("", ""), blocks: [night, AFTER] },
    })
    await waitFor(() => expect(lines(SUNDAY)).toEqual(["10amOutline"]))
    expect(lines("2026-09-28")).toEqual([])
  })
  it("follows your day start", async () => {
    setDayStart("01:00")
    onePage(TODAY, <Grid dates={dayRange("2026-10-20", 7)} calendar={calendarOf("2026-10-19", 8)} plan={planOf("2026-10-20T00:00", "2026-10-27T12:00")} marginRight={0} />, ANSWERS)
    await settle()
    expect(document.querySelector(`[data-block-key="${EVE_NIGHT.key}"]`)).not.toBeNull() // 12:15am, before 1am: still Thursday's
    const later = block(1, "Finish essay", "2026-10-23T01:15", "2026-10-23T02:15")
    cleanup()
    onePage(TODAY, <Grid dates={dayRange("2026-10-20", 7)} calendar={calendarOf("2026-10-19", 8)} plan={{ ...planOf("", ""), blocks: [later] }} marginRight={0} />, ANSWERS)
    await settle()
    expect(document.querySelector(`[data-block-key="${later.key}"]`)).toBeNull()
  })
})
