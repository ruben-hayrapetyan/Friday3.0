// @vitest-environment happy-dom
// The Plan page's title row and its days with no server (23 Dec, the audit): what "What needs you" says and opens, the
// Show menu, the arrow keys on a block that's over, days that can't be read, and whose clock the page follows.
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { noteResponse } from "@/api/offline"
import { followServer, nowMin } from "@/hooks/useClock"
import { setDayStart } from "@/lib/dayStart"
import { addDays, toMin } from "@/lib/time"
import { never, onePage, refused } from "@/test/onePage"
import { PlanPage } from "./PlanPage"

const TODAY = "2026-12-22" // a Tuesday; it's 3pm
const NOW = `${TODAY}T15:00`
type Asked = { params: URLSearchParams }

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
  followServer(NOW)
  setDayStart("04:00")
  window.innerWidth = 1600
})
afterEach(() => {
  cleanup()
  noteResponse(new Response())
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const status = { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1, decisions: [], late_items: [], slipping: [], problems: [] }
/** The days asked for, each with its usual of 4 h. */
const calendar = ({ params }: Asked, now = NOW) => ({
  now,
  today: TODAY,
  axis_start_min: 450,
  axis_end_min: 1425,
  days: Array.from({ length: Number(params.get("days")) }, (_, i) => addDays(params.get("start") as string, i)).map((date) => ({ date, cap_hours: 4, pace: null, bedtime: `${date}T23:30`, core: `${date}T23:45`, wake: `${addDays(date, 1)}T07:00` })),
  dues: [],
})
async function open({ hours = {} as Record<string, number>, blocks = [] as Block[], fixed = [] as Item[], view = 7 as 1 | 3 | 7 | "month", answers = {} as Record<string, unknown> } = {}) {
  const plan = { plan_id: 1, blocks, fixed, sessions: [], day_hours: hours } as unknown as Schemas["PlanOut"]
  const page = onePage(TODAY, <PlanPage />, { status, calendar, plan, settings: {}, meals: { on: false }, items: [], ...answers })
  act(() => page.shell().setPlace({ view, first: null }))
  await act(() => new Promise((r) => setTimeout(r, 40)))
  return page
}
const pill = () => document.querySelector<HTMLElement>('[data-tour="attention"]')

describe("what needs you", () => {
  it("names the first day still to come that's over your usual, not one already gone", async () => {
    await open({ hours: { "2026-12-20": 9, "2026-12-21": 7, "2026-12-23": 6 } })
    expect(pill()?.textContent).toContain("Wednesday: 6 h planned, 2 h past your usual 4 h.")
  })
  it("today counts, and past days alone say nothing", async () => {
    await open({ hours: { "2026-12-20": 9, [TODAY]: 6 } })
    expect(pill()?.textContent).toContain("Tuesday: 6 h planned")
    cleanup()
    await open({ hours: { "2026-12-20": 9 } })
    expect(pill()).toBeNull()
  })
  it("in the month, looks at the week ahead, not at the month's first seven days", async () => {
    await open({ view: "month", hours: { "2026-12-03": 9, "2026-12-24": 6 } })
    expect(pill()?.textContent).toContain("Thursday: 6 h planned")
  })
  it("opens Lighten that day over the page, not inside its own pill", async () => {
    await open({ hours: { "2026-12-23": 6 } })
    fireEvent.click(pill() as HTMLElement)
    fireEvent.click(screen.getByRole("button", { name: "Lighten that day" }))
    const dialog = await screen.findByRole("dialog", { name: "Lighten Wednesday" })
    // .fr-scrim fills the nearest box with a position of its own: none may be between it and the page
    const around: string[] = []
    for (let at = dialog.closest(".fr-scrim")?.parentElement; at && at !== document.body; at = at.parentElement) if (at.style.position) around.push(at.style.position)
    expect(around).toEqual([])
    expect((pill()?.parentElement as HTMLElement).contains(dialog)).toBe(false)
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }))
    expect(screen.queryByRole("dialog", { name: "Lighten Wednesday" })).toBeNull()
  })
  it("Lighten stays on the day it was opened for, whatever the plan says meanwhile, until it's closed", async () => {
    // 24 Dec, the audit: a replan that let Wednesday fit took the window and what was ticked in it, and the next day to
    // go over opened it by itself; an earlier day going over changed the day under you
    let hours: Record<string, number> = { "2026-12-24": 6 }
    const page = await open({ answers: { plan: () => ({ plan_id: 1, blocks: [], fixed: [], sessions: [], day_hours: hours }), lighten: { options: [] } } })
    const replanned = async (next: Record<string, number>) => {
      hours = next
      await act(() => page.client.invalidateQueries({ queryKey: ["plan"] }))
      await act(() => new Promise((r) => setTimeout(r, 40)))
    }
    fireEvent.click(pill() as HTMLElement)
    fireEvent.click(screen.getByRole("button", { name: "Lighten that day" }))
    const dialog = await screen.findByRole("dialog", { name: "Lighten Thursday" })
    for (const next of [{ "2026-12-23": 9, "2026-12-24": 6 }, { "2026-12-24": 2 }, { "2026-12-24": 7 }] as Record<string, number>[]) {
      await replanned(next)
      expect(screen.getAllByRole("dialog")).toEqual([dialog]) // the very same one: what's ticked in it stays
      expect(dialog.getAttribute("aria-label")).toBe("Lighten Thursday")
      expect(dialog.textContent).toContain("Thursday: 6 h planned, 2 h past your usual 4 h.")
    }
    await replanned({})
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }))
    await replanned({ "2026-12-23": 9 })
    expect(pill()?.textContent).toContain("Wednesday: 9 h planned")
    expect(screen.queryByRole("dialog"), "nor by itself after").toBeNull()
  })
  it("closes with Escape, giving the focus back to its pill", async () => {
    await open({ hours: { "2026-12-23": 6 } })
    fireEvent.click(pill() as HTMLElement)
    expect(pill()?.getAttribute("aria-expanded")).toBe("true")
    screen.getByRole("button", { name: "Lighten that day" }).focus()
    fireEvent.keyDown(document.activeElement as Element, { key: "Escape" })
    expect(pill()?.getAttribute("aria-expanded")).toBe("false")
    expect(document.activeElement).toBe(pill())
  })
})

