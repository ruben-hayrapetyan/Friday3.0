// @vitest-environment happy-dom
// 23 Dec, the audit: the month drew other things than the week. A deleted to-do's block and one you timed over were
// ordinary planned work, what you timed was nowhere (so with Friday's past plan off, past days held nothing), an event
// you skipped looked like any other, a trip of three days was on its first alone, a day's list of what's due was cut
// off by the day's own square, and neither a day nor an event could be reached with the keyboard. No server here.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { given } from "@/test/given"
import { onePage } from "@/test/onePage"
import { DEFAULT_LOOK } from "@/theme/look"
import { MonthView } from "./MonthView"

const DAY = "2026-12-22"
const block = (id: number, title: string, from: string, to: string, extra: Partial<Block> = {}) =>
  ({ key: `T${id}@${DAY}T${from}`, item_id: id, title, start: `${DAY}T${from}`, end: `${DAY}T${to}`, cost: {}, ...extra }) as Block
const event = (id: number, title: string, start: string, end: string, extra: Partial<Item> = {}) => ({ id, title, when: "fixed", start, end, status: "todo", tags: [], ...extra }) as unknown as Item

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const cell = (date = DAY) => document.querySelector<HTMLElement>(`[data-drop-day="${date}"]`) as HTMLElement
/** A day's lines as said: the time, if it has one, and the title. */
const lines = (date = DAY) => [...cell(date).querySelectorAll<HTMLElement>("[data-month-item]")].map((l) => (l.textContent ?? "").replace(/([ap]m)(?=\S)/, "$1 "))
const line = (title: string, date = DAY) => within(cell(date)).getByText(title).closest<HTMLElement>("[data-month-item]") as HTMLElement

async function open({ blocks = [] as Block[], fixed = [] as Item[], sessions = [] as Block[], dues = [] as Schemas["DueMarker"][], meals = undefined as unknown, settings = undefined as unknown, day = {} } = {}) {
  const onDay = vi.fn()
  const page = onePage(DAY, <MonthView at={{ view: "month", first: null }} first="2026-12-01" onPlace={() => {}} onDay={onDay} />, {
    plan: { plan_id: 1, blocks, fixed, sessions, day_hours: { [DAY]: 3 } },
    calendar: { now: `${DAY}T15:00`, today: DAY, axis_start_min: 450, axis_end_min: 1425, days: [{ date: DAY, cap_hours: 8, pace: null, ...day }], dues },
    ...(meals ? { meals } : {}),
    ...(settings ? { settings } : {}),
  })
  await waitFor(() => expect(page.asked.map((a) => a.name)).toEqual(expect.arrayContaining(["plan", "calendar"])))
  await act(() => new Promise((r) => setTimeout(r, 20)))
  return { ...page, onDay }
}

describe("a day in the month", () => {
  it("draws the work the week draws: not what you deleted or timed over, and what you timed when you did it", async () => {
    await open({
      blocks: [block(1, "Deleted", "08:00", "09:00", { state: "gone" }), block(2, "Essay", "09:00", "10:00", { state: "timed" }), block(3, "Reading", "16:00", "17:00")],
      sessions: [{ ...block(2, "Essay", "12:00", "13:00"), key: `S2@${DAY}T12:00` }],
    })
    expect(lines()).toEqual(["12pm Essay", "4pm Reading"])
  })
  it("says missed work was missed, and done work is done, apart from what's to come", async () => {
    await open({ blocks: [block(1, "Missed one", "09:00", "10:00", { state: "missed" }), block(2, "Done one", "10:00", "11:00", { state: "done" }), block(3, "To come", "16:00", "17:00")] })
    const look = (title: string) => ({ bg: line(title).style.background, fg: line(title).style.color })
    expect(look("Missed one")).toEqual({ bg: "transparent", fg: "var(--color-neutral-500)" }) // an outline, as in the week
    expect(look("To come").bg).not.toBe("transparent")
    expect(look("Done one")).not.toEqual(look("To come"))
  })
  it("with Friday's past plan off, still shows when you worked", async () => {
    await open({
      blocks: [block(1, "Planned then", "09:00", "10:00", { state: "done" })],
      sessions: [{ ...block(1, "Worked", "12:00", "13:00"), key: `S1@${DAY}T12:00` }],
      settings: { calendar_look: { show_past_plan: false } },
    })
    await waitFor(() => expect(lines()).toEqual(["12pm Worked"]))
  })
  it("shows a meal where you ate it, in its routine's place", async () => {
    await open({
      blocks: [block(30, "Lunch", "12:00", "12:30", { preset: "Routine" })],
      meals: { on: true, days: [{ date: DAY, meals: [{ id: 9, kind: "lunch", date: DAY, start: `${DAY}T13:10`, end: `${DAY}T13:40`, minutes: 30, skipped: false, item_id: 30, nth: 1 }] }], eating: null },
    })
    await waitFor(() => expect(lines()).toEqual(["1:10pm Lunch"]))
  })
  it("a trip of several days on each of them, its hour only where it starts and ends", async () => {
    await open({ fixed: [event(41, "Hackathon", "2026-12-21T17:00", "2026-12-23T14:00")] })
    expect(["2026-12-20", "2026-12-21", DAY, "2026-12-23", "2026-12-24"].map((d) => lines(d))).toEqual([[], ["5pm Hackathon"], ["Hackathon"], ["until 2pm Hackathon"], []])
  })
  it("crosses out an event you skipped or a break paused, whole-day or not, and no other", async () => {
    await open({
      fixed: [
        event(1, "Conference", `${DAY}T00:00`, "2026-12-23T00:00", { left_out: "skipped" }),
        event(2, "Lab", `${DAY}T13:00`, `${DAY}T14:00`, { left_out: "paused" }),
        event(3, "Gym", `${DAY}T15:00`, `${DAY}T16:00`, { left_out: "skipped", gives_way_to: "Essay" }), // Friday's "Skip?", yours to decide
        event(4, "Lecture", "2026-12-23T13:00", "2026-12-23T14:00"),
      ],
    })
    const struck = (title: string, date = DAY) => within(cell(date)).getByText(title).style.textDecoration === "line-through"
    expect([struck("Conference"), struck("Lab"), struck("Gym"), struck("Lecture", "2026-12-23")]).toEqual([true, true, false, false])
    expect(line("Conference").style.background).toBe("transparent")
  })
})

