// @vitest-environment happy-dom
// The drawer beside the plan with no server (24 Dec, the audit): a line Friday couldn't read whole says so, one still
// being added is drawn as that and nothing else, a drag let go where it began opens nothing, and an empty list says so.
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { DragProvider } from "@/components/calendar/useDrag"
import { setDayStart } from "@/lib/dayStart"
import { onePage } from "@/test/onePage"
import { Drawer } from "./Drawer"
import { RENAME_WAIT_MS } from "./nameClicks"

const TODAY = "2026-12-23"
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 23, 15, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
  document.elementsFromPoint = () => [] // happy-dom has none: a drag let go over nothing
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

const todo = (id: number, title: string, more: Partial<Item> = {}) =>
  ({ id, title, status: "todo", when: "anytime", preset: "Errand", area: null, amount: "fixed", duration_min: 60, remaining_min: 60, done_min: 0, due: null, start: null, firmness: "soft", long_term: false, series_id: null, parent_id: null, tags: [], ...more }) as unknown as Item
const Where = () => <output>{useLocation().pathname + useLocation().search}</output>
const where = () => document.querySelector("output")?.textContent
type Answers = Parameters<typeof onePage>[2]

function drawer(items: Item[], view: "Due" | "When" | "Tag" = "When", answers: Answers = {}) {
  window.localStorage.setItem("friday-drawer-view", view)
  const shown = onePage(TODAY, <DragProvider onDrop={() => {}}><Where /><Drawer /></DragProvider>, {
    items: () => items,
    settings: { presets: {} },
    status: { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1, late_items: [], slipping: [] },
    plan: { plan_id: 1, blocks: [], fixed: [] },
    areas: [],
    projects: [],
    vacations: { vacations: [] },
    "*": {},
    ...answers,
  })
  return { ...shown, user: userEvent.setup(), line: () => screen.getByPlaceholderText("Add a to-do") as HTMLInputElement }
}
const row = (title: string) => screen.getByText((_, el) => el?.tagName === "SPAN" && el.children.length === 0 && (el.textContent ?? "").trim() === title).closest('[role="button"]') as HTMLElement
const picked = () => screen.queryByRole("toolbar")?.getAttribute("aria-label") ?? "none"
const wait = (ms: number) => act(() => new Promise((go) => setTimeout(go, ms)))

describe("a line Friday can't read whole", () => {
  const BLUE = "“every blue” isn't a repeat Friday knows, so it won't repeat"
  const parse = { fields: { title: "gym blue moon" }, spans: [], warnings: ["no length given; 1 h assumed", BLUE] }
  // "gym every blue moon" was added once with nothing said: the To-do page's box had the words, this one didn't
  it("says so as you type, only what matters of it, and again once it's added", async () => {
    const { user, line } = drawer([], "When", { parse, add: { command_id: 1, generation: 2, result: { item: todo(3, "gym blue moon"), occurrences: 0, warnings: parse.warnings } } })
    await user.type(line(), "gym every blue moon")
    expect(await screen.findByText(BLUE)).toBeTruthy()
    expect(screen.queryByText(/1 h assumed/)).toBeNull()
    await user.keyboard("{Enter}")
    const toast = await waitFor(() => screen.getByText(/^Added gym blue moon/))
    expect(toast.textContent).toContain(BLUE)
    expect(toast.textContent).not.toContain("assumed")
  })
})