describe("the Show menu", () => {
  it("lists every calendar you hid; only the first nine have a key", async () => {
    const toolbar = Array.from({ length: 11 }, (_, i) => `Calendar ${i + 1}`)
    await open({ answers: { settings: { calendar_look: { toolbar } } } })
    const kept = () => (JSON.parse(localStorage.getItem("friday-look-v8") ?? "{}") as { showing?: string[] }).showing ?? []
    fireEvent.click(screen.getByRole("button", { name: /Show/ }))
    const row = (name: string) => screen.getByRole("switch", { name: `Show ${name}` }).closest("label") as HTMLElement
    for (const name of toolbar) expect(row(name).textContent, name).toContain(name)
    expect(toolbar.map((name) => /⌥⌘\d+/.exec(row(name).textContent ?? "")?.[0] ?? null)).toEqual([...Array.from({ length: 9 }, (_, i) => `⌥⌘${i + 1}`), null, null])
    fireEvent.keyDown(window, { key: "¡", code: "Digit1", altKey: true, metaKey: true })
    expect(kept()).toEqual(["Calendar 1"])
    fireEvent.click(screen.getByRole("switch", { name: "Show Calendar 11" }))
    expect(kept()).toEqual(["Calendar 1", "Calendar 11"])
  })
})

describe("the arrow keys on a selected block", () => {
  const block = (from: string, to: string, extra: Partial<Block> = {}) => ({ key: `T5@${TODAY}T${from}`, item_id: 5, title: "Essay", start: `${TODAY}T${from}`, end: `${TODAY}T${to}`, cost: {}, ...extra }) as Block
  const press = async (selected: Block, key: string) => {
    const page = await open({ blocks: [selected] })
    act(() => page.shell().select(selected))
    const kept = fireEvent.keyDown(document.body, { key }) // false when the page took the key for itself
    await act(() => new Promise((r) => setTimeout(r, 10)))
    return { ...page, kept, pins: page.asked.filter((a) => a.name === "pin") }
  }
  it("move one still to come", async () => {
    const { pins, kept } = await press(block("16:00", "17:00"), "ArrowDown")
    expect(pins.map((p) => p.body)).toMatchObject([{ id: 5, start: `${TODAY}T16:15`, end: `${TODAY}T17:15` }])
    expect(kept).toBe(false)
  })
  it("leave one that's over where it was, and the page scrolls as ever", async () => {
    for (const over of [block("09:00", "10:00", { state: "missed" }), block("09:00", "10:00", { state: "done" }), block("14:00", "15:00")]) {
      for (const key of ["ArrowDown", "ArrowUp"]) {
        const { pins, kept, shell } = await press(over, key)
        expect(pins).toEqual([])
        expect(kept).toBe(true)
        expect(shell().selected?.key).toBe(over.key)
        cleanup()
      }
    }
  })
  it("a move refused late closes the card only if it's still that block's", async () => {
    // 24 Dec, the audit: it closed whichever card you had opened since
    const [essay, reading] = [block("16:00", "17:00"), { ...block("19:00", "20:00"), key: `T6@${TODAY}T19:00`, item_id: 6, title: "Reading" } as Block]
    for (const [since, stays] of [[reading, reading.key], [null, null]] as const) {
      let answer = (_: unknown) => {}
      const page = await open({ blocks: [essay, reading], answers: { pin: () => new Promise((go) => (answer = go)) } })
      act(() => page.shell().select(essay))
      fireEvent.keyDown(document.body, { key: "ArrowDown" })
      await act(() => new Promise((r) => setTimeout(r, 10)))
      expect(page.shell().selected?.start).toBe(`${TODAY}T16:15`)
      if (since) act(() => page.shell().select(since))
      act(() => answer(refused("That time is in the past")))
      await act(() => new Promise((r) => setTimeout(r, 20)))
      expect(page.shell().selected?.key ?? null).toBe(stays)
      cleanup()
    }
  })
  it("the one you're in still moves", async () => {
    expect((await press(block("14:30", "15:30"), "ArrowUp")).pins).toHaveLength(1)
  })
})

