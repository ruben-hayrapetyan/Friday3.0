// @vitest-environment happy-dom
// The To-do page and its add box with no server (24 Dec, the audit): what a click, Shift and Escape pick, a to-do that
// was deleted while open, what a finished one says of its due, and a line sent just before you leave.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { undoLast } from "@/hooks/useCommand"
import { setDayStart } from "@/lib/dayStart"
import { onePage, refused } from "@/test/onePage"
import { AddBox } from "./AddBox"
import { TodoDetail } from "./TodoDetail"
import { TodoPage } from "./TodoPage"

const TODAY = "2026-12-23"
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 23, 15, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

const todo = (id: number, title: string, more: Partial<Item> = {}) =>
  ({ id, title, status: "todo", when: "anytime", preset: "Errand", area: null, amount: "fixed", duration_min: 60, remaining_min: 60, done_min: 0, due: null, start: null, firmness: "soft", certainty: "certain", long_term: false, series_id: null, parent_id: null, tags: [], notes: "", length_by: "you", expires: null, pointless_late: false, ...more }) as unknown as Item
const KINDS = { Reading: {}, Assignment: {}, "Exam prep": {}, Errand: {} }
const STATUS = { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1, late_items: [], slipping: [] }
const said = (body: unknown = {}) => ({ command_id: 1, generation: 2, changes: null, preview: false, result: body })
type Answers = Parameters<typeof onePage>[2]
const REST = { status: STATUS, now: { current: null, alerts: [] }, plan: { plan_id: 1, blocks: [], fixed: [] }, areas: [], projects: [], series_list: [], duplicates: { groups: [] }, vacations: { vacations: [] }, "*": {} }

/** The page over these to-dos; `items` is Friday's own list, which the answers given can change. */
function page(items: Item[], answers: Answers = {}, settings: Record<string, unknown> = {}) {
  return onePage(TODAY, <TodoPage />, {
    items: ({ params }: { params: URLSearchParams }) => items.filter((i) => params.get("status") === "all" || i.status === "todo"),
    item: ({ params }: { params: URLSearchParams }) => ({ item: items.find((i) => i.id === Number(params.get("id"))), blocks: [], guess: null, note: null, progress: [] }),
    settings: { presets: KINDS, school: true, ...settings },
    ...REST,
    ...answers,
  })
}
/** One to-do's details alone. */
const details = (item: Item, answers: Answers = {}) =>
  onePage(TODAY, <TodoDetail id={item.id} onClose={() => {}} />, { item: () => ({ item: { ...item }, blocks: [], guess: null, note: null, progress: [] }), settings: { presets: KINDS }, ...REST, ...answers })
const row = (id: number) => document.querySelector(`[data-todo-row="${id}"]`) as HTMLElement
const rows = async (n: number) => waitFor(() => expect(document.querySelectorAll("[data-todo-row]")).toHaveLength(n))
const picked = () => screen.queryByRole("toolbar")?.getAttribute("aria-label") ?? "none"
const panel = () => document.querySelector('[data-panel="todo-detail"]')
const seven = [1, 2, 3, 4, 5, 6, 7].map((id) => todo(id, `Task ${id}`))

describe("a line sent", () => {
  let leave = () => {}
  /** The add box alone, on a page you can leave; each reading of a line waits to be answered. */
  function box(answers: Answers = {}, fill?: { preset?: string; area?: string }) {
    const reading: ((fields: Record<string, unknown>) => void)[] = []
    function Page() {
      const [here, setHere] = useState(true)
      leave = () => setHere(false)
      return here ? <AddBox onAdded={() => {}} fill={fill} /> : null
    }
    const shown = onePage(TODAY, <Page />, {
      parse: () => new Promise((go) => reading.push((fields) => go({ fields, spans: [], warnings: [] }))),
      add: said({ item: todo(1, "wash car"), occurrences: 0, warnings: [] }),
      settings: { presets: KINDS },
      areas: [{ id: 1, name: "Chem", archived: false }, { id: 2, name: "Psych", archived: false }],
      "*": {},
      ...answers,
    })
    const added = () => shown.asked.filter((a) => a.name === "add").map((a) => a.body)
    const answer = async (fields: Record<string, unknown>) => {
      await waitFor(() => expect(reading.length).toBeGreaterThan(0))
      await act(async () => reading.splice(0).forEach((go) => go(fields)))
    }
    return { ...shown, user: userEvent.setup(), added, answer }
  }
  const line = () => screen.getByRole("textbox") as HTMLInputElement

  // with no due date it's asked about in the box: with the page left meanwhile it was asked nowhere, and lost
  it("just before you leave the page is added, though it has no due date", async () => {
    const { user, added, answer } = box()
    await user.type(line(), "wash car{Enter}")
    act(() => leave())
    await answer({ title: "wash car" })
    await waitFor(() => expect(added()).toEqual([{ text: "wash car" }]))
  })

  it("and is still asked about while you're there", async () => {
    const { user, added, answer } = box()
    await user.type(line(), "wash car{Enter}")
    await answer({ title: "wash car" })
    expect(await screen.findByText("No due date. Add it anyway?")).toBeTruthy()
    expect(added()).toEqual([])
  })

  it("refused after you left, is said by name", async () => {
    const { user, answer } = box({ add: () => refused("Friday is busy", 503) })
    await user.type(line(), "wash car due fri{Enter}")
    act(() => leave())
    await answer({ title: "wash car", due_local: "2026-12-25T23:59" })
    expect(await screen.findByText("“wash car due fri” wasn’t added.")).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Put it back" })).toBeNull() // there's no box to put it in
  })

  // in Psych's section, "ch 4 #chem" and a quick Enter was sent as Psych's, over the tag you typed
  it("in a tag's section, with another tag typed, keeps the one you typed", async () => {
    const { user, added, answer } = box({}, { area: "Psych" })
    await user.type(line(), "ch 4 #chem due fri{Enter}")
    await answer({ title: "ch 4", area: "Chem", due_local: "2026-12-25T23:59" })
    await waitFor(() => expect(added()).toEqual([{ text: "ch 4 #chem due fri" }]))
  })

  it("in a tag's section, with none, gets the section's", async () => {
    const { user, added, answer } = box({}, { area: "Psych" })
    await user.type(line(), "ch 4 due fri{Enter}")
    await answer({ title: "ch 4", due_local: "2026-12-25T23:59" })
    await waitFor(() => expect(added()).toEqual([{ text: "ch 4 due fri", area: "Psych" }]))
  })
})