describe("the month with the keyboard", () => {
  it("each day is a button named by its date, opening the day", async () => {
    const { onDay } = await open()
    const day = screen.getByRole("button", { name: "Tuesday, December 22" })
    expect(day.tagName).toBe("BUTTON") // Enter and Space press it, as on any button
    fireEvent.click(day)
    expect(onDay.mock.calls).toEqual([[DAY]]) // once: the day around it takes the same press
  })
  it("each event is a button opening its card, and not the day", async () => {
    const { onDay, shell } = await open({ fixed: [event(4, "Lecture", `${DAY}T13:00`, `${DAY}T14:00`)] })
    const lecture = screen.getByRole("button", { name: /Lecture/ })
    expect(lecture.tabIndex).toBe(0)
    for (const key of ["Enter", " "]) {
      act(() => shell().select(null))
      const press = fireEvent.keyDown(lecture, { key })
      expect(press, "the page doesn't scroll by Space").toBe(false)
      expect(shell().selected?.key).toBe("F4")
    }
    expect(onDay).not.toHaveBeenCalled()
    fireEvent.click(lecture)
    expect(shell().selected?.key).toBe("F4")
    expect(onDay).not.toHaveBeenCalled()
  })
})

describe("what's due on a day of the month", () => {
  it("opens over the page, not inside the day's square, which clips what leaves it", async () => {
    const { shell, onDay } = await open({ dues: [{ item_id: 1, title: "Quiz notes", due: `${DAY}T17:00` }, { item_id: 2, title: "Essay", due: `${DAY}T23:59` }] })
    fireEvent.click(within(cell()).getByRole("button", { name: /^2 due/ }))
    const menu = screen.getByRole("menu")
    expect(cell().contains(menu)).toBe(false)
    expect(menu.style.position).toBe("fixed")
    fireEvent.pointerDown(within(menu).getByText("Essay")) // a press in it isn't a press elsewhere
    fireEvent.click(within(menu).getByRole("menuitem", { name: /Essay/ }))
    expect(shell().selected?.key).toBe("D2")
    expect(screen.queryByRole("menu")).toBeNull()
    expect(onDay, "the day under it isn't opened").not.toHaveBeenCalled()
  })
})

it("missed work keeps its dashed outline with solid blocks, as in the week (24 Dec, the audit)", async () => {
  const edge = async (blocks: "Soft" | "Solid") => {
    localStorage.setItem("friday-look-v8", JSON.stringify({ ...DEFAULT_LOOK, blocks }))
    await open({ blocks: [block(1, "Missed one", "09:00", "10:00", { state: "missed", area: "Home" })] })
    const { border } = given(line("Missed one"))
    cleanup()
    localStorage.clear()
    return border
  }
  const soft = await edge("Soft")
  expect(soft).toMatch(/^1px dashed/)
  expect(await edge("Solid")).toBe(soft)
})