describe("days that can't be read", () => {
  it("say so, and read again when asked", async () => {
    let down = true
    const page = await open({ answers: { calendar: (a: Asked) => (down ? refused("Something went wrong inside Friday.", 500) : calendar(a)) } })
    const said = await screen.findByText("Couldn’t read these days.")
    down = false
    fireEvent.click(within(said.closest(".fr-panel") as HTMLElement).getByRole("button", { name: "Try again" }))
    await waitFor(() => expect(document.querySelector('[data-tour="calendar"]')).not.toBeNull())
    expect(screen.queryByText("Couldn’t read these days.")).toBeNull()
    expect(page.asked.filter((a) => a.name === "calendar").length).toBeGreaterThan(1)
  })
  // (the words that they're being read, after a second, are below)
  it("say nothing of that while they're on their way", async () => {
    await open({ answers: { calendar: never } })
    expect(screen.queryByText("Couldn’t read these days.")).toBeNull()
  })
})

// 24 Dec, the user's answer: while its days loaded the calendar was an empty box, and the days then came all at once
describe("days on their way", () => {
  const panel = () => document.querySelector<HTMLElement>(".fr-panel[aria-busy]") as HTMLElement
  const heads = () => [...document.querySelectorAll<HTMLElement>(".fr-panel [data-drop-day]")]
  const shapes = (within: ParentNode = document) => within.querySelectorAll(".fr-soon").length
  const words = () => document.querySelector(".fr-reading")?.textContent ?? null
  const later = (ms: number) => act(() => new Promise((r) => setTimeout(r, ms)))
  /** An answer given when the test says, and at once from then on (reads wait their turn, a few at a time). */
  const holding: (() => Promise<void>)[] = []
  afterEach(async () => { for (const give of holding.splice(0)) await give() }) // prettier-ignore
  const held = <T,>(answer: (a: Asked) => T) => {
    const waiting: (() => void)[] = []
    let given = false
    const ask = (a: Asked) => (given ? answer(a) : new Promise<T>((go) => waiting.push(() => go(answer(a)))))
    const give = async () => {
      given = true
      for (const go of waiting.splice(0)) go()
      await later(40)
    }
    holding.push(give) // one left held by a test that failed kept its turn, and the next ten failed too (27 Dec)
    return { ask, give }
  }

  it("have their dates and hours at once, and quiet shapes where things will be, whichever half is late", async () => {
    for (const answers of [{ calendar: never }, { plan: never }, { calendar: never, plan: never, settings: { sleep: { mon: { bedtime: "23:00", wake: "06:00", margin_min: 15 } } } }]) {
      await open({ answers })
      expect(heads().map((h) => h.dataset.dropDay)).toEqual(Array.from({ length: 7 }, (_, i) => addDays("2026-12-19", i)))
      expect(heads()[3].textContent).toBe("22Tue")
      expect(screen.getByText("12pm")).toBeTruthy() // the hours, at the left
      expect(shapes()).toBe(21)
      expect(panel().querySelectorAll(".fr-soon:not([aria-hidden])")).toHaveLength(0)
      expect(words(), "not for what comes in a moment").toBe("")
      cleanup()
    }
  })

  it.each([[7, "Reading your week…"], [3, "Reading your days…"], [1, "Reading your day…"], ["month", "Reading your month…"]] as const)("say they're being read only after a second: view %s", async (view, said) => {
    await open({ view, answers: { calendar: never } })
    await later(700)
    expect(words()).toBe("")
    await later(400)
    expect(words()).toBe(said)
    expect(document.querySelector(".fr-reading")?.getAttribute("role")).toBe("status")
    // over the calendar as every bar floating there is, with an edge (25 Dec: in a month's page it hid half of a "31")
    expect(document.querySelector(".fr-reading > span")?.className).toBe("fr-float")
  })

  it("come into the calendar that's there: the same panel, dates and place", async () => {
    const days = held((a) => calendar(a))
    const block = { key: `T5@${TODAY}T16:00`, item_id: 5, title: "Essay", start: `${TODAY}T16:00`, end: `${TODAY}T17:00`, cost: {} } as Block
    await open({ blocks: [block], answers: { calendar: days.ask } })
    const [box, dates] = [panel(), heads()]
    box.scrollTop = 120
    expect(document.querySelector("[data-block-key]")).toBeNull()
    await days.give()
    await waitFor(() => expect(document.querySelector("[data-block-key]")).not.toBeNull())
    expect([shapes(), words()]).toEqual([0, null])
    expect(document.querySelector('[data-tour="calendar"]')).toBe(box)
    expect(box.scrollTop).toBe(120)
    expect(heads()).toEqual(dates)
    expect(box.getAttribute("aria-busy")).toBe("false")
  })

  it("so do another week's, turned to", async () => {
    const days = held((a) => calendar(a))
    const page = await open({ answers: { calendar: (a: Asked) => (a.params.get("start") === "2026-12-18" ? calendar(a) : days.ask(a)) } })
    const box = document.querySelector<HTMLElement>('[data-tour="calendar"]') as HTMLElement
    box.scrollTop = 200
    const hours = () => [...box.querySelectorAll(".tnum")].map((t) => t.textContent).filter((t) => /^\d+[ap]m$/.test(t ?? ""))
    const was = hours()
    act(() => page.shell().setPlace({ view: 7, first: "2026-12-29" }))
    await later(30)
    expect(panel()).toBe(box)
    expect([shapes(), box.scrollTop]).toEqual([21, 200])
    expect(hours(), "the hours as they were").toEqual(was)
    await days.give()
    await waitFor(() => expect([shapes(), box.scrollTop]).toEqual([0, 200]))
  })

  it("leave the day view's side its room, and hold still for a hand on them", async () => {
    window.innerWidth = 1600
    await open({ view: 1, answers: { calendar: never } })
    const loading = panel().style.marginRight
    expect(panel().querySelector("[data-top-min]"), "nothing is dropped on a day not there yet").toBeNull()
    expect((panel().querySelector(".fr-soon")?.parentElement?.parentElement as HTMLElement).style.pointerEvents, "nor made").toBe("none")
    cleanup()
    await open({ view: 1 })
    expect(panel().style.marginRight).toBe(loading)
  })

  // 25 Dec, the width check at 390: a break's day whose plan was on its way left 340 px for its list, which wasn't drawn,
  // and 26 for the hours; at every other width the hours moved when the list came
  describe("on a break's day, with its list beside them", () => {
    const vacation = { id: 1, name: "Winter break", mode: "light", day_n: 1, days: 3, work_min: 120, keep_sleep: false, plan_meals: false, things: 0, ticked: 0 }
    const away = (a: Asked, mode = "light") => ({ ...calendar(a), days: calendar(a).days.map((d) => (d.date === TODAY ? { ...d, vacation: { ...vacation, mode } } : d)) })
    const list = { vacation_day: { date: TODAY, vacation, items: [] } }
    const lane = () => screen.queryByRole("region", { name: /the day's list$/ })
    const px = (el: HTMLElement, side: "width" | "marginRight") => parseFloat(el.style[side])
    const drawn = () => ({ list: lane() && px(lane() as HTMLElement, "width"), hours: px(panel(), "marginRight") }) // the list's width, and what the hours leave at their right
    afterEach(() => localStorage.removeItem("friday-split-break-day"))

    it("on a phone it's not beside them: the break's line opens it", async () => {
      window.innerWidth = 390
      await open({ view: 1, answers: { calendar: away, ...list } })
      expect(drawn()).toEqual({ list: null, hours: 12 })
      expect(screen.getByRole("button", { name: /^Winter break: / })).toBeTruthy()
    })

    it.each([600, 640, 720, 1000, 1440, 1600])("the list is there before the plan, and nothing moves when that comes: %d wide", async (width) => {
      window.innerWidth = width
      const plan = held(() => ({ plan_id: 1, blocks: [], fixed: [], sessions: [], day_hours: {} }))
      await open({ view: 1, answers: { calendar: away, plan: plan.ask, ...list } })
      expect(panel().getAttribute("aria-busy")).toBe("true")
      const before = drawn()
      expect(before.list, "the list, before the plan").toBeGreaterThan(200)
      expect(before.hours, "the hours end where the list starts").toBe(Number(before.list) + 24)
      expect(before.list, "and keep their share").toBeLessThanOrEqual(0.6 * width)
      await plan.give()
      await waitFor(() => expect(panel().getAttribute("aria-busy")).toBe("false"))
      expect(drawn()).toEqual(before)
    })

    it("is as wide as you left it, from the first moment", async () => {
      localStorage.setItem("friday-split-break-day", "0.5")
      await open({ view: 1, answers: { calendar: away, plan: never, ...list } })
      const kept = drawn()
      expect(kept.list).toBeGreaterThan(200)
      expect(kept.hours).toBe(Number(kept.list) + 24)
      fireEvent.keyDown(screen.getByRole("separator", { name: /between your hours and the list/ }), { key: "ArrowLeft" })
      const wider = drawn()
      expect(wider.list).toBeGreaterThan(Number(kept.list))
      expect(wider.hours, "and moved, the hours go with it").toBe(Number(wider.list) + 24)
      cleanup()
      localStorage.removeItem("friday-split-break-day")
      await open({ view: 1, answers: { calendar: away, plan: never, ...list } })
      expect(drawn().list).toBeLessThan(Number(kept.list))
    })

    it("says which break it is while its list is read, and not that there's nothing to do", async () => {
      const read = held(() => ({ date: TODAY, vacation, items: [] }))
      await open({ view: 1, answers: { calendar: away, vacation_day: read.ask } })
      expect(lane()?.getAttribute("aria-label")).toMatch(/^Winter break, /)
      expect(lane()?.textContent).toContain("Winter break · day 1 of 3")
      expect(lane()?.textContent).toContain("Reading the day’s list…")
      expect(lane()?.textContent).not.toMatch(/Nothing to do|Not on a break/)
      await read.give()
      await waitFor(() => expect(lane()?.textContent).toContain("Nothing to do today"))
      expect(lane()?.textContent).not.toContain("Reading the day’s list…")
    })

    it("a list that can't be read says so, under its break's name", async () => {
      await open({ view: 1, answers: { calendar: away, vacation_day: () => refused("Something went wrong inside Friday.", 500) } })
      await waitFor(() => expect(lane()?.textContent).toContain("couldn’t be read"))
      expect(lane()?.textContent).toContain("Winter break · day 1 of 3")
      expect(lane()?.textContent).not.toMatch(/Nothing to do|Not on a break|Reading/)
    })

    it("follows the window's width", async () => {
      await open({ view: 1, answers: { calendar: away, plan: never, ...list } })
      const wide = drawn()
      const to = (width: number) => ((window.innerWidth = width), window.dispatchEvent(new Event("resize")))
      to(600)
      await waitFor(() => expect(drawn().list).toBeLessThan(Number(wide.list)))
      expect(drawn().hours).toBe(Number(drawn().list) + 24)
      expect(600 - drawn().hours, "room to read the hours").toBeGreaterThan(120)
      to(390) // a phone's now, held upright
      await waitFor(() => expect(drawn()).toEqual({ list: null, hours: 12 }))
      to(1600)
      await waitFor(() => expect(drawn()).toEqual(wide))
    })

    it("leaves an Off day, and the days with none, all their room", async () => {
      window.innerWidth = 390
      for (const answers of [{ calendar: (a: Asked) => away(a, "off"), plan: never }, { calendar, plan: never }]) {
        await open({ view: 1, answers: { ...answers, ...list } })
        expect(lane()).toBeNull()
        expect(panel().style.marginRight).toBe("12px")
        cleanup()
      }
    })
  })

  it("in the month, each day its shapes, till the month is there", async () => {
    const days = held((a) => calendar(a))
    await open({ view: "month", answers: { calendar: days.ask } })
    expect(screen.getByRole("button", { name: /Tuesday, December 22/ })).toBeTruthy()
    expect(shapes(document.querySelector(`[data-drop-day="${TODAY}"]`) as HTMLElement)).toBeGreaterThan(0)
    await days.give()
    await waitFor(() => expect([shapes(), words()]).toEqual([0, null])) // the months beside it too
  })

  it("can't be read: no shapes breathing over it", async () => {
    await open({ answers: { calendar: () => refused("Something went wrong inside Friday.", 500) } })
    await screen.findByText("Couldn’t read these days.")
    expect([shapes(), words()]).toEqual([0, null])
  })

  it("hold still for someone who asked for less motion", () => {
    const css = readFileSync(join(__dirname, "../theme/friday.css"), "utf8")
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{[^@]*\.fr-soon \{ animation: none; \}/)
  })
})

describe("whose clock the page follows", () => {
  it("Friday's, from an answer just given", async () => {
    await open({ answers: { calendar: (a: Asked) => calendar(a, `${TODAY}T17:30`) } })
    expect(nowMin()).toBe(toMin(`${TODAY}T17:30`))
  })
  it("not a kept copy's, from when it was read, with Friday away", async () => {
    const kept = (body: unknown) => () => new Response(JSON.stringify(body), { headers: { "content-type": "application/json", "x-friday-offline": "1" } })
    const plan = { plan_id: 1, blocks: [], fixed: [], sessions: [], day_hours: {} }
    await open({ answers: { items: kept([]), calendar: (a: Asked) => kept(calendar(a, `${TODAY}T08:00`))(), plan: kept(plan), status: kept(status), settings: kept({}), meals: kept({ on: false }), "*": kept([]) } })
    expect(document.querySelector('[data-tour="calendar"]')).not.toBeNull()
    expect(nowMin()).toBe(toMin(NOW))
  })
  it("nor an answer remembered from earlier, coming back to the page", async () => {
    const page = await open({ view: 1 })
    act(() => page.shell().setPlace({ view: 7, first: null }))
    await act(() => new Promise((r) => setTimeout(r, 20)))
    vi.setSystemTime(new Date(2026, 11, 22, 16, 0)) // an hour on, the day read at 3pm shown again
    act(() => page.shell().setPlace({ view: 1, first: null }))
    await act(() => new Promise((r) => setTimeout(r, 20)))
    expect(nowMin()).toBe(toMin(`${TODAY}T16:00`))
  })
})
