// @vitest-environment happy-dom
// 24 Dec, the user's answer: a change made in a repeating to-do's details shows at once, for this one, and a row under
// it asks how far it goes: "Just this one" / "From this one on". The second changes the later ones too; Undo takes back
// either. The server's part is tests/commands/test_this_one_or_later.py.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { undoLast } from "@/hooks/useCommand"
import { setDayStart } from "@/lib/dayStart"
import { onePage, refused } from "@/test/onePage"
import { TodoDetail } from "./TodoDetail"

const TODAY = "2026-12-24" // a Thursday
const laundry = (more: Partial<Item> = {}) =>
  ({ id: 7, title: "Laundry", status: "todo", when: "anytime", preset: "Errand", area: null, amount: "fixed", duration_min: 60, remaining_min: 60, done_min: 0, due: "2026-12-27T20:00", release: "2026-12-27T04:00", start: null, firmness: "soft", certainty: "certain", long_term: false, series_id: 3, occurrence_date: "2026-12-27", parent_id: null, tags: [], notes: "", length_by: "you", expires: null, pointless_late: false, ...more }) as unknown as Item

type Sent = { name: string; body: Record<string, unknown> }
/** The details of one of a repeat's times, over a Friday that keeps what it's told, once `first` is over; `later` is
 * the next one, in the list. */