describe("a line still being added", () => {
  const held = () => {
    let go = () => {}
    const add = () => new Promise((ok) => (go = () => ok({ command_id: 1, generation: 2, result: { item: todo(3, "wash car"), occurrences: 0, warnings: [] } })))
    return { add, answer: () => act(async () => go()) }
  }
  // its row was a to-do like any other: its box, its name and a drag each asked Friday about one it didn't have
  it("is a gray row that can't be ticked, opened, renamed or picked", async () => {
    const { add } = held()
    const { user, line, asked } = drawer([todo(1, "Milk"), todo(2, "Eggs")], "When", { parse: { fields: { title: "wash car" }, spans: [], warnings: [] }, add })
    await screen.findByText("Milk")
    await user.type(line(), "wash car{Enter}")
    const adding = await screen.findByText("Adding…")
    const sent = adding.closest("[data-todo-row]") as HTMLElement
    expect(sent.textContent).toContain("wash car")
    expect(sent.getAttribute("aria-disabled")).toBe("true")
    expect(sent.querySelector("button, input")).toBeNull()
    fireEvent.click(sent)
    fireEvent.click(sent, { metaKey: true })
    await wait(RENAME_WAIT_MS + 50)
    expect(where()).toBe("/")
    expect(picked()).toBe("none")
    fireEvent.click(row("Milk"), { metaKey: true })
    fireEvent.click(row("Eggs"), { shiftKey: true })
    expect(picked()).toBe("2 tasks picked") // the run is of those there are
    expect(asked.filter((a) => a.name !== "add").some((a) => Number(a.body.id) < 0)).toBe(false)
  })

  // by due, a line with one showed nothing until Friday had answered
  it("shows under its due at once, by the name Friday reads", async () => {
    const { add } = held()
    const { user, line } = drawer([todo(1, "Milk", { due: "2026-12-24T12:00" })], "Due", { parse: { fields: { title: "wash car", due_local: "2026-12-24T23:59" }, spans: [], warnings: [] }, add })
    await screen.findByText("Milk")
    await user.type(line(), "wash car due tomorrow{Enter}")
    const adding = await screen.findByText("Adding…")
    expect(adding.closest("[data-todo-row]")?.textContent).toBe("wash carAdding…")
    expect(line().value).toBe("")
  })
})

describe("a row dragged and let go where it was", () => {
  const drag = (el: HTMLElement) => {
    fireEvent.pointerDown(el, { button: 0, clientX: 100, clientY: 100, pointerId: 1, pointerType: "mouse" })
    fireEvent.pointerMove(window, { clientX: 60, clientY: 140, pointerId: 1 })
    fireEvent.pointerMove(window, { clientX: 100, clientY: 100, pointerId: 1 })
    fireEvent.pointerUp(window, { clientX: 100, clientY: 100, pointerId: 1 })
    fireEvent.click(el)
  }
  // the click that ends it opened the to-do on another page
  it("opens nothing, by its name or beside it", async () => {
    vi.setSystemTime(new Date(2026, 11, 23, 14, 59)) // over a minute before the clicks of the tests after it
    drawer([todo(1, "Milk")])
    await screen.findByText("Milk")
    drag(screen.getByText("Milk"))
    await wait(RENAME_WAIT_MS + 50)
    expect(where()).toBe("/")
    drag(row("Milk"))
    expect(where()).toBe("/")
  })

  it("while a plain click still opens it", async () => {
    drawer([todo(1, "Milk")])
    await screen.findByText("Milk")
    fireEvent.click(row("Milk"))
    expect(where()).toBe("/todo?item=1")
  })
})

it("Shift picks no run from before Escape or the bar's ✕", async () => {
  drawer([1, 2, 3, 4, 5].map((id) => todo(id, `Task ${id}`)))
  await screen.findByText("Task 1")
  fireEvent.click(row("Task 1"), { metaKey: true })
  fireEvent.keyDown(window, { key: "Escape" })
  fireEvent.click(row("Task 4"), { shiftKey: true })
  expect(picked()).toBe("1 task picked")
  fireEvent.click(screen.getByRole("button", { name: "Clear the picked tasks" }))
  fireEvent.click(row("Task 2"), { shiftKey: true })
  expect(picked()).toBe("1 task picked")
})

// by when or tag, an empty list was a blank drawer
it.each([["When"], ["Tag"]] as const)("with no to-dos says so, by %s", async (view) => {
  drawer([], view)
  expect(await screen.findByText("No to-dos. Add one above.")).toBeTruthy()
})

it("and says nothing of the sort before they've been read", async () => {
  drawer([], "When", { items: () => new Promise(() => {}) })
  await wait(50)
  expect(screen.queryByText("No to-dos. Add one above.")).toBeNull()
})
