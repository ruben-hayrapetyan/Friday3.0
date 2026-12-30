// Search (⌘K): to-dos, events, projects, pages and actions, filtered as you type, opened with a click or ↑↓ and
// Enter; with nothing matching, Enter adds what you typed as a to-do.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { friday, openFriday, sent, waitForSent } from "@/test/friday"
import { later, stub } from "@/test/stub"
import { PAGES } from "./pages"

type User = Awaited<ReturnType<typeof openFriday>>["user"]
const route = () => window.location.hash.replace(/^#/, "")
const dialog = () => within(screen.getByRole("dialog", { name: "Search" }))

async function search(user: User, text: string) {
  await user.keyboard("{Meta>}k{/Meta}")
  const box = await screen.findByRole("textbox", { name: "Search" })
  await waitFor(() => expect(document.activeElement).toBe(box))
  if (text) await user.type(box, text)
  return box
}

type Item = { id: number; title: string; status: string; when: string; start: string | null }

describe("search", () => {
  it("opens from the plan's button with everything to go to and do, and closes on a click outside", async () => {
    const { user } = await openFriday("/")
    await user.click(screen.getByRole("button", { name: "Search (⌘K)" }))
    await screen.findByRole("dialog", { name: "Search" })
    for (const group of ["Go to", "Actions"]) expect(dialog().getByText(group)).toBeTruthy()
    expect(dialog().getByRole("button", { name: /Shove: take time back/ })).toBeTruthy()
    expect(dialog().getByText("↑↓ to move")).toBeTruthy()
    await user.click(screen.getByRole("dialog", { name: "Search" }).previousElementSibling as HTMLElement)
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull())
  })

  it("finds open to-dos by their title, and opens one in the To-do page", async () => {
    const items = await friday.q<Item[]>("items")
    const task = items.find((i) => i.status === "todo" && i.when !== "fixed" && i.title.length > 4)!
    const { user } = await openFriday("/")
    await search(user, task.title.slice(0, 5))
    expect(await dialog().findByText("To-dos", {}, { timeout: 5000 })).toBeTruthy()
    await user.click(dialog().getAllByRole("button", { name: new RegExp(task.title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) })[0])
    await waitFor(() => expect(route()).toBe(`/todo?item=${task.id}`))
    expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull()
  })

  it("finds calendar events, and opens one in the drawer on its day", async () => {
    const { user } = await openFriday("/todo")
    await search(user, "Lecture")
    expect(await dialog().findByText("Events")).toBeTruthy()
    const hit = dialog().getAllByRole("button").find((b) => /Lecture/.test(b.textContent ?? "") && b.querySelector(".ph-repeat, .ph-calendar-blank"))!
    const title = hit.querySelectorAll("span")[1]?.textContent ?? ""
    await user.click(hit)
    await waitFor(() => expect(route()).toBe("/"))
    await waitFor(() => expect((screen.getByRole("textbox", { name: "Title" }) as HTMLInputElement).value).toBe(title))
  })

  it("Enter opens the first thing it found", async () => {
    const { user } = await openFriday("/")
    await search(user, "Integrations")
    await user.keyboard("{Enter}")
    await waitFor(() => expect(route()).toBe("/settings/integrations"))
  })

  it("finds projects, and opens one", async () => {
    const projects = await friday.q<{ item: { id: number; title: string } }[]>("projects")
    if (!projects.length) return
    const { user } = await openFriday("/")
    await search(user, projects[0].item.title)
    expect(dialog().getByText("Projects")).toBeTruthy()
    await user.click(dialog().getAllByRole("button", { name: /project$/ })[0])
    await waitFor(() => expect(route()).toMatch(/^\/projects\?id=\d+/))
  })

  it("goes to pages and settings by name", async () => {
    const { user } = await openFriday("/")
    await search(user, "repeating")
    await user.click(dialog().getByRole("button", { name: "Repeating" }))
    await waitFor(() => expect(route()).toBe("/settings/repeating"))
    await search(user, "sleep")
    await user.click(dialog().getByRole("button", { name: "Insights → Sleep" }))
    await waitFor(() => expect(route()).toBe("/insights?tab=sleep"))
  })

  it("moves through what it found with ↑ and ↓, and opens it with Enter", async () => {
    const { user } = await openFriday("/")
    await search(user, "insights")
    // Insights, Insights → Sleep, Insights → Meals
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowUp}{ArrowDown}{Enter}")
    await waitFor(() => expect(route()).toBe("/insights?tab=meals"))
  })

  it("with nothing matching, says Enter adds it as a to-do, and does", async () => {
    const { user } = await openFriday("/")
    await search(user, "zqxj buy stamps")
    expect(await dialog().findByText("Nothing matches. Press Enter to add it as a to-do.")).toBeTruthy() // once the events are in (23 Dec)
    await user.keyboard("{Enter}")
    expect((await waitForSent("add")).body).toEqual({ text: "zqxj buy stamps" })
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull(), { timeout: 10_000 })
    await waitFor(async () => expect((await friday.q<Item[]>("items")).some((i) => /zqxj buy stamps/i.test(i.title))).toBe(true), { timeout: 10_000 })
  })

  it("adds it once when Enter is pressed again while it's being added", async () => {
    // the audit, 12 Nov: a second Enter (or a held one) before the first add answered made the to-do twice
    const { user } = await openFriday("/")
    await search(user, "zqxj post the letter")
    await user.keyboard("{Enter}{Enter}")
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull(), { timeout: 10_000 })
    expect(sent.filter((c) => c.name === "add" && (c.body as { text?: string }).text === "zqxj post the letter")).toHaveLength(1)
  })

  it("with nothing matching, ↓ then Enter still asks the AI", async () => {
    const { user } = await openFriday("/")
    await search(user, "zqxj what should I do")
    await user.keyboard("{ArrowDown}{Enter}")
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull())
    expect(sent.some((c) => c.name === "add")).toBe(false)
  })

  it("runs its actions: Shove, Pace, the brief, late work, other ways, the tour and setup", async () => {
    const { user } = await openFriday("/")
    await search(user, "shove")
    await user.click(dialog().getByRole("button", { name: /Shove: take time back/ }))
    expect(await screen.findByText("Friday moves work out of it, or tells you what would go late.")).toBeTruthy()
    await user.keyboard("{Escape}")
    await search(user, "pace")
    await user.click(dialog().getByRole("button", { name: /Change pace/ }))
    expect(await screen.findByText("How hard Friday pushes for a while. Deadlines hold whatever you pick.")).toBeTruthy()
    await user.keyboard("{Escape}")
    await search(user, "brief")
    await user.click(dialog().getByRole("button", { name: /Morning brief/ }))
    expect(await screen.findByText(/^Good (morning|afternoon|evening)$/)).toBeTruthy()
    await user.keyboard("{Escape}")
    await search(user, "what gives")
    await user.click(dialog().getByRole("button", { name: /What gives when it can't all fit/ }))
    expect(await screen.findByText(/Everything fits|won’t make it|Working out what could give/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Cancel" }))
    await search(user, "tour")
    await user.click(dialog().getByRole("button", { name: /Take the tour of Friday/ }))
    expect(await screen.findByRole("dialog", { name: /^Tour of Friday/ })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "End the tour" }))
    await search(user, "set up")
    await user.click(dialog().getByRole("button", { name: /Set up Friday/ }))
    expect(await screen.findByRole("heading", { name: "Fit Friday to your week again." })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Close" }))
  })

})

// 23 Dec, the audit: the arrows took the choice out of sight, a mouse at rest took it from the first match, and a click
// on a heading left Escape, the arrows and Enter dead.
describe("what's picked in search", () => {
  const box = () => screen.getByRole("textbox", { name: "Search" })
  const picked = () => document.getElementById(box().getAttribute("aria-activedescendant") ?? "")

  it("stays in view as the arrows move it, and is said to a screen reader", async () => {
    const seen = vi.fn()
    const was = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = function (this: Element, how) {
      seen(this, how)
    }
    try {
      const { user } = await openFriday("/")
      await search(user, "insights")
      expect(picked()?.textContent).toMatch(/^Insights/)
      seen.mockClear()
      await user.keyboard("{ArrowDown}{ArrowDown}")
      expect(picked()?.textContent).toMatch(/^Insights → Meals/)
      expect(seen).toHaveBeenLastCalledWith(picked(), { block: "nearest" })
      await user.keyboard("{ArrowUp}")
      expect(picked()?.textContent).toMatch(/^Insights → Sleep/)
      expect(seen).toHaveBeenLastCalledWith(picked(), { block: "nearest" })
    } finally {
      Element.prototype.scrollIntoView = was
    }
  })

  it("isn't taken by a mouse at rest where the rows appear; moving the mouse picks a row", async () => {
    const { user } = await openFriday("/")
    await search(user, "insights")
    const meals = dialog().getByRole("button", { name: "Insights → Meals" })
    // what a browser sends when a row is drawn under a pointer that hasn't moved
    fireEvent.pointerOver(meals, { clientX: 400, clientY: 300 })
    fireEvent.mouseOver(meals, { clientX: 400, clientY: 300 })
    fireEvent.pointerMove(meals, { clientX: 400, clientY: 300 })
    expect(picked()?.textContent).not.toMatch(/Meals/)
    fireEvent.pointerMove(meals, { clientX: 402, clientY: 301 })
    expect(picked()?.textContent).toMatch(/Meals/)
    // typing starts again at the first match, and the row that comes under the mouse doesn't take it
    await user.type(box(), " →")
    expect(picked()?.textContent).toMatch(/Sleep/)
    fireEvent.pointerMove(dialog().getByRole("button", { name: "Insights → Meals" }), { clientX: 402, clientY: 301 })
    expect(picked()?.textContent).toMatch(/Sleep/)
  })

  it("Escape closes it after a click on a heading or the foot, and the box keeps the keys", async () => {
    const { user } = await openFriday("/")
    await search(user, "insights")
    await user.click(dialog().getByText("Go to"))
    expect(document.activeElement).toBe(box())
    await user.click(dialog().getByText("Esc to close"))
    await user.keyboard("{ArrowDown}")
    expect(picked()?.textContent).toMatch(/Sleep/)
    act(() => box().blur())
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull())
  })
})

describe("while events are still being looked for", () => {
  // 23 Dec, the audit: Enter pressed quickly on an event's name made a to-do of it, and "Nothing matches" flashed at
  // every letter
  const event = { id: 990, title: "Zqxj recital", start: "2027-03-04T19:00", end: "2027-03-04T21:00", series_id: null }
  it("nothing is said to be missing, and Enter waits: an event found is opened, not added", async () => {
    const answer = later<unknown[]>()
    const looking = stub("events", (_, url) => (/text=zqxj\+?(%20)?recital/i.test(url) ? answer.promise : []))
    try {
      const { user } = await openFriday("/todo")
      await search(user, "zqxj recital")
      expect(dialog().queryByText(/Nothing matches/)).toBeNull()
      await user.keyboard("{Enter}")
      expect(sent.some((c) => c.name === "add")).toBe(false)
      answer.give([event])
      await waitFor(() => expect(route()).toBe("/"))
      expect(sent.some((c) => c.name === "add")).toBe(false)
    } finally {
      looking.restore()
    }
  })
  it("Enter pressed early adds the to-do once the answer is that there's none", async () => {
    const answer = later<unknown[]>()
    const looking = stub("events", (_, url) => (/zqxj/i.test(url) ? answer.promise : undefined))
    try {
      const { user } = await openFriday("/")
      await search(user, "zqxj ring the vet")
      await user.keyboard("{Enter}{Enter}")
      expect(sent.some((c) => c.name === "add")).toBe(false)
      answer.give([])
      await waitForSent("add")
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Search" })).toBeNull(), { timeout: 10_000 })
      expect(sent.filter((c) => c.name === "add")).toHaveLength(1)
    } finally {
      looking.restore()
    }
  })
  it("the events found stay listed while the next letter is looked up", async () => {
    const answer = later<unknown[]>()
    const looking = stub("events", (_, url) => (/zqxjr/i.test(url) ? answer.promise : [{ ...event, title: "Zqxjr recital" }]))
    try {
      const { user } = await openFriday("/")
      await search(user, "zqxj")
      expect(await dialog().findByText("Zqxjr recital")).toBeTruthy()
      await user.keyboard("r")
      expect(dialog().getByText("Zqxjr recital")).toBeTruthy()
      answer.give([])
      await waitFor(() => expect(dialog().queryByText("Zqxjr recital")).toBeNull())
    } finally {
      looking.restore()
    }
  })
})

describe("settings in search", () => {
  it("every settings page is found by its name (23 Dec, the audit: five weren't)", async () => {
    const { user } = await openFriday("/settings/appearance")
    const pages = await waitFor(() => {
      const links = [...document.querySelectorAll<HTMLAnchorElement>('[data-tour="settings-nav"] a')].map((a) => a.getAttribute("href")!.replace(/^#/, ""))
      expect(links.length).toBeGreaterThan(10)
      return links
    })
    await search(user, "")
    const listed = PAGES.map(([, to]) => to)
    expect(pages.filter((to) => !listed.includes(to))).toEqual([])
    expect(dialog().queryByRole("button", { name: /^Devices/ })).toBeNull() // nowhere for them to join yet (25 Dec)
    for (const name of ["Breaks", "Inbox notifications", "Tokens", "Updates", "Advanced"]) expect(dialog().getByRole("button", { name: new RegExp(`^${name}`) })).toBeTruthy()
    await user.type(screen.getByRole("textbox", { name: "Search" }), "updates")
    await user.keyboard("{Enter}")
    await waitFor(() => expect(route()).toBe("/settings/updates"))
  })
})

// 24 Dec, the audit: a holiday was "Thu 12am", "Thu, Nov 26, 12am" further off, and "12am" on its own day
describe("a whole-day event found", () => {
  it("says its day and no time; a timed one says both, at midnight too", async () => {
    const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
    const day = (n: number) => new Date(Date.parse(`${today}T00:00Z`) + n * 86_400_000).toISOString().slice(0, 10)
    const event = (id: number, title: string, start: string, end: string) => ({ id, title, start, end, when: "fixed", status: "todo", series_id: null })
    const events = stub("events", () => [
      event(9001, "Zeal today", `${day(0)}T00:00`, `${day(1)}T00:00`),
      event(9002, "Zeal soon", `${day(2)}T00:00`, `${day(3)}T00:00`),
      event(9003, "Zeal trip", `${day(20)}T00:00`, `${day(23)}T00:00`),
      event(9004, "Zeal night train", `${day(2)}T00:00`, `${day(2)}T06:00`),
    ])
    try {
      const { user } = await openFriday("/")
      await search(user, "zeal")
      const said = async (title: string) => (await dialog().findByRole("button", { name: new RegExp(title) }, { timeout: 5000 })).textContent
      const weekday = new Date(`${day(2)}T12:00Z`).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" })
      expect(await said("Zeal today")).toBe("Zeal todaytoday")
      expect(await said("Zeal soon")).toBe(`Zeal soon${weekday}`)
      expect(await said("Zeal trip")).toMatch(/^Zeal trip\w{3}, \w{3} \d+$/)
      expect(await said("Zeal night train")).toBe(`Zeal night train${weekday} 12am`)
    } finally {
      events.restore()
    }
  })
})
