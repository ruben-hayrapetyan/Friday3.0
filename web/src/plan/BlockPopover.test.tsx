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
import { whatIf } from "@/whatif/store"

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
  whatIf.stop()
  whatIf.here(false)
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

describe("what you chose for an event, undone", () => {
  it("shows the choice until Friday's own answer, then goes by that, and can be chosen again", async () => {
    const { server, sent, undone, client } = await openEvent()
    expect(chosen()).toEqual(["I'm going"])
    fireEvent.click(choice(/^Skip it/))
    await settle()
    expect(chosen(), "accepted, not read again yet").toEqual(["Skip it"])
    vi.setSystemTime(Date.now() + 1000)
    server.event = { ...EVENT, left_out: "skipped" } as Item
    await act(async () => void (await client.invalidateQueries()))
    await settle()
    expect(chosen()).toEqual(["Skip it"])
    await undone({ left_out: null }) // ⌘Z, the card open
    expect(chosen()).toEqual(["I'm going"])
    fireEvent.click(choice(/^Skip it/))
    await settle()
    expect(sent("event_choice")).toEqual([{ id: 20, choice: "skip" }, { id: 20, choice: "skip" }])
  })
  it("goes back even when undone before the page read the change", async () => {
    const { undone } = await openEvent()
    fireEvent.click(choice(/^Skip it/))
    await settle()
    await undone({})
    expect(chosen()).toEqual(["I'm going"])
  })
  it("holds through a read made before Friday had it", async () => {
    let answer = (_: unknown) => {}
    const { client } = await openEvent(EVENT, { event_choice: () => new Promise((go) => (answer = go)) })
    fireEvent.click(choice(/^Skip it/))
    vi.setSystemTime(Date.now() + 1000)
    await act(async () => void (await client.invalidateQueries())) // something else refreshed the page meanwhile
    await settle()
    expect(chosen()).toEqual(["Skip it"])
    answer(answered)
    await settle()
    expect(chosen()).toEqual(["Skip it"])
  })
  it("a to-do its time was for, too: the plan's own answer once it has one, then nothing once undone", async () => {
    const { undone, readAgain } = await openEvent({ ...EVENT, left_out: "through" } as Item)
    fireEvent.click(screen.getByRole("button", { name: "Pick a to-do" }))
    fireEvent.click(screen.getByRole("button", { name: /^Essay/ }))
    await settle()
    expect(screen.getByText("Time for Essay")).toBeTruthy()
    // read before the plan it makes: where the old plan has the essay isn't what came of it
    await readAgain({ left_out: "through", holds: { id: 5, title: "Essay", elsewhere: "2026-12-23T10:00" } } as Partial<Item>)
    expect(screen.getByText("Friday tries it here first; any work can have the rest.")).toBeTruthy()
    await undone({ left_out: "through", holds: { id: 5, title: "Essay", here: [`${DAY}T16:00`, `${DAY}T17:00`] } } as Partial<Item>)
    expect(screen.getByText(/^Planned here, 4pm–5pm/)).toBeTruthy()
    await undone({ left_out: "through" })
    expect(screen.queryByText("Time for Essay")).toBeNull()
  })
})

// 24 Dec: a project is planned by its steps, so time held for it held nothing, unsaid; Friday refuses it now.
describe("what an event's time can be for", () => {
  const items = [
    { id: 5, title: "Thesis draft", when: "window", status: "todo", preset: "Project", parent_id: null, remaining_min: 240, due: null },
    { id: 6, title: "Outline", when: "window", status: "todo", parent_id: 5, remaining_min: 60, due: null },
    { id: 7, title: "Intro", when: "window", status: "done", parent_id: 5, remaining_min: 0, due: null },
    { id: 8, title: "Poster", when: "window", status: "todo", preset: "Project", parent_id: null, remaining_min: 90, due: null },
  ]
  const offered = () => screen.getAllByRole("button", { name: / left$/ }).map((b) => b.textContent)
  it("a project's steps, each saying whose it is, and a project with none, but never one made of steps", async () => {
    await openEvent({ ...EVENT, title: "Thesis draft hour", left_out: "through" } as Item, { items })
    expect(screen.queryByText(/^Is this time for/)).toBeNull() // not the project its name suggests
    fireEvent.click(screen.getByRole("button", { name: "Pick a to-do" }))
    expect(offered()).toEqual(["OutlineThesis draft1h left", "Poster1h 30m left"])
    fireEvent.change(screen.getByLabelText("Find a task"), { target: { value: "thesis" } }) // found by its project's name
    expect(offered()).toEqual(["OutlineThesis draft1h left"])
  })
})

