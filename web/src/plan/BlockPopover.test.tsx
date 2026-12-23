// @vitest-environment happy-dom
// The block's card with no server (23 Dec, the audit): a sitting's times put right across midnight, what you chose once
// it's undone, a color at once on the calendar, one change for one choice, and time that ticks for any timer.
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { never, onePage, refused } from "@/test/onePage"
import { BlockPopover, sittingSpan } from "./BlockPopover"
import { useShownPlan } from "./shown"

const DAY = "2026-12-22"
const [FROM, TO] = [`${DAY}T00:00`, "2026-12-23T00:00"]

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

const settle = () => act(() => new Promise((r) => setTimeout(r, 30)))
/** The calendar beside the card, as it draws an event: its color, whether it's off, and Friday's "Skip?". */
function Calendar() {
  const plan = useShownPlan(FROM, TO).data
  return <output>{(plan?.fixed ?? []).map((f) => `${f.title}: ${f.color ?? "automatic"}, ${f.left_out ?? "on"}${f.gives_way_to ? `, Skip? for ${f.gives_way_to}` : ""}`).join("; ")}</output>
}
const calendar = () => document.querySelector("output")?.textContent
const status = { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1 }
const answered = { command_id: 1, generation: 2, changes: null, preview: false, result: { message: "Saved" } }

const EVENT = { id: 20, title: "Lecture", when: "fixed", start: `${DAY}T16:00`, end: `${DAY}T17:00`, status: "todo", tags: [], event_kind: "class", left_out: null, holds: null, color: null, area: null, notes: "" } as unknown as Item
/** An event's card over the calendar; `server`: the event as Friday has it, changed by hand as a command would. */
async function openEvent(event: Item = EVENT, answers: Record<string, unknown> = {}) {
  const server = { event: { ...event }, planned: 1 } // planned: the change its plan has caught up to
  const page = onePage(
    DAY,
    <>
      <Calendar />
      <BlockPopover />
    </>,
    {
      status: () => ({ ...status, generation: 2, plan_generation: server.planned }),
      settings: {},
      items: [{ id: 5, title: "Essay", when: "window", status: "todo", remaining_min: 60, due: null }],
      item: () => ({ item: server.event, progress: [] }),
      plan: () => ({ plan_id: 1, generation: 1, blocks: [], fixed: [server.event], sessions: [], day_hours: {} }),
      event_choice: answered,
      event_hold: answered,
      event_keep: answered,
      edit: { ...answered, result: { item: event } },
      ...answers,
    },
  )
  act(() => page.shell().select({ key: `F${event.id}`, item_id: event.id, title: event.title, start: event.start as string, end: event.end as string } as Block))
  await settle()
  const sent = (name: string) => page.asked.filter((a) => a.name === name).map((a) => a.body)
  /** ⌘Z: Friday's event is `back`, and the page reads everything again (hooks/useCommand undoAll). */
  const undone = async (back: Partial<Item>) => {
    server.planned = 2
    await readAgain(back)
  }
  const readAgain = async (now: Partial<Item>) => {
    vi.setSystemTime(Date.now() + 2000)
    server.event = { ...event, ...now } as Item
    await act(async () => void (await page.client.invalidateQueries()))
    await settle()
  }
  return { ...page, server, sent, undone, readAgain }
}
const BLOCK = { key: `T5@${DAY}T14:00`, item_id: 5, title: "Essay", start: `${DAY}T14:00`, end: `${DAY}T16:00`, cost: {} } as Block
const ESSAY = { id: 5, title: "Essay", when: "window", status: "todo", amount: "fixed", duration_min: 120, done_min: 0, remaining_min: 120, firmness: "none", tags: [] }
/** A to-do's card, with these timers running. */
const openCard = async (timers: Partial<Schemas["StatusOut"]>, title = "Essay") => {
  const page = onePage(DAY, <BlockPopover />, { status: { ...status, ...timers }, settings: {}, item: { item: { ...ESSAY, title }, progress: [] } })
  act(() => page.shell().select({ ...BLOCK, title }))
  await settle()
  return page
}
const choice = (name: RegExp) => screen.getByRole("radio", { name })
const chosen = () => ["I'm going", "Work through it", "Skip it"].filter((n) => choice(new RegExp(`^${n}`)).getAttribute("aria-checked") === "true")