async function open(more: Partial<Item> = {}, answers: Record<string, unknown> = {}, first?: (body: Record<string, unknown>) => Promise<void> | undefined) {
  let item = laundry(more)
  let later = laundry({ ...more, id: 8, due: "2027-01-03T20:00", occurrence_date: "2027-01-03" })
  let id = 100
  const log: { id: number; was: [Item, Item] }[] = []
  const sent: Sent[] = []
  const page = onePage(TODAY, <TodoDetail id={7} onClose={() => {}} />, {
    item: () => ({ item: { ...item }, blocks: [], guess: null, note: null, progress: [] }),
    items: () => [item, later],
    edit: async ({ body }: { body: Record<string, unknown> }) => {
      sent.push({ name: "edit", body })
      await first?.(body)
      const { id: _id, from_date, ...given } = body
      log.push({ id: ++id, was: [item, later] })
      item = { ...item, ...(given as Partial<Item>) }
      if (from_date) later = { ...later, ...(given as Partial<Item>) }
      return { command_id: id, generation: 2, result: { item } }
    },
    undo: ({ body }: { body: Record<string, unknown> }) => {
      sent.push({ name: "undo", body })
      const at = log.find((c) => c.id === body.command_id)
      if (at) [item, later] = at.was
      return { command_id: null, generation: 3, result: {} }
    },
    settings: { presets: { Errand: {}, Reading: {} } },
    areas: [{ name: "Home", archived: false }], projects: [], series_list: [], status: { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1, late_items: [], slipping: [] },
    now: { current: null, alerts: [] }, plan: { plan_id: 1, blocks: [], fixed: [] }, vacations: { vacations: [] }, "*": {},
    ...answers,
  })
  await screen.findByRole("button", { name: "Hard" })
  return { ...page, sent, now: () => ({ item, later }) }
}
const rows = () => [...document.querySelectorAll<HTMLElement>("[data-how-far]")]
const said = () => rows().map((r) => `${r.dataset.howFar}: ${r.querySelector("[role=status]")?.textContent}`)
const chosen = (at = 0) => within(rows()[at]).queryAllByRole("button", { pressed: true }).map((b) => b.textContent)
const press = (name: string, at = 0) => act(async () => void fireEvent.click(within(rows()[at]).getByRole("button", { name })))
const click = (name: string | RegExp) => act(async () => void fireEvent.click(screen.getByRole("button", { name })))
const settled = (ms = 40) => act(() => new Promise((r) => setTimeout(r, ms)))
const toasts = () => document.querySelector(".fr-toasts") as HTMLElement

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 24, 15, 0))
  setDayStart("04:00")
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe("a change in a repeating to-do's details", () => {
  it("is made at once for this one, and a row under it asks how far it goes, in the drawing's words", async () => {
    const page = await open()
    await click("Hard") // …
    expect(screen.getByRole("button", { name: "Hard" }).getAttribute("aria-pressed")).toBe("true")
    expect(said()).toEqual(["firmness: Laundry, Sunday"])
    expect(chosen()).toEqual(["Just this one"])
    await settled()
    expect(page.sent).toEqual([{ name: "edit", body: { id: 7, firmness: "hard" } }])
    expect(page.now().later.firmness).toBe("soft")
  })

  it("goes from this one on when you say so, and the row says which", async () => {
    const page = await open()
    await click("Hard")
    await press("From this one on")
    expect(said()).toEqual(["firmness: Every Laundry from Sunday"])
    expect(chosen()).toEqual(["From this one on"])
    await settled()
    expect(page.sent.at(-1)).toEqual({ name: "edit", body: { id: 7, firmness: "hard", from_date: "2026-12-27" } })
    expect(page.now().later.firmness).toBe("hard")
  })

  it("the row stands under what you changed, for every field one time can have its own", async () => {
    await open()
    for (const [name, field] of [["Hard", "firmness"], [/Pointless/, "expires"]] as const) {
      await click(name)
      await settled()
      expect(rows().map((r) => r.dataset.howFar), String(name)).toContain(field)
    }
    await act(async () => void fireEvent.click(screen.getByRole("switch", { name: "Runs by itself" })))
    await click("Errand")
    await click("Reading")
    await click("No tag")
    await click("Home")
    await click("Set")
    await click("2h")
    await click("Laundry")
    fireEvent.change(screen.getByRole("textbox", { name: "Title" }), { target: { value: "Washing" } })
    await act(async () => void fireEvent.keyDown(screen.getByRole("textbox", { name: "Title" }), { key: "Enter" }))
    await settled()
    expect(rows().map((r) => r.dataset.howFar)).toEqual(["title", "area", "preset", "firmness", "expires", "background", "duration_min"])
    expect(new Set(rows().map((r) => r.querySelector("[role=status]")?.textContent))).toEqual(new Set(["Washing, Sunday"]))
    // each named, for someone who hears the page
    expect(new Set(rows().map((r) => within(r).getByRole("group").getAttribute("aria-label"))).size).toBe(7)
  })

  it("two fields changed one after the other each have their own answer", async () => {
    const page = await open()
    await click("Hard")
    await act(async () => void fireEvent.click(screen.getByRole("switch", { name: "Runs by itself" })))
    await press("From this one on", 1)
    await settled()
    expect([chosen(0), chosen(1)]).toEqual([["Just this one"], ["From this one on"]])
    expect(page.now().later).toMatchObject({ firmness: "soft", background: true })
    expect(page.sent.at(-1)?.body).toEqual({ id: 7, background: true, from_date: "2026-12-27" })
  })

  it("back to just this one: the later ones as they were, this one as you changed it", async () => {
    const page = await open()
    await click("Hard")
    await press("From this one on")
    await settled()
    await press("Just this one")
    expect([said(), chosen()]).toEqual([["firmness: Laundry, Sunday"], ["Just this one"]]) // at once
    await settled()
    expect(page.sent.at(-1)).toEqual({ name: "undo", body: { command_id: 102 } })
    expect([page.now().item.firmness, page.now().later.firmness]).toEqual(["hard", "soft"])
  })

  it("also pressed before Friday has answered the first press", async () => {
    let go = () => {}
    const page = await open({}, {}, (body) => (body.from_date ? new Promise<void>((r) => (go = r)) : undefined))
    await click("Hard")
    await settled()
    await press("From this one on")
    await press("Just this one")
    await act(async () => go())
    await settled()
    expect(page.sent.map((s) => s.name)).toEqual(["edit", "edit", "undo"])
    expect([page.now().item.firmness, page.now().later.firmness, ...chosen()]).toEqual(["hard", "soft", "Just this one"])
  })

  it("changed again after \"From this one on\", it goes as far; and back is back to this one's newest", async () => {
    const page = await open()
    await click("Hard")
    await press("From this one on")
    await settled()
    await act(async () => void fireEvent.click(within(screen.getByRole("button", { name: "Hard" }).parentElement as HTMLElement).getByRole("button", { name: "None" })))
    expect(chosen()).toEqual(["From this one on"])
    await settled()
    expect(page.now().later.firmness).toBe("none")
    await press("Just this one")
    await settled(80)
    expect([page.now().item.firmness, page.now().later.firmness]).toEqual(["none", "soft"])
  })

  it("Undo takes back the later ones, then this one's change, and the row with it", async () => {
    const page = await open()
    await click("Hard")
    await settled()
    await press("From this one on")
    await settled()
    act(() => undoLast(page.client, () => {})) // ⌘Z
    await settled()
    expect([said(), chosen()]).toEqual([["firmness: Laundry, Sunday"], ["Just this one"]])
    expect(page.now().item.firmness).toBe("hard")
    await act(async () => void fireEvent.click(within(toasts()).getAllByRole("button", { name: "Undo" })[0])) // the first change's
    await settled()
    expect(rows()).toHaveLength(0)
    expect(page.now().item.firmness).toBe("soft")
  })

  it("its first change's Undo, with the later ones changed too, takes back all of it", async () => {
    const page = await open()
    await click("Hard")
    await settled()
    await press("From this one on")
    await settled()
    await act(async () => void fireEvent.click(within(toasts()).getAllByRole("button", { name: "Undo" })[0]))
    await settled(80)
    expect(rows()).toHaveLength(0)
    expect(page.sent.filter((s) => s.name === "undo").map((s) => s.body.command_id).sort()).toEqual([101, 102])
  })

  it("⌘Z after going back to just this one takes this one's change back", async () => {
    const page = await open()
    await click("Hard")
    await press("From this one on")
    await settled()
    await press("Just this one")
    await settled()
    act(() => undoLast(page.client, () => {}))
    await settled()
    expect(rows()).toHaveLength(0)
    expect(page.now().item.firmness).toBe("soft")
  })

  it("refused, the row says what's true again: none for the change, this one for the later ones", async () => {
    await open({}, { edit: () => refused("Friday is away", 503) })
    await click("Hard")
    await settled()
    expect(rows()).toHaveLength(0)
    cleanup()
    let n = 0
    await open({}, { edit: () => (++n === 1 ? { command_id: 1, generation: 2, result: {} } : refused("it can't be then", 422)) })
    await click("Hard")
    await settled()
    await press("From this one on")
    await settled()
    expect(chosen()).toEqual(["Just this one"])
    expect(toasts().textContent).toContain("It can't be then")
  })

  it("shows on the later ones at once in the list, not on their due", async () => {
    let go = () => {}
    const page = await open({}, { edit: () => new Promise((r) => (go = () => r({ command_id: 1, generation: 2, result: {} }))) })
    await settled()
    page.client.setQueryData(["items"], [laundry(), laundry({ id: 8, occurrence_date: "2027-01-03", due: "2027-01-03T20:00" }), laundry({ id: 6, occurrence_date: "2026-12-20" }), laundry({ id: 9, series_id: 4 })])
    const hard = () => (page.client.getQueryData<Item[]>(["items"]) ?? []).filter((i) => i.firmness === "hard").map((i) => i.id)
    await click("Hard")
    await settled()
    expect(hard()).toEqual([7])
    await act(async () => go())
    await press("From this one on")
    await settled()
    expect(hard()).toEqual([7, 8])
    await act(async () => go())
  })
})

