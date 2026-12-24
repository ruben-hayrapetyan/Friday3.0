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

describe("Shift takes the run from the row you clicked last", () => {
  // ⌘-click 2, Escape, open 5, Shift-click 7 picked 2 to 7: Delete then took four you never meant
  it("the one open, not one picked before it", async () => {
    page(seven)
    await rows(7)
    fireEvent.click(row(2), { metaKey: true })
    expect(picked()).toBe("1 task picked")
    fireEvent.click(row(5))
    fireEvent.click(row(7), { shiftKey: true })
    expect(picked()).toBe("3 tasks picked")
  })

  it("none once what was picked is let go, by Escape or the bar's ✕", async () => {
    page(seven)
    await rows(7)
    fireEvent.click(row(2), { metaKey: true })
    fireEvent.keyDown(window, { key: "Escape" })
    expect(picked()).toBe("none")
    fireEvent.click(row(6), { shiftKey: true })
    expect(picked()).toBe("1 task picked")
    fireEvent.click(screen.getByRole("button", { name: "Clear the picked tasks" }))
    fireEvent.click(row(3), { shiftKey: true })
    expect(picked()).toBe("1 task picked")
  })

  it("nor from one you clicked again to close it", async () => {
    page(seven)
    await rows(7)
    fireEvent.click(row(2))
    fireEvent.click(row(2)) // closed
    fireEvent.click(row(5), { shiftKey: true })
    expect(picked()).toBe("1 task picked")
  })
})

describe("a to-do deleted while it's open", () => {
  it("⌘A closes the one open, as picking any does, so Delete leaves no panel of it", async () => {
    page(seven)
    await rows(7)
    fireEvent.click(row(5))
    await waitFor(() => expect(panel()?.textContent).toContain("Task 5"))
    fireEvent.keyDown(window, { key: "a", metaKey: true })
    expect(picked()).toBe("7 tasks picked")
    expect(panel()).toBeNull()
  })

  it("says so, with a way back, and none of what Friday would refuse", async () => {
    const item = todo(5, "Task 5", { status: "dropped" as Item["status"] })
    const shown = details(item, { reopen: () => ((item.status = "todo"), said({ item })) })
    expect(await screen.findByText("This was deleted.")).toBeTruthy()
    for (const name of [/Start/, /Mark done/, /^Delete$/, /Log time/]) expect(screen.queryByRole("button", { name })).toBeNull()
    expect(screen.queryByText(/Nothing planned/)).toBeNull()
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Open again" }))
    await waitFor(() => expect(shown.asked.find((a) => a.name === "reopen")?.body).toEqual({ id: 5 }))
    await screen.findByRole("button", { name: /Mark done/ }) // to do again, at once
  })
})

describe("a finished to-do", () => {
  const late = (more: Partial<Item> = {}) => todo(1, "Lab report", { status: "done", due: "2026-12-20T17:00", firmness: "hard", done_min: 60, remaining_min: 0, ...more } as Partial<Item>)
  const shown = { todo_view: { show_done: true } }
  /** The page with Show done on, which reads the longer list over the open ones (they're lent to it, so read again). */
  const withDone = (items: Item[], settings: Record<string, unknown> = {}) => page(items, {}, { ...shown, ...settings }).client.setDefaultOptions({ queries: { retry: false, staleTime: 0 } })
  // struck through and "done", and beside it, in red, "3d over", more every day, though finished on time
  it.each([["Compact"], ["Detailed"]])("has its due as a plain date, never overdue (%s rows)", async (todoRows) => {
    withDone([late()], { look: { todoRows } })
    await rows(1)
    await waitFor(() => expect(row(1).textContent).toMatch(/Sun, Dec 20/))
    expect(row(1).textContent).not.toMatch(/over|in \d/)
    expect(row(1).innerHTML).not.toContain("--fr-due")
    expect(row(1).innerHTML).not.toContain("--fr-warn")
  })

  it("nor is one due tomorrow counted down, while the same work still open is", async () => {
    withDone([late({ due: "2026-12-24T09:00" }), todo(2, "Essay", { due: "2026-12-24T09:00" })])
    await rows(2)
    await waitFor(() => expect(row(2).textContent).toMatch(/in 18h/))
    expect(row(1).textContent).toMatch(/due Thu 9am/)
  })

  it("a step done, by its project's due", async () => {
    withDone([late({ due: null, parent_id: 9 }), todo(2, "Draft", { parent_id: 9 }), todo(9, "Report", { preset: "Project", due: "2026-12-20T17:00" })])
    await waitFor(() => expect(row(1)).toBeTruthy())
    await waitFor(() => expect(row(2).textContent).toMatch(/2d 22h over/)) // the one still open is late
    expect(row(1).textContent).toMatch(/due Sun, Dec 20/)
  })

  // "Nothing planned yet." of work that's done, as if it were still to come
  it("says nothing of a plan to come", async () => {
    details(late())
    await screen.findByRole("button", { name: /Open again/ })
    expect(screen.queryByText(/Nothing planned|Friday will find time/)).toBeNull()
    expect(screen.queryByText("Planned sessions")).toBeNull()
  })
})