describe("a sitting's times put right", () => {
  const span = (start: string, end: string, from: string, to: string) => sittingSpan(start, end, from, to)
  it("go on the date they were, a start after midnight in one that crossed it", () => {
    expect(span("2026-12-21T23:30", "2026-12-22T01:00", "00:10", "01:00")).toEqual({ start: "2026-12-22T00:10", end: "2026-12-22T01:00" })
    expect(span("2026-12-21T23:30", "2026-12-22T01:00", "23:40", "01:00")).toEqual({ start: "2026-12-21T23:40", end: "2026-12-22T01:00" })
    expect(span("2026-12-21T23:30", "2026-12-22T01:00", "23:30", "00:20")).toEqual({ start: "2026-12-21T23:30", end: "2026-12-22T00:20" })
  })
  it("or the evening before, for one that began just past midnight", () => {
    expect(span("2026-12-22T00:20", "2026-12-22T02:00", "23:50", "02:00")).toEqual({ start: "2026-12-21T23:50", end: "2026-12-22T02:00" })
  })
  it("a timer forgotten all day, really started that night, stays on its day", () => {
    expect(span("2026-12-21T09:00", "2026-12-21T23:50", "21:30", "22:30")).toEqual({ start: "2026-12-21T21:30", end: "2026-12-21T22:30" })
  })
  it("one within a day moves within it, earlier or later than it was", () => {
    expect(span("2026-12-21T14:00", "2026-12-21T15:00", "13:30", "15:00")).toEqual({ start: "2026-12-21T13:30", end: "2026-12-21T15:00" })
    expect(span("2026-12-21T14:00", "2026-12-21T15:00", "16:00", "17:00")).toEqual({ start: "2026-12-21T16:00", end: "2026-12-21T17:00" })
  })

  const SITTING = { key: "S5@2026-12-21T23:30", item_id: 5, title: "Essay", start: "2026-12-21T23:30", end: `${DAY}T01:00` } as Block
  async function openSitting() {
    const page = onePage(DAY, <BlockPopover />, { status, settings: {}, item: { item: { id: 5, title: "Essay", when: "window", status: "todo", done_min: 90, amount: "open" }, progress: [] }, sitting_edit: answered })
    act(() => page.shell().select(SITTING))
    await settle()
    fireEvent.click(screen.getByRole("button", { name: "Change when you worked" }))
    const type = (label: string, text: string) => fireEvent.change(screen.getByLabelText(label), { target: { value: text } })
    const edits = () => page.asked.filter((a) => a.name === "sitting_edit").map((a) => a.body)
    return { ...page, type, edits }
  }
  it("are saved so from the card, by Return in a time box", async () => {
    const { type, edits } = await openSitting()
    type("Started", "12:10")
    fireEvent.keyDown(screen.getByLabelText("Started"), { key: "Enter" })
    await settle()
    expect(edits()).toEqual([{ id: 5, start: SITTING.start, end: SITTING.end, new_start: `${DAY}T00:10`, new_end: `${DAY}T01:00` }])
  })
  it("aren't saved by Return on Cancel, nor twice by Return on Save", async () => {
    const { edits } = await openSitting()
    for (const name of ["Cancel", "Save"]) fireEvent.keyDown(screen.getByRole("button", { name }), { key: "Enter" }) // its own click is the browser's
    await settle()
    expect(edits()).toEqual([])
    fireEvent.click(screen.getByRole("button", { name: "Save" }))
    await settle()
    expect(edits()).toHaveLength(1)
  })
})

describe("a to-do's card while it's timed", () => {
  const left = () => screen.getByTestId("estimate-text").textContent
  const timer = (item_id: number, minutes: number) => ({ item_id, title: `${item_id}`, elapsed_s: minutes * 60, started: `${DAY}T14:00` }) as unknown as Schemas["TimerOut"]
  it("counts its own timer, alongside another or not, and nobody else's", async () => {
    await openCard({ timer: timer(9, 60), alongside: [timer(5, 30)] })
    expect(left()).toBe("2h expected · 1h 30m left")
    cleanup()
    await openCard({ timer: timer(5, 45) })
    expect(left()).toBe("2h expected · 1h 15m left")
    cleanup()
    await openCard({ timer: timer(9, 60) })
    expect(left()).toBe("2h expected · 2h left")
  })
  it("goes on counting while the card is open, as the Now bar does", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] })
    vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
    await openCard({ timer: timer(5, 30) })
    expect(left()).toBe("2h expected · 1h 30m left")
    await act(async () => void vi.advanceTimersByTime(10 * 60_000))
    expect(left()).toBe("2h expected · 1h 20m left")
  })
})
