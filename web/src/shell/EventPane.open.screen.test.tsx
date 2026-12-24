// An event open beside the plan while other things happen (23 Dec, the audit): it moved elsewhere, its answer coming
// late, a calendar that refused it, the to-do list asked for; and an event opened from another page.
import { act, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { dayLabel } from "@/lib/format"
import { friday, holdCommand, openFriday, waitForSent } from "@/test/friday"

const field = (name: string) => screen.getByRole("textbox", { name }) as HTMLInputElement
type User = Awaited<ReturnType<typeof openFriday>>["user"]

function dayOn(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}
async function event(title: string, more: object = {}): Promise<number> {
  const day = dayOn(3)
  return (await friday.c<{ result: { item: { id: number } } }>("add", { title, when: "fixed", start: `${day}T14:00`, end: `${day}T15:00`, ...more })).result.item.id
}
async function openEvent(user: User, title: string) {
  await user.keyboard("{Meta>}k{/Meta}")
  await user.type(await screen.findByRole("textbox", { name: "Search" }), title)
  const dialog = screen.getByRole("dialog", { name: "Search" })
  await user.click((await within(dialog).findAllByRole("button", { name: new RegExp(`^${title}`) }))[0])
  await waitFor(() => expect(field("Title").value).toBe(title))
}
const listed = () => document.querySelector("[data-tour=drawer-add]") !== null

describe("an event open while it's changed elsewhere", () => {
  it("shows its new time, and saving a note leaves it there", async () => {
    const id = await event("Moved meanwhile")
    const { user, client } = await openFriday("/")
    await openEvent(user, "Moved meanwhile")
    await user.type(field("Notes"), "Bring the slides")
    const day = dayOn(3)
    await friday.c("edit", { id, start: `${day}T16:00`, end: `${day}T17:00` })
    await act(() => client.invalidateQueries()) // what Friday's live updates do in a browser
    await waitFor(() => expect(field("Starts").value).toMatch(/^4/))
    await user.click(screen.getByRole("button", { name: "Save" }))
    expect((await waitForSent("edit")).body).toEqual({ id, notes: "Bring the slides" })
    await waitFor(async () => expect((await friday.q<{ item: { notes: string; start: string } }>("item", { id: String(id) })).item).toMatchObject({ notes: "Bring the slides", start: `${day}T16:00` }))
  })

  it("opened and saved as it was, sends nothing", async () => {
    await event("Only looked at")
    const { user } = await openFriday("/")
    await openEvent(user, "Only looked at")
    await user.click(screen.getByRole("button", { name: "Save" }))
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Title" })).toBeNull())
    await expect(waitForSent("edit", 300)).rejects.toThrow()
  })
})

describe("an event whose answer comes late", () => {
  it("closes only its own pane: another opened meanwhile stays, with what's typed, and can be saved", async () => {
    await event("Saved first")
    const second = await event("Opened second")
    const { user } = await openFriday("/")
    await openEvent(user, "Saved first")
    await user.type(field("Notes"), "one")
    const held = holdCommand("edit")
    try {
      await user.click(screen.getByRole("button", { name: "Save" }))
      await openEvent(user, "Opened second")
      await user.type(field("Notes"), "two")
    } finally {
      held.release()
      held.restore()
    }
    await screen.findByText("Saved Saved first")
    expect(field("Title").value).toBe("Opened second")
    expect(field("Notes").value).toBe("two")
    await waitForSent("edit")
    await user.click(screen.getByRole("button", { name: "Save" }))
    expect((await waitForSent("edit")).body).toEqual({ id: second, notes: "two" })
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Title" })).toBeNull())
  })
})

describe("an event Friday refuses to save", () => {
  it("stays open as you wrote it", async () => {
    await event("Refused save")
    const { user } = await openFriday("/")
    await openEvent(user, "Refused save")
    await user.type(field("Notes"), "a long note")
    const real = globalThis.fetch
    globalThis.fetch = window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes("/api/c/edit") ? new Response(JSON.stringify({ message: "Friday is busy" }), { status: 422 }) : real(input, init)) as typeof fetch
    try {
      await user.click(screen.getByRole("button", { name: "Save" }))
      expect(await screen.findByText("Friday is busy")).toBeTruthy()
    } finally {
      globalThis.fetch = window.fetch = real
    }
    await act(() => new Promise((r) => setTimeout(r, 100)))
    expect(field("Notes").value).toBe("a long note")
  })
})

