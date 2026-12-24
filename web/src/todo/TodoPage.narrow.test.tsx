// @vitest-environment happy-dom
// The To-do page in a window that isn't a whole screen (24 Dec, the audit): with a to-do open in half of one, its
// details took 400px and every title in the list beside them was left none.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { layoutFor } from "@/shell/layout"
import { onePage } from "@/test/onePage"
import { TodoPage } from "./TodoPage"

const TODAY = "2026-12-23"
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 23, 15, 0))
  setDayStart("04:00")
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  window.localStorage.clear()
  window.innerWidth = 1440
})
const todo = (id: number, title: string) =>
  ({ id, title, status: "todo", when: "anytime", preset: "Errand", area: null, amount: "fixed", duration_min: 60, remaining_min: 60, done_min: 0, due: null, start: null, firmness: "soft", certainty: "certain", long_term: false, series_id: null, parent_id: null, tags: [], notes: "", length_by: "you", expires: null, pointless_late: false }) as unknown as Item

function page(width: number, copies = 0, solving = false) {
  window.innerWidth = width
  const items = [todo(1, "Wash the car"), todo(2, "Post the parcel")]
  onePage(TODAY, <TodoPage />, {
    items: () => items,
    item: ({ params }: { params: URLSearchParams }) => ({ item: items.find((i) => i.id === Number(params.get("id"))), blocks: [], guess: null, note: null, progress: [] }),
    settings: { presets: { Errand: {} }, school: true },
    status: { ready: true, timer: null, alongside: [], generation: solving ? 2 : 1, plan_generation: 1, solving, late_items: [], slipping: [] },
    now: { current: null, alerts: [] },
    plan: { plan_id: 1, blocks: [], fixed: [] },
    areas: [],
    projects: [],
    series_list: [],
    duplicates: { groups: Array.from({ length: copies }, (_, i) => ({ keep: i * 2 + 1, title: `Copy ${i}`, items: [todo(i * 2 + 1, `Copy ${i}`), todo(i * 2 + 2, `Copy ${i}`)], ids: [i * 2 + 1, i * 2 + 2] })) },
    vacations: { vacations: [] },
    "*": {},
  })
}
const row = (id: number) => document.querySelector(`[data-todo-row="${id}"]`) as HTMLElement
const split = () => document.querySelector(".fr-todo-split") as HTMLElement
const list = () => (document.querySelector('[data-tour="todo-list"]') as HTMLElement).parentElement as HTMLElement

describe("a to-do open on the To-do page", () => {
  async function open(width: number) {
    page(width)
    await waitFor(() => expect(row(1)).toBeTruthy())
    expect(list().style.display).not.toBe("none")
    fireEvent.click(row(1))
    await waitFor(() => expect(document.querySelector('[data-panel="todo-detail"]')?.textContent).toContain("Wash the car"))
  }
  it.each([390, 720, 756, 900, 1000, 1180])("at %ipx takes the list's place, whose titles would have no room", async (width) => {
    await open(width)
    expect(split().dataset.open).toBe("alone")
    expect(list().style.display).toBe("none")
    expect(split().style.gridTemplateColumns).toBe("minmax(0,1fr)")
    fireEvent.click(screen.getByRole("button", { name: "Close" }))
    expect(list().style.display).not.toBe("none")
  })
  it.each([1240, 1440])("at %ipx stands beside it", async (width) => {
    await open(width)
    expect(split().dataset.open).toBe("beside")
    expect(list().style.display).not.toBe("none")
    expect(split().style.gridTemplateColumns).toBe("minmax(0,1fr) 400px")
  })
  it("beside it only where a title keeps 100px past the row's times (390px at their longest)", () => {
    for (let width = 320; width <= 2000; width += 10) {
      const { main, detailAside } = layoutFor(width)
      if (detailAside) expect(main - 12 - 400 - 44 - 390, `${width}px`).toBeGreaterThanOrEqual(100)
    }
  })
})

describe("the page's head in a window of 720px", () => {
  // with copies waiting and a replan on, View options stood outside the window
  it("says how many have copies with its number alone, the rest in its name", async () => {
    page(720, 2)
    const pill = await screen.findByRole("link", { name: /with copies/ })
    expect(pill.textContent).toMatch(/^\d+$/)
    cleanup()
    page(1440, 2)
    expect((await screen.findByRole("link", { name: /with copies/ })).textContent).toMatch(/^\d+ with copies · In your Inbox$/)
  })
  // 25 Dec, on a Mac at 390px: View options stood 13px out of the window, 122 with Replanning beside it, 179 with copies
  // too, and nothing showed it was there (its measured half: scripts/overflow-detect.js, rule 12)
  it.each([360, 390, 430, 600])("on a phone, %ipx, keeps room for View options: short names, a dot, and copies left to the Inbox", async (width) => {
    page(width, 2, true)
    const lists = await screen.findByRole("group", { name: "List" })
    expect(within(lists).getAllByRole("button").map((b) => b.textContent)).toEqual(["Short", "Long", "Due"])
    expect(within(lists).getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent)).toEqual(["Short term", "Long term", "Due"])
    const busy = await screen.findByRole("status", { name: "Replanning…" })
    expect(busy.querySelector(".sr-only")?.textContent, "the dot alone").toBe("Replanning…")
    expect(screen.queryByRole("link", { name: /with copies/ })).toBeNull()
    const head = document.querySelector(".fr-page-head") as HTMLElement
    expect(head.contains(screen.getByRole("button", { name: "View options" }))).toBe(true)
  })
  it("in a wide one they're said in full", async () => {
    page(1440, 2, true)
    const lists = await screen.findByRole("group", { name: "List" })
    expect(within(lists).getAllByRole("button").map((b) => b.textContent)).toEqual(["Short term", "Long term", "Due"])
    expect((await screen.findByRole("status", { name: "Replanning…" })).querySelector(".sr-only")).toBeNull()
    expect(await screen.findByRole("link", { name: /with copies/ })).toBeTruthy()
  })
  it("its count of what's to do gives way first, in one line", async () => {
    page(720)
    const note = await waitFor(() => {
      const at = document.querySelector<HTMLElement>(".fr-page-head .fr-head-note")
      expect(at?.textContent).toBeTruthy()
      return at as HTMLElement
    })
    const { minWidth, whiteSpace, overflow, textOverflow } = note.style
    expect([parseFloat(minWidth), whiteSpace, overflow, textOverflow]).toEqual([0, "nowrap", "hidden", "ellipsis"])
  })
})
