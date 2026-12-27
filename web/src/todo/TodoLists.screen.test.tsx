// What the To-do page and its drawer list and count (23 Dec, the audit): a repeating to-do once, wherever it's listed;
// what you picked and see, not what another list held; a change said of as many as it changed; nothing said to be empty
// before the list has come. Over Alex's sample, a real server behind it.
import { configure, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { type Item, query } from "@/api/client"
import { addDays } from "@/lib/time"
import { friday, openFriday, sent } from "@/test/friday"
import { later, stub } from "@/test/stub"
import { DEFAULT_VIEW } from "./todoView"

configure({ asyncUtilTimeout: 8000 })

const made: number[] = []
const undo: (() => unknown)[] = []
afterEach(async () => {
  for (const back of undo.splice(0).reverse()) await back()
  for (const id of made.splice(0)) await friday.c("drop", { id }).catch(() => {})
  await friday.c("settings_set", { key: "todo_view", value: DEFAULT_VIEW })
})
const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
async function add(title: string, over: object = {}) {
  const item = (await friday.c<{ result: { item: Item } }>("add", { title, preset: "Errand", due: `${addDays(await today(), 6)}T23:59`, duration_min: 15, ...over })).result.item
  made.push(item.id)
  return item
}
/** A to-do every day, taken away again with all its times: its first one. */
async function daily(title: string) {
  const { series_id } = (await friday.c<{ result: { series_id: number } }>("add", { title, preset: "Errand", duration_min: 15, every: "day" })).result
  undo.push(() => friday.c("series_delete", { id: series_id }))
  const times = (await friday.q<Item[]>("items")).filter((i) => i.series_id === series_id)
  expect(times.length).toBeGreaterThan(50)
  return times.sort((a, b) => (a.release ?? "").localeCompare(b.release ?? ""))[0]
}
const TIP = ": click for everything about it, double-click the title to rename"
const rows = (title: string) => screen.queryAllByTitle(`${title}${TIP}`)
const row = (title: string) => screen.findByTitle(`${title}${TIP}`, {}, { timeout: 15_000 })
const list = (name: string) => within(screen.getByRole("group", { name: "List" })).getByRole("button", { name })
const open = () => Number(/(\d+) open/.exec(document.querySelector(".fr-page-head .fr-head-note")?.textContent ?? "")?.[1])
const dataTransfer = () => ({ data: {} as Record<string, string>, types: [] as string[], effectAllowed: "", dropEffect: "", setData(k: string, v: string) { this.data[k] = v; this.types.push(k) }, getData(k: string) { return this.data[k] ?? "" }, setDragImage() {} })

describe("a to-do that comes back every day", () => {
  it("is one row on the Due list, as the header counts it and ⌘A picks it", async () => {
    await daily("Water the plants daily")
    const { user } = await openFriday("/todo?list=Due")
    await row("Water the plants daily")
    expect(rows("Water the plants daily")).toHaveLength(1)
    const shown = document.querySelectorAll("[data-todo-row]").length
    expect(open()).toBe(shown)
    await user.keyboard("{Meta>}a{/Meta}")
    expect(await screen.findByRole("toolbar", { name: `${shown} tasks picked` })).toBeTruthy()
  })

  it("counts once in the drawer's number, as on the page", async () => {
    await daily("Stretch daily")
    const { user } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: "To-do list" }))
    const aside = (await screen.findByPlaceholderText("Add a to-do")).closest("aside") as HTMLElement
    const items = await friday.q<Item[]>("items")
    const parents = new Set(items.filter((i) => i.parent_id != null).map((i) => i.parent_id))
    const once = new Set(items.filter((i) => !parents.has(i.id)).map((i) => (i.series_id != null ? `s${i.series_id}` : `i${i.id}`)))
    await waitFor(() => expect(within(aside).getByText("To-do").nextElementSibling?.textContent).toBe(String(once.size)))
  })

  it("keeps its open time in its section with Show done on, and its last done one under Done", async () => {
    const first = await daily("Feed the cat daily")
    await friday.c("done", { id: first.id })
    await friday.c("settings_set", { key: "todo_view", value: { ...DEFAULT_VIEW, show_done: true } })
    await openFriday("/todo")
    await waitFor(() => expect(rows("Feed the cat daily")).toHaveLength(2), { timeout: 15_000 })
    const sections = rows("Feed the cat daily").map((r) => r.closest("section")?.firstElementChild?.firstElementChild?.textContent)
    expect(sections).toEqual(["Errands", "Done"])
  })
})

describe("what's picked", () => {
  it("is what you see: a drag leaves alone what was picked on another list", async () => {
    for (const title of ["Pick A", "Pick B"]) await add(title)
    const c = await add("Pick C", { long_term: true })
    const { user } = await openFriday("/todo")
    await user.keyboard("{Meta>}")
    await user.click(await row("Pick A"))
    await user.click(await row("Pick B"))
    await user.keyboard("{/Meta}")
    await screen.findByRole("toolbar", { name: "2 tasks picked" })
    await user.click(list("Long term"))
    await user.keyboard("{Meta>}")
    await user.click(await row("Pick C"))
    await user.keyboard("{/Meta}")
    expect(await screen.findByRole("toolbar", { name: "1 task picked" })).toBeTruthy()
    const dt = dataTransfer()
    fireEvent.dragStart(await row("Pick C"), { dataTransfer: dt })
    expect(dt.data["text/x-friday-item"]).toBe(String(c.id))
    // back on Short term, nothing is still picked there
    await user.click(list("Short term"))
    await row("Pick A")
    expect(screen.queryByRole("toolbar")).toBeNull()
  })

  it("leaves one ticked off meanwhile out of a drag of the others", async () => {
    await add("Tick A")
    const [b, c] = [await add("Tick B"), await add("Tick C")]
    const { user } = await openFriday("/todo")
    await user.keyboard("{Meta>}")
    for (const t of ["Tick A", "Tick B", "Tick C"]) await user.click(await row(t))
    await user.keyboard("{/Meta}")
    await user.click(within(await row("Tick A")).getByRole("checkbox"))
    await waitFor(() => expect(rows("Tick A")).toHaveLength(0))
    const dt = dataTransfer()
    fireEvent.dragStart(await row("Tick B"), { dataTransfer: dt })
    expect(dt.data["text/x-friday-item"].split(",").map(Number).sort()).toEqual([b.id, c.id].sort())
  })
})

