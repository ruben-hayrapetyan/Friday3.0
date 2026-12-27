// The to-do drawer beside the plan: opened from the plan's title row, its quick add with what Friday read, the list by
// due, when or tag (sorted as asked), a row ticked off, renamed by double-clicking its name, or opened on the To-do page, several picked to change together,
// its left edge dragged wider, and the ways out.
import { configure, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { friday, holdCommand, openFriday, slowQuery, waitForSent } from "@/test/friday"

// A real server, replanning after each change: a moment longer than the default second to answer.
configure({ asyncUtilTimeout: 5000 })

/** The plan with the drawer open. */
async function drawer() {
  const f = await openFriday("/")
  await f.user.click(await screen.findByRole("button", { name: "To-do list" }))
  const line = await screen.findByPlaceholderText("Add a to-do")
  const aside = line.closest("aside") as HTMLElement
  return { ...f, aside, line }
}

/** A row in the drawer, by its task's title. */
const rowIn = async (aside: HTMLElement, title: string) =>
  (await within(aside).findAllByText((_, el) => el?.tagName === "SPAN" && (el.textContent ?? "").trim().endsWith(` ${title}`.trimStart()) && !!el.closest('[role="button"]'), {}, { timeout: 10_000 }))[0].closest('[role="button"]') as HTMLElement

/** A day as the API writes it, `days` from today: "2026-11-13". */
const ymd = (days: number) => {
  const d = new Date(Date.now() + days * 86_400_000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

/** A task the drawer's Due view lists: the soonest open assignment due in the next seven days. Named from the
 *  server, as which ones the sample's three weeks finish early moves with the planner. */
const dueThisWeek = async () => {
  const now = `${ymd(0)}T${new Date().toTimeString().slice(0, 5)}`
  const due = (await friday.q<Item[]>("items", { status: "all" }))
    .filter((i) => i.status === "todo" && i.preset === "Assignment" && !!i.due && i.due >= now && i.due < `${ymd(7)}T00:00`)
    .sort((a, b) => (a.due as string).localeCompare(b.due as string) || a.id - b.id)
  expect(due.length).toBeGreaterThan(0)
  return due[0].title
}

/** The span holding just a row's name. */
const nameIn = (row: HTMLElement, title: string) => within(row).getByText((_, el) => el?.tagName === "SPAN" && (el.textContent ?? "").trim() === title)

const view = (aside: HTMLElement, name: string) => within(aside).getByRole("button", { name })

describe("the to-do drawer", () => {
  it("opens beside the plan on what's due, and closes", async () => {
    const { user, aside } = await drawer()
    expect(within(aside).getByText("To-do")).toBeTruthy()
    expect(view(aside, "Due").getAttribute("aria-pressed")).toBe("true")
    expect(await rowIn(aside, await dueThisWeek())).toBeTruthy()
    await user.click(within(aside).getByRole("button", { name: "Close" }))
    await waitFor(() => expect(screen.queryByPlaceholderText("Add a to-do")).toBeNull())
  })

  it("adds a to-do from its line, with what Friday read shown as you type", async () => {
    const { user, line, aside } = await drawer()
    await user.type(line, "buy solder #Rocketry due tomorrow ~30m")
    const read = (text: string | RegExp) => within(aside).findByText((_, el) => el?.tagName === "SPAN" && el.childElementCount === 1 && !!(el.textContent ?? "").match(text), {}, { timeout: 5000 })
    expect(await read(/^TagRocketry$/)).toBeTruthy()
    expect(await read(/^Length30m, yours$/)).toBeTruthy() // typed, so not "about" (24 Dec, change 7: ~ is Friday's)
    expect(await read(/^Due(Thu|Fri|Sat|Sun|Mon|Tue|Wed|Tomorrow)/)).toBeTruthy()
    await user.keyboard("{Enter}")
    expect((await waitForSent("add")).body).toEqual({ text: "buy solder #Rocketry due tomorrow ~30m" })
    await waitFor(() => expect((line as HTMLInputElement).value).toBe(""))
    await user.type(line, "something else")
    await user.keyboard("{Escape}")
    expect((line as HTMLInputElement).value).toBe("")
  })

  it("is empty the moment a line is sent, so the next can be typed while it's on its way (24 Nov)", async () => {
    const { user, line } = await drawer()
    const held = holdCommand("add")
    try {
      await user.type(line, "quick drawer one due fri{Enter}")
      await waitFor(() => expect((line as HTMLInputElement).value).toBe(""))
      await user.type(line, "quick drawer two due fri{Enter}")
      await user.type(line, "and th")
      held.release()
      // both on the server, once each (the drawer's list, on a server other files have filled, may not show them)
      await waitFor(async () => {
        const titles = (await friday.q<Item[]>("items", { status: "all" })).map((i) => i.title).filter((t) => t.startsWith("quick drawer"))
        expect(titles.sort()).toEqual(["quick drawer one", "quick drawer two"])
      }, { timeout: 20_000 })
      expect((line as HTMLInputElement).value).toBe("and th")
    } finally {
      held.restore()
    }
  })

  it("adds lines in the order you typed them, however long one takes to be read (27 Dec)", async () => {
    const { user, line } = await drawer()
    const restore = slowQuery("parse", "slow drawer one", 1200)
    const titles = ["slow drawer one", "quick after two", "quick after three"]
    try {
      for (const title of titles) await user.type(line, `${title} due fri{Enter}`)
      const ids = await waitFor(async () => {
        const items = await friday.q<Item[]>("items", { status: "all" })
        const found = titles.map((title) => items.find((i) => i.title === title)?.id ?? 0)
        expect(Math.min(...found)).toBeGreaterThan(0)
        return found
      }, { timeout: 20_000 })
      expect(ids).toEqual([...ids].sort((a, b) => a - b))
    } finally {
      restore()
    }
  })

  it("lists by when or by tag, sorted as asked, and keeps the view for next time", async () => {
    const { user, aside } = await drawer()
    await user.click(view(aside, "When"))
    expect(window.localStorage.getItem("friday-drawer-view")).toBe("When")
    const sort = within(aside).getByRole("button", { name: "Next up" })
    await user.click(sort)
    await user.click(within(aside).getByRole("radio", { name: "Title" }))
    expect(within(aside).getByRole("button", { name: "Title" })).toBeTruthy()
    await user.click(view(aside, "Tag"))
    expect(await within(aside).findByText("MATH 1910")).toBeTruthy()
    expect(within(aside).getByText("No tag")).toBeTruthy()
    await user.click(view(aside, "Due"))
    expect(within(aside).queryByRole("button", { name: "Title" })).toBeNull()
  })

  it("shows an overdue task's warning whole, on a line of its own and in its tooltip", async () => {
    // 18 Nov, a client's notes: "edit article draft · 9h overdue · 10:15 · Friday has i…", the yellow warning cut off
    // at the end of the row's second line, "and can't view the full text anywhere"
    const due = new Date(Date.now() - 9 * 3_600_000)
    const at = `${ymd(0)}T${String(due.getHours()).padStart(2, "0")}:${String(due.getMinutes()).padStart(2, "0")}`
    const title = "edit article draft, the overdue one with a long warning"
    const made = await friday.c<{ result: { item: { id: number } } }>("add", { title, preset: "Assignment", due: at, duration_min: 41, firmness: "hard" })
    const id = made.result.item.id
    await waitFor(async () => {
      const s = await friday.q<{ late_items: { item_id: number }[]; slipping: { item_id: number }[] }>("status")
      expect([...s.late_items, ...s.slipping].map((l) => l.item_id)).toContain(id)
    }, { timeout: 30_000, interval: 500 })
    const { aside } = await drawer()
    const row = await rowIn(aside, title)
    const warning = await within(row).findByText(/^Friday has (it .+ late|no time for it)$/, {}, { timeout: 10_000 })
    // never inside a line cut short with an ellipsis
    for (let el: HTMLElement | null = warning; el && el !== row; el = el.parentElement) expect(el.style.textOverflow).not.toBe("ellipsis")
    expect(row.getAttribute("title")).toContain(warning.textContent as string)
    await friday.c("drop", { id })
  }, 90_000)

  it("ticks a task done from its row", async () => {
    const title = await dueThisWeek()
    const { id } = (await friday.q<Item[]>("items", { status: "all" })).find((i) => i.title === title && i.status === "todo") as Item
    const { user, aside } = await drawer()
    const hw = await rowIn(aside, title)
    await user.click(within(hw).getByRole("checkbox", { name: "Mark done" }))
    expect((await waitForSent("done")).body).toEqual({ id })
    await waitFor(async () => expect((await friday.q<Item[]>("items", { status: "all" })).find((i) => i.id === id)?.status).toBe("done"))
    await friday.c("reopen", { id }) // open again, for the tests after
  })

  it("opens a task on the To-do page with a click, or Enter", async () => {
    const { user, aside } = await drawer()
    await user.click(await rowIn(aside, await dueThisWeek()))
    await waitFor(() => expect(window.location.hash).toMatch(/^#\/todo\?item=\d+$/))
    expect(await screen.findByText("Planned sessions")).toBeTruthy()
  })

  it("renames a task by double-clicking its name, as the To-do page does", async () => {
    const task = await dueThisWeek()
    const renamed = `${task} (renamed)`
    const { user, aside } = await drawer()
    const row = await rowIn(aside, task)
    await user.dblClick(nameIn(row, task))
    const box = within(aside).getByRole("textbox", { name: "Name" }) as HTMLInputElement
    expect(box.value).toBe(task)
    expect(window.location.hash).not.toMatch(/todo\?item=/) // the double-click didn't open it too
    await user.clear(box)
    await user.type(box, `${renamed}{Enter}`)
    const { body } = await waitForSent("edit")
    expect(body).toEqual({ id: expect.any(Number), title: renamed })
    expect(within(aside).queryByRole("textbox", { name: "Name" })).toBeNull()
    const id = (body as { id: number }).id
    // the rename saved before it's put back: sent at once, the two could land in either order and leave it renamed
    await waitFor(async () => expect((await friday.q<Item[]>("items")).find((i) => i.id === id)?.title).toBe(renamed))
    await friday.c("edit", { id, title: task }) // the other tests use it
  })

  it("leaves the name as it was on Escape", async () => {
    const task = await dueThisWeek()
    const { user, aside } = await drawer()
    const row = await rowIn(aside, task)
    await user.dblClick(nameIn(row, task))
    await user.type(within(aside).getByRole("textbox", { name: "Name" }), " changed{Escape}")
    expect(within(aside).queryByRole("textbox", { name: "Name" })).toBeNull()
    expect(nameIn(row, task)).toBeTruthy()
  })

  it("still opens a task with one click on its name", async () => {
    const task = await dueThisWeek()
    const { user, aside } = await drawer()
    await user.click(nameIn(await rowIn(aside, task), task))
    await waitFor(() => expect(window.location.hash).toMatch(/^#\/todo\?item=\d+$/))
  })

  it("opens a task with the keyboard too", async () => {
    const { user, aside } = await drawer()
    ;(await rowIn(aside, await dueThisWeek())).focus()
    await user.keyboard("{Enter}")
    await waitFor(() => expect(window.location.hash).toMatch(/^#\/todo\?item=\d+$/))
  })

  it("picks several with ⌘-click and Shift-click, changes them from its bar of icons, and Escape lets go", async () => {
    const tomorrow = new Date(Date.now() + 86_400_000)
    const day = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`
    const task = await dueThisWeek()
    await friday.c("add", { title: "Rocket poster", due: `${day}T17:00`, duration_min: 60 })
    const { user, aside } = await drawer()
    await user.keyboard("{Meta>}")
    await user.click(await rowIn(aside, "Rocket poster"))
    await user.click(await rowIn(aside, task))
    await user.keyboard("{/Meta}")
    const bar = await screen.findByRole("toolbar", { name: "2 tasks picked" })
    expect(within(bar).getByText(/Drag them onto the calendar or a day · Esc to clear/)).toBeTruthy()
    await user.click(within(bar).getByRole("button", { name: "Kind" }))
    await user.click(within(bar).getByRole("button", { name: "Errand" }))
    expect((await waitForSent("edit")).body).toMatchObject({ preset: "Errand" })
    await user.keyboard("{Shift>}")
    await user.click(await rowIn(aside, "Prep: PHYS 1112 Prelim 2"))
    await user.keyboard("{/Shift}")
    expect(await screen.findByRole("toolbar", { name: /tasks picked/ })).toBeTruthy()
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("toolbar")).toBeNull())
  })

  it("goes to the full To-do page", async () => {
    const { user, aside } = await drawer()
    await user.click(within(aside).getByRole("button", { name: "Open full to-do" }))
    await waitFor(() => expect(window.location.hash).toBe("#/todo"))
  })

  it("is made wider by dragging its left edge", async () => {
    const { aside } = await drawer()
    const edge = within(aside).getByRole("separator", { name: "Drag to resize" })
    expect(window.localStorage.getItem("friday-drawer-width")).toBeNull()
    fireEvent.pointerDown(edge, { clientX: 1000 })
    fireEvent.pointerMove(window, { clientX: 900 })
    fireEvent.pointerUp(window, { clientX: 900 })
    // 100px further left: 100px wider than the 340 it starts at, and kept for next time.
    expect(window.localStorage.getItem("friday-drawer-width")).toBe("440")
    fireEvent.pointerMove(window, { clientX: 700 })
    expect(window.localStorage.getItem("friday-drawer-width")).toBe("440")
  })
})