describe("an event on a calendar", () => {
  const offset = (d: string) => `${d}T00:00:00-05:00`
  const home = { id: "open-home", name: "Home open", account: "iCloud", type: "caldav", color: "#3a5a8c", writable: true }
  it("goes back to its own when the move is refused, and says its notes stay in Friday", async () => {
    await friday.c("mac_sync", { calendars: [home], events: [], since: offset(dayOn(-1)), until: offset(dayOn(14)) })
    await event("Refused move", { calendar: "" })
    const { user } = await openFriday("/")
    await openEvent(user, "Refused move")
    expect(screen.queryByText("Notes stay in Friday.")).toBeNull() // kept only in Friday: nowhere else for them to go
    const row = await screen.findByRole("button", { name: "Calendar" })
    const real = globalThis.fetch
    const refusing = (async (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes("/api/c/event_calendar") ? new Response(JSON.stringify({ message: "That calendar is gone" }), { status: 422 }) : real(input, init)) as typeof fetch
    globalThis.fetch = window.fetch = refusing
    try {
      await user.click(row)
      await user.click(await screen.findByRole("option", { name: /Home open/ }))
      expect(await screen.findByText("That calendar is gone")).toBeTruthy()
      await waitFor(() => expect(screen.getByRole("button", { name: "Calendar" }).textContent).toContain("Only Friday"))
    } finally {
      globalThis.fetch = window.fetch = real
    }
    await user.click(screen.getByRole("button", { name: "Calendar" }))
    await user.click(await screen.findByRole("option", { name: /Home open/ }))
    expect(await screen.findByText("Notes stay in Friday.")).toBeTruthy()
  })
})

describe("a new to-do asked for with an event open", () => {
  it("opens the list ready to type, and what was being written comes back after it", async () => {
    await event("Under the list")
    const { user } = await openFriday("/")
    await openEvent(user, "Under the list")
    await user.type(field("Notes"), "half a note")
    ;(document.activeElement as HTMLElement).blur()
    await user.keyboard("n")
    await waitFor(() => expect(listed()).toBe(true))
    await waitFor(() => expect((document.activeElement as HTMLInputElement).placeholder).toBe("Add a to-do"))
    await user.click(screen.getByRole("button", { name: "Close" }))
    expect(field("Notes").value).toBe("half a note")
    await user.click(screen.getByRole("button", { name: "To-do list" }))
    await waitFor(() => expect(listed()).toBe(true))
  })
})

describe("an event in the sidebar's list", () => {
  it("opens from any page: Friday goes to the plan, where its pane is", async () => {
    const day = dayOn(0)
    await friday.c("add", { title: "Opened from To-do", when: "fixed", start: `${day}T22:00`, end: `${day}T23:00` })
    const { user } = await openFriday("/todo")
    await user.click((await within(screen.getAllByRole("complementary")[0]).findAllByTitle("Opened from To-do"))[0])
    await waitFor(() => expect(window.location.hash).toBe("#/"))
    await waitFor(() => expect(field("Title").value).toBe("Opened from To-do"))
  })
})

describe("the slid-out sidebar, in a narrow window", () => {
  const page = () => (window as unknown as { happyDOM: { setViewport(v: { width: number; height: number }): void } }).happyDOM
  const resize = (width: number) => act(() => (page().setViewport({ width, height: 900 }), void window.dispatchEvent(new Event("resize"))))
  it("closes on anything picked from it, on the page you're already on too", async () => {
    try {
      const { user } = await openFriday("/")
      await resize(700)
      await waitFor(() => expect(screen.queryByRole("complementary")).toBeNull())
      const slid = async () => (await user.click(screen.getByRole("button", { name: "Menu" })), within(await screen.findByRole("complementary")))
      const gone = () => waitFor(() => expect(screen.queryByRole("complementary")).toBeNull())
      await user.click((await slid()).getByRole("link", { name: /^Plan/ }))
      await gone()
      await user.click((await slid()).getByRole("button", { name: dayLabel(dayOn(1), { long: true }) }))
      await gone()
      await user.click((await slid()).getByRole("button", { name: "Next month" })) // only looking around: it stays
      expect(screen.queryByRole("complementary")).toBeTruthy()
      await user.click(within(screen.getByRole("complementary")).getByRole("button", { name: "What's on this page" }))
      await gone()
    } finally {
      await resize(1440)
    }
  })
})

describe("the sidebar's pages", () => {
  it("put no dot on Insights for questions the Inbox asks", async () => {
    const { client } = await openFriday("/")
    await act(async () => {
      client.setQueryData(["questions"], { comparisons: [{ id: 1 }], proposal: null, wall: null })
      await new Promise((r) => setTimeout(r, 50)) // drawn a moment after
    })
    const link = within(screen.getAllByRole("complementary")[0]).getByRole("link", { name: /^Insights/ })
    expect(link.children.length).toBe(2) // its icon and its name
  })
})