describe("an event's color, from its card", () => {
  const colorSaid = () => screen.getByRole("button", { name: /^Color: / }).getAttribute("aria-label")
  const pick = (name: string) => {
    if (!screen.queryByRole("radio", { name })) fireEvent.click(screen.getByRole("button", { name: /^Color: / }))
    fireEvent.click(screen.getByRole("radio", { name }))
  }
  it("shows on the calendar with the card, before Friday answers", async () => {
    await openEvent(EVENT, { edit: never })
    expect(calendar()).toBe("Lecture: automatic, on")
    pick("Ochre")
    await settle()
    expect(calendar()).toBe("Lecture: yellow, on")
    expect(colorSaid()).toBe("Color: Ochre")
  })
  it("goes back in both when Friday refuses it, and when it's undone", async () => {
    await openEvent(EVENT, { edit: () => refused("Friday couldn't save that", 500) })
    pick("Ochre")
    await settle()
    expect([calendar(), colorSaid()]).toEqual(["Lecture: automatic, on", "Color: Unmarked"])
    cleanup()
    const { undone } = await openEvent()
    pick("Ochre")
    await settle()
    expect(colorSaid()).toBe("Color: Ochre")
    await undone({})
    expect(colorSaid()).toBe("Color: Unmarked")
  })
})

// 24 Dec, the audit: a birthday's card said "Work keeps off its time", though it takes none: skipping it changed nothing
describe("a whole-day event's choices", () => {
  const BIRTHDAY = { ...EVENT, id: 22, title: "Sam's birthday", start: FROM, end: TO, blocks_time: false } as unknown as Item
  const choices = () => screen.queryByRole("radiogroup", { name: "What you'll do in its time" })
  it("aren't offered, as it takes no time from work", async () => {
    await openEvent(BIRTHDAY)
    expect(screen.getByText("Sam's birthday")).toBeTruthy()
    expect(choices()).toBeNull()
    cleanup()
    await openEvent({ ...BIRTHDAY, left_out: "free" } as unknown as Item) // marked free in its calendar
    expect(choices()).toBeNull()
  })
  // 24 Dec, the user's answer: skipped, one that kept its day from work said nothing of it: no way back on its card but
  // Undo, and not crossed out
  const FAIR = { ...BIRTHDAY, title: "Career fair", blocks_time: true } as unknown as Item
  const SKIPPED = { ...FAIR, blocks_time: false, left_out: "skipped" } as unknown as Item
  const row = () => screen.queryByRole("group", { name: "Whether you're going" })
  const press = (name: string) => fireEvent.click(within(row() as HTMLElement).getByRole("button", { name }))
  it("are two on one that keeps its day from work: going, or skipping it, each with the way back", async () => {
    const { sent, readAgain, undone } = await openEvent(FAIR)
    expect(choices()).toBeNull()
    expect(row()?.textContent).toBe("You're going.Skip it")
    press("Skip it")
    expect(row()?.textContent, "at once").toBe("You're skipping it.I'm going")
    await settle()
    expect(sent("event_choice")).toEqual([{ id: 22, choice: "skip" }])
    expect(calendar(), "crossed out with the card").toBe("Career fair: automatic, skipped")
    await readAgain({ blocks_time: false, left_out: "skipped" } as unknown as Partial<Item>)
    expect(row()?.textContent).toBe("You're skipping it.I'm going")
    await undone(FAIR)
    expect(row()?.textContent).toBe("You're going.Skip it")
  })
  it("one you're skipping says so whenever it's opened, and I'm going is one change", async () => {
    const { sent, readAgain } = await openEvent(SKIPPED)
    expect(row()?.textContent).toBe("You're skipping it.I'm going")
    press("I'm going")
    expect(row()?.textContent).toBe("You're going.Skip it")
    await settle()
    expect(sent("event_choice")).toEqual([{ id: 22, choice: "going" }])
    expect(calendar()).toBe("Career fair: automatic, on")
    await readAgain({ blocks_time: true, left_out: null } as unknown as Partial<Item>)
    expect(row()?.textContent).toBe("You're going.Skip it")
  })
  it("goes back when Friday refuses it", async () => {
    await openEvent(SKIPPED, { event_choice: () => refused("Friday couldn't save that", 500) })
    press("I'm going")
    await settle()
    expect(row()?.textContent).toBe("You're skipping it.I'm going")
    expect(calendar()).toBe("Career fair: automatic, skipped")
  })
  it("in What if it's only tried, and pressed back there's nothing left to try", async () => {
    whatIf.start()
    whatIf.here(true)
    const { sent } = await openEvent(FAIR)
    press("Skip it")
    await settle()
    expect(whatIf.get().changes).toEqual([{ command: "event_choice", input: { id: 22, choice: "skip" } }])
    expect(row()?.textContent).toBe("You're skipping it.I'm going")
    press("I'm going")
    await settle()
    expect(whatIf.get().changes).toEqual([])
    expect(row()?.textContent).toBe("You're going.Skip it")
    expect(sent("event_choice")).toEqual([])
  })
  it("an optional one keeps its three: which Friday may give to work is asked there", async () => {
    await openEvent({ ...FAIR, optional: true, going: false } as unknown as Item)
    expect(row()).toBeNull()
    expect(choices()).toBeTruthy()
  })
  it("go from any event's open card once it's hidden, and come back once, with one of each part", async () => {
    const { readAgain } = await openEvent()
    for (const left_out of ["calendar", null, "skipped", "calendar", null] as unknown as Item["left_out"][]) {
      await readAgain({ left_out })
      expect(screen.queryAllByRole("radiogroup", { name: "What you'll do in its time" }), `left out: ${left_out}`).toHaveLength(left_out === ("calendar" as unknown) ? 0 : 1)
      expect(screen.getAllByRole("button", { name: /^Color: / })).toHaveLength(1)
    }
  })
})