// Deleting a repeat asks "Just this one / From this one on", with no way to say neither but closing the panel
it("a repeat's delete can be thought better of", async () => {
  const shown = details(todo(1, "Water the plants", { series_id: 4 }))
  fireEvent.click(await screen.findByRole("button", { name: "Delete" }))
  expect(screen.getByRole("button", { name: "From this one on" })).toBeTruthy()
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }))
  expect(screen.queryByRole("button", { name: "From this one on" })).toBeNull()
  expect(screen.getByRole("button", { name: "Delete" })).toBeTruthy()
  expect(shown.asked.some((a) => a.name === "drop" || a.name === "series_delete")).toBe(false)
})

describe("the sections there are always", () => {
  const sections = () => ["Add a reading…", "Add an assignment…", "Add an errand…"].filter((hint) => screen.queryByPlaceholderText(hint))
  it("only kinds you're offered: out of school no empty Readings and Assignments", async () => {
    page([todo(1, "Milk")], {}, { school: false })
    await rows(1)
    await waitFor(() => expect(sections()).toEqual(["Add an errand…"]))
  })

  it("nor one for a kind you deleted, whose add line Friday would refuse", async () => {
    page([todo(1, "Milk")], {}, { presets: { Assignment: {}, Errand: {} } })
    await rows(1)
    await waitFor(() => expect(sections()).toEqual(["Add an assignment…", "Add an errand…"]))
  })

  it("one with to-dos in it still shows", async () => {
    page([todo(1, "Ch 4", { preset: "Reading" })], {}, { school: false })
    await waitFor(() => expect(sections()).toContain("Add a reading…"))
  })
})

// Two dragged to another section are one change: ⌘Z while the second was on its way took back only that one
it("⌘Z in the middle of a drag of several takes back all of them", async () => {
  const waiting: (() => void)[] = []
  let made = 0
  const shown = page([todo(1, "One"), todo(2, "Two")], {
    edit: () => new Promise((go) => waiting.push(() => go({ ...said({ item: todo(1, "One") }), command_id: ++made }))),
    undo: said(),
  })
  await rows(2)
  const readings = screen.getByPlaceholderText("Add a reading…").closest("section") as HTMLElement
  fireEvent.drop(readings, { dataTransfer: { types: ["text/x-friday-item"], getData: () => "1,2" } })
  await waitFor(() => expect(waiting).toHaveLength(1))
  await act(async () => waiting[0]())
  await waitFor(() => expect(waiting).toHaveLength(2))
  undoLast(shown.client, () => undefined)
  await act(async () => waiting[1]())
  await waitFor(() => expect(shown.asked.filter((a) => a.name === "undo").map((a) => a.body.command_id)).toEqual([2, 1]))
})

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

it("a to-do still to do keeps its own words", async () => {
  details(todo(1, "Milk"))
  const aside = (await screen.findByText("Planned sessions")).closest("aside") as HTMLElement
  expect(within(aside).getByText("Nothing planned yet.")).toBeTruthy()
})