describe("a change to several", () => {
  it("says how many it changed, not how many were picked", async () => {
    await add("Said A")
    const b = await add("Said B")
    const refused = stub("done", (body) => ((body as { id: number }).id === b.id ? new Response(JSON.stringify({ detail: "Not that one" }), { status: 409, headers: { "content-type": "application/json" } }) : undefined))
    undo.push(refused.restore)
    const { user } = await openFriday("/todo")
    await user.keyboard("{Meta>}")
    await user.click(await row("Said A"))
    await user.click(await row("Said B"))
    await user.keyboard("{/Meta}")
    await user.click(within(await screen.findByRole("toolbar")).getByRole("button", { name: "Done" }))
    expect(await screen.findByText(/^Marked 1 task done\./)).toBeTruthy()
    expect(refused.asked).toHaveLength(2)
  })
})

describe("the name on a row", () => {
  it("double-clicked is renamed without its details opening on the way; clicked once, they open", async () => {
    await add("Name me")
    const { user } = await openFriday("/todo")
    const hashes: string[] = []
    const note = () => hashes.push(window.location.hash)
    window.addEventListener("hashchange", note)
    undo.push(() => window.removeEventListener("hashchange", note))
    await user.dblClick(within(await row("Name me")).getByText("Name me"))
    expect(screen.getByRole("textbox", { name: "Title" })).toBeTruthy()
    expect(screen.queryByText("Planned sessions")).toBeNull()
    expect(hashes.filter((h) => /item=/.test(h))).toEqual([])
    await new Promise((r) => setTimeout(r, 400)) // nor once the wait for a second click is over
    expect(window.location.hash).not.toMatch(/item=/)
    await user.keyboard("{Escape}")
    await user.click(within(await row("Name me")).getByText("Name me"))
    expect(await screen.findByText("Planned sessions")).toBeTruthy()
    expect(sent.filter((s) => s.name === "edit")).toEqual([])
  })
})

describe("the words at the foot of the list", () => {
  it("say what a drag does in the view you're in, and nothing of one where there's none", async () => {
    const { user } = await openFriday("/todo")
    const hint = () => screen.getByText(/Type it the way you’d say it/).textContent ?? ""
    await waitFor(() => expect(hint()).toMatch(/onto another section to change its kind\.$/))
    const by = async (name: string) => {
      await user.click(screen.getByRole("button", { name: "View options" }))
      await user.click(screen.getByRole("button", { name }))
      await user.keyboard("{Escape}")
    }
    await by("By tag")
    await waitFor(() => expect(hint()).toMatch(/onto another section to give it that tag\.$/))
    await by("By when")
    await waitFor(() => expect(hint()).toMatch(/pick several\.$/))
    await user.click(list("Due"))
    expect(hint()).toMatch(/pick several\.$/)
  })
})

describe("before the list has come", () => {
  // Reads take turns, four at once, for the whole file (api/client.ts): one the last test's page left waiting would be
  // held here in this page's place, and nothing at all would come. This one's answer means those before it have gone.
  beforeEach(async () => void (await query("status")))

  it("the page counts nothing and calls nothing empty; turning Show done on keeps its rows", async () => {
    await add("Still there")
    const first = later<void>()
    let wait: Promise<void> | null = first.promise
    undo.push(() => first.give())
    undo.push(stub("items", async () => (await wait, undefined)).restore)
    const { user } = await openFriday("/todo")
    await screen.findByText("Errands", {}, { timeout: 15_000 }) // as long as a row may take
    expect(document.body.textContent).not.toMatch(/0 open|nothing yet|Nothing left/)
    await user.click(list("Due"))
    expect(screen.queryByText("Nothing has a due date.")).toBeNull()
    first.give()
    await row("Still there")
    expect(open()).toBeGreaterThan(0)
    const second = later<void>()
    wait = second.promise
    undo.push(() => second.give())
    await user.click(screen.getByRole("button", { name: "View options" }))
    await user.click(screen.getByRole("button", { name: "Show done" }))
    await waitFor(async () => expect((await friday.q<{ todo_view: { show_done: boolean } }>("settings")).todo_view.show_done).toBe(true))
    expect(rows("Still there")).toHaveLength(1)
    second.give()
  })

  it("the drawer says nothing of what's due", async () => {
    const answer = later<void>()
    undo.push(() => answer.give())
    undo.push(stub("items", async () => (await answer.promise, undefined)).restore)
    const { user } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: "To-do list" }))
    const aside = (await screen.findByPlaceholderText("Add a to-do")).closest("aside") as HTMLElement
    expect(within(aside).queryByText(/Nothing due in the next week/)).toBeNull()
    expect(within(aside).getByText("To-do").nextElementSibling?.textContent).toBe("")
    answer.give()
    await waitFor(() => expect(within(aside).getByText("To-do").nextElementSibling?.textContent).toMatch(/^\d+$/))
  })
})