describe("an optional event's choices", () => {
  const GYM = { ...EVENT, id: 21, title: "Gym", optional: true, going: false, gives_way_to: "Essay" } as unknown as Item
  it("going, or not after all, is one change, so one undo takes it back", async () => {
    const { sent } = await openEvent(GYM)
    expect(chosen()).toEqual([])
    fireEvent.click(choice(/^I'm going/))
    await settle()
    expect(calendar(), "no longer asking Skip?").toBe("Gym: automatic, on")
    expect([sent("event_choice"), sent("event_keep")]).toEqual([[{ id: 21, choice: "going" }], []])
    cleanup()
    const kept = await openEvent({ ...GYM, going: true, gives_way_to: null } as unknown as Item)
    expect(chosen()).toEqual(["I'm going"])
    fireEvent.click(choice(/^Work through it/))
    await settle()
    expect([kept.sent("event_choice"), kept.sent("event_keep")]).toEqual([[{ id: 21, choice: "through" }], []])
  })
  it("Let Friday decide gives it back, and undone, it's yours again", async () => {
    const { sent, undone } = await openEvent({ ...GYM, going: true, gives_way_to: null } as unknown as Item)
    fireEvent.click(screen.getByRole("button", { name: "Let Friday decide" }))
    await settle()
    expect(sent("event_keep")).toEqual([{ id: 21, going: false }])
    expect(chosen(), "at once").toEqual([])
    await undone({ going: false } as unknown as Partial<Item>)
    expect(chosen()).toEqual([])
    await undone({ going: true } as unknown as Partial<Item>)
    expect(chosen()).toEqual(["I'm going"])
  })
})

// 24 Dec, the audit: marked done, a planned block's card still said "Planned · Friday decides" and offered Pin here and
// Might not happen, which Friday then refused
describe("a finished to-do's card", () => {
  const openDone = async (status_: string, pinned?: string) => {
    const page = onePage(DAY, <BlockPopover />, { status, settings: {}, item: { item: { ...ESSAY, status: status_ }, progress: [] } })
    act(() => page.shell().select({ ...BLOCK, pinned } as Block))
    await settle()
  }
  const buttons = () => ["Open again", "Delete", "Pin here", "Unpin", "Unlock", "Might not happen"].filter((name) => screen.queryByRole("button", { name }))
  it("offers to open it again, or delete it, and nothing to plan", async () => {
    for (const pinned of [undefined, "preferred", "locked"]) {
      await openDone("done", pinned)
      expect(buttons(), String(pinned)).toEqual(["Open again", "Delete"])
      expect(screen.queryByText(/^Planned · |^Pinned here|^Locked · /)).toBeNull()
      cleanup()
    }
  })
  it("one still to do has them", async () => {
    await openDone("todo")
    expect(buttons()).toEqual(["Delete", "Pin here", "Might not happen"])
    expect(screen.getByText(/^Planned · /)).toBeTruthy()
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
  // 24 Dec, the audit: "1h left" above "Done so far 20m", which left out the 40 minutes under way
  it("its Done so far counts the sitting under way too", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] })
    vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
    const so_far = () => screen.queryByText("Done so far")?.nextElementSibling
    await openCard({ timer: timer(9, 60) })
    expect(so_far()).toBeUndefined() // another's timer, and nothing done of this one
    cleanup()
    await openCard({ timer: timer(5, 30) })
    expect(so_far()?.textContent).toBe("30m")
    expect((so_far()?.lastElementChild?.firstElementChild as HTMLElement).style.width).toBe("25%")
    await act(async () => void vi.advanceTimersByTime(30 * 60_000))
    expect(so_far()?.textContent).toBe("1h")
  })
})