describe("which one it says", () => {
  it.each([
    ["the day it's due", {}, "Laundry, Sunday"],
    ["a due at the end of a day is that day's", { due: "2026-12-27T04:00" }, "Laundry, Saturday"],
    ["one moved to another day, the day it's on now", { due: "2026-12-29T20:00" }, "Laundry, Tuesday"],
    ["one further off, its date", { due: "2027-01-10T20:00" }, "Laundry, Sunday, January 10"],
    ["one overdue, its date", { due: "2026-12-20T20:00" }, "Laundry, Sunday, December 20"],
    ["one with no due, the day it opens", { due: null }, "Laundry, Sunday"],
  ])("%s", async (_, more, words) => {
    const page = await open(more)
    await click("Hard")
    expect(said()).toEqual([`firmness: ${words}`])
    await press("From this one on")
    await settled()
    // from the day its repeat has it on, wherever it was moved
    expect(page.sent.at(-1)?.body).toMatchObject({ from_date: "2026-12-27" })
  })
})

describe("what doesn't ask", () => {
  it("one that doesn't repeat, and one that's done", async () => {
    for (const more of [{ series_id: null, occurrence_date: null }, { status: "done" }]) {
      await open(more as Partial<Item>)
      await click("Hard")
      await settled()
      expect(rows()).toHaveLength(0)
      cleanup()
    }
  })

  it("one read from a calendar's own repeat: only this one, and it says so", async () => {
    await open({ calendar_repeat: true })
    await click("Hard")
    expect(said()).toEqual(["firmness: Just this one. It repeats in its calendar, where the others are changed."])
    expect(within(rows()[0]).queryAllByRole("button")).toHaveLength(0)
  })

  it("a due taken off: a repeat's times each have one, so only this one, and it says so", async () => {
    const page = await open()
    await click(/8pm/)
    await click("No due date")
    await settled()
    expect(said()).toEqual(["due: Just this one. Every other Laundry keeps its due."])
    expect(within(rows()[0]).queryAllByRole("button")).toHaveLength(0)
    expect(page.sent.at(-1)?.body).toEqual({ id: 7, due: null })
  })

  it("getting there, which changes every one from today, as it says", async () => {
    const page = await open()
    await click("15 min")
    await settled()
    expect(rows()).toHaveLength(0)
    expect(page.sent.at(-1)?.body).toMatchObject({ from_date: TODAY })
  })

  it("nor does a choice for more than this one say it's this one's", async () => {
    await open({ expires: true, pointless_late: true }, { settings: { presets: {}, pointless_late: { kinds: [] } } })
    await screen.findByText(/Never planned after it's due\./)
    expect(screen.queryByText(/Your choice for this one/)).toBeNull()
    expect(screen.getByText(/Your choice\. Never planned/)).toBeTruthy()
  })
})

it("fits a phone's width: the words and the choice may stand one above the other", async () => {
  await open()
  await click("Hard")
  await waitFor(() => expect(rows()[0].style.flexWrap).toBe("wrap"))
})