describe("a title with no spaces, a long address", () => {
  it("wraps inside the card", async () => {
    const title = `https://example.com/${"a".repeat(120)}`
    await openCard({}, title)
    const card = document.querySelector(".fr-block-card") as HTMLElement
    expect(within(card).getByText(title).style.overflowWrap).toBe("anywhere")
  })
})

describe("an event's choice while trying What if", () => {
  const GYM = { ...EVENT, id: 21, title: "Gym", optional: true, going: true, gives_way_to: null } as unknown as Item
  const trying = async (event: Item = EVENT) => {
    const page = await openEvent(event, { whatif_ready: {} })
    act(() => (whatIf.start(), whatIf.here(true)))
    return { ...page, tried: () => whatIf.get().changes.map((c) => [c.command, c.input]) }
  }
  const press = async (what: HTMLElement) => {
    fireEvent.click(what)
    await settle()
  }
  it("is tried, not saved, and the card shows it", async () => {
    const { sent, tried } = await trying()
    expect(chosen()).toEqual(["I'm going"])
    await press(choice(/^Skip it/))
    expect(chosen()).toEqual(["Skip it"])
    await press(choice(/^Work through it/))
    expect(chosen()).toEqual(["Work through it"])
    expect(tried()).toEqual([["event_choice", { id: 20, choice: "through" }]])
    expect(sent("event_choice")).toEqual([])
  })
  it("back to what it really is, there's nothing left to try", async () => {
    const { sent, tried } = await trying()
    await press(choice(/^Skip it/))
    await press(choice(/^I'm going/))
    expect([chosen(), tried(), sent("event_choice")]).toEqual([["I'm going"], [], []])
  })
  it("taken out in the panel or by ⌘Z, the card says what's so", async () => {
    await trying()
    await press(choice(/^Skip it/))
    act(() => whatIf.remove(0))
    expect(chosen()).toEqual(["I'm going"])
    await press(choice(/^Work through it/))
    act(() => void whatIf.undoLast())
    expect(chosen()).toEqual(["I'm going"])
  })
  it("Let Friday decide on an optional event is tried the same way, and yours again when pressed back", async () => {
    const { sent, tried } = await trying(GYM)
    await press(screen.getByRole("button", { name: "Let Friday decide" }))
    expect([chosen(), tried()]).toEqual([[], [["event_keep", { id: 21, going: false }]]])
    await press(choice(/^I'm going/))
    expect([chosen(), tried(), sent("event_keep")]).toEqual([["I'm going"], [], []])
  })
  it("one Friday decides on, tried as going, can be left to Friday again from the card", async () => {
    const { tried } = await trying({ ...GYM, going: false, gives_way_to: "Essay" } as unknown as Item)
    expect(chosen()).toEqual([])
    await press(choice(/^I'm going/))
    expect([chosen(), tried()]).toEqual([["I'm going"], [["event_choice", { id: 21, choice: "going" }]]])
    await press(screen.getByRole("button", { name: "Let Friday decide" }))
    expect([chosen(), tried()]).toEqual([[], []])
  })
  it("What if left, the card is the real event's again", async () => {
    await trying()
    await press(choice(/^Skip it/))
    act(() => whatIf.stop())
    expect(chosen()).toEqual(["I'm going"])
  })
})

// 24 Dec, the audit. A press with the mouse closes the card first, so another opens anew; with the keyboard the same
// card goes on to the next thing.
describe("the card gone on to another thing with the keyboard", () => {
  const go = async (page: { shell: () => { select: (b: Block) => void } }, to: Block) => {
    act(() => page.shell().select(to))
    await settle()
  }
  const EVENTS: Record<string, Item> = { "20": EVENT, "21": { ...EVENT, id: 21, title: "Gym", start: `${DAY}T18:00`, end: `${DAY}T19:00` } as Item }
  const cardOf = (e: Item) => ({ key: `F${e.id}`, item_id: e.id, title: e.title, start: e.start as string, end: e.end as string }) as Block
  it("has only its own choices, which change it and nothing else", async () => {
    // "Skip it" from the first event's card stayed on top, and skipped the first
    const page = await openEvent(EVENT, { item: ({ params }: { params: URLSearchParams }) => ({ item: EVENTS[params.get("id") as string] ?? ESSAY, progress: [] }) })
    await go(page, cardOf(EVENTS["21"]))
    expect(screen.getAllByRole("radiogroup")).toHaveLength(1)
    fireEvent.click(choice(/^Skip it/))
    await settle()
    expect(page.sent("event_choice")).toEqual([{ id: 21, choice: "skip" }])
    await go(page, BLOCK)
    expect(screen.queryAllByRole("radiogroup")).toHaveLength(0) // a to-do's card has none
    await go(page, cardOf(EVENT))
    expect(screen.getAllByRole("radiogroup")).toHaveLength(1)
  })
  it("a second sitting's times are its own, and what's saved is", async () => {
    // the first's stayed in the boxes, and Save wrote them on the second
    const sitting = (from: string, to: string) => ({ key: `S5@${DAY}T${from}`, item_id: 5, title: "Essay", start: `${DAY}T${from}`, end: `${DAY}T${to}`, cost: {} }) as Block
    const page = onePage(DAY, <BlockPopover />, { status, settings: {}, item: { item: ESSAY, progress: [] }, sitting_edit: answered })
    await go(page, sitting("09:00", "10:00"))
    fireEvent.click(screen.getByRole("button", { name: "Change when you worked" }))
    await go(page, sitting("12:00", "14:00"))
    const change = screen.queryByRole("button", { name: "Change when you worked" })
    expect(change, "its own times aren't being changed yet").not.toBeNull()
    fireEvent.click(change as HTMLElement)
    expect(["Started", "Stopped"].map((l) => (screen.getByLabelText(l) as HTMLInputElement).value)).toEqual(["12pm", "2pm"])
    fireEvent.click(screen.getByRole("button", { name: "Save" }))
    await settle()
    expect(page.asked.filter((a) => a.name === "sitting_edit").map((a) => a.body)).toEqual([{ id: 5, start: `${DAY}T12:00`, end: `${DAY}T14:00`, new_start: `${DAY}T12:00`, new_end: `${DAY}T14:00` }])
  })
})

describe("an answer that comes after you've gone on to another card", () => {
  // 24 Dec, the audit: "Remove this sitting" answered late closed whatever card was open by then
  const sitting = (from: string) => ({ key: `S5@${DAY}T${from}:00`, item_id: 5, title: "Essay", start: `${DAY}T${from}:00`, end: `${DAY}T${from}:30`, cost: {} }) as Block
  async function late(press: () => void, command: string) {
    let answer = (_: unknown) => {}
    const page = onePage(DAY, <BlockPopover />, { status, settings: {}, item: { item: ESSAY, progress: [] }, [command]: () => new Promise((go) => (answer = go)) })
    act(() => page.shell().select(sitting("09")))
    await settle()
    press()
    await settle()
    return { ...page, answer: async () => (act(() => answer(answered)), await settle()) }
  }
  const remove = () => fireEvent.click(screen.getByRole("button", { name: "Remove this sitting" }))
  const save = () => (fireEvent.click(screen.getByRole("button", { name: "Change when you worked" })), fireEvent.click(screen.getByRole("button", { name: "Save" })))
  for (const [press, command] of [[remove, "sitting_delete"], [save, "sitting_edit"]] as const) {
    it(`leaves it open (${command}), one of the same to-do's too`, async () => {
      const { shell, answer } = await late(press, command)
      act(() => shell().select(sitting("12")))
      await answer()
      expect(shell().selected?.key).toBe(sitting("12").key)
    })
    it(`closes its own, as ever (${command})`, async () => {
      const { shell, answer } = await late(press, command)
      await answer()
      expect(shell().selected).toBeNull()
    })
  }
})

describe("when an event is, on its card", () => {
  // 24 Dec, the audit: a holiday's said "12am–12am", and a trip from Friday 5pm to Sunday 2pm "5pm–2pm"
  const said = async (start: string, end: string) => {
    await openEvent({ ...EVENT, start, end } as Item)
    const line = screen.getByText("Lecture").nextElementSibling?.textContent
    cleanup()
    return line
  }
  it("a whole day is all day, several to the last of them", async () => {
    expect(await said("2026-10-19T00:00", "2026-10-20T00:00")).toBe("Mon, Oct 19 · all day")
    expect(await said("2026-10-19T00:00", "2026-10-24T00:00")).toBe("Mon, Oct 19 to Fri, Oct 23 · all day")
  })
  it("one that ends a day or more on says the day it ends", async () => {
    expect(await said("2026-10-23T17:00", "2026-10-25T14:00")).toBe("Fri, Oct 23 · 5pm–Sun, Oct 25, 2pm")
    expect(await said("2026-10-23T17:00", "2026-10-24T17:00")).toBe("Fri, Oct 23 · 5pm–Sat, Oct 24, 5pm")
  })
  it("any other its two times, past midnight too", async () => {
    expect(await said("2026-10-23T17:00", "2026-10-23T18:30")).toBe("Fri, Oct 23 · 5pm–6:30pm")
    expect(await said("2026-10-23T22:00", "2026-10-24T01:00")).toBe("Fri, Oct 23 · 10pm–1am")
    expect(await said("2026-10-23T00:00", "2026-10-23T09:00")).toBe("Fri, Oct 23 · 12am–9am")
  })
})

describe("the card of time gone by", () => {
  // 24 Dec, the audit: a piece you had timed said "Planned · Friday decides" and offered to pin the work back there
  const past = async (state: Block["state"], extra: Partial<Block> = {}) => {
    const page = onePage(DAY, <BlockPopover />, { status, settings: {}, item: { item: ESSAY, progress: [] }, drop: answered })
    act(() => page.shell().select({ ...BLOCK, ...extra, state }))
    await settle()
    return page
  }
  const card = () => document.querySelector(".fr-block-card") as HTMLElement
  it("offers nothing that plans or deletes it, whatever became of it, pinned there or not", async () => {
    for (const state of ["timed", "gone", "missed", "done"] as const)
      for (const pinned of [undefined, "preferred", "locked"] as const) {
        const { asked } = await past(state, { pinned })
        expect(card().textContent, `${state} ${pinned}`).not.toMatch(/Friday decides|Pin here|Pinned here|Unpin|Unlock|Locked|Might not happen|Delete|Try elsewhere|Double-click its time/)
        fireEvent.keyDown(window, { key: "Backspace" })
        await settle()
        expect(asked.filter((a) => a.name === "drop"), state).toEqual([])
        cleanup()
      }
  })
  it("says what became of it", async () => {
    for (const [state, words] of [["timed", "Timed · when you worked on it"], ["gone", "Past · deleted or skipped"], ["missed", "Missed · Friday planned it again"], ["done", "Past · counted as done"]] as const) {
      await past(state)
      expect(card().textContent).toContain(words)
      // its hours are the plan's, not a sitting's: there's no sitting of just those times to change
      expect(screen.queryByRole("button", { name: "Change when you worked" })).toBeNull()
      // the work can be started now, unless it was counted done, or its to-do deleted or skipped
      expect(!!screen.queryByRole("button", { name: /^Start/ }), state).toBe(state === "timed" || state === "missed")
      cleanup()
    }
  })
  it("one still to come can be pinned and deleted, as before", async () => {
    await past(undefined)
    expect(card().textContent).toContain("Planned · Friday decides")
    for (const name of ["Pin here", "Delete", "Might not happen"]) expect(screen.getByRole("button", { name })).toBeTruthy()
  })
})
