// @vitest-environment happy-dom
// The Inbox with its messages given to it (23 Dec, the audit): the message you're on stays open, one press answers one
// message, what you edited is what's accepted and is kept through a refusal, and what it says of each is so.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLayoutEffect } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { inboxRows } from "@/test/inboxRows"
import { never, onePage, refused } from "@/test/onePage"
import { forgetEdits, forgetTaken } from "./answers"
import { InboxPage } from "./InboxPage"
import { useDuplicates } from "./queries"

const TODAY = "2026-11-12"
type Given = Record<string, unknown>
const suggestion = (id: number, title: string, more: Given = {}) => ({
  id, source: "Gmail", source_kind: "gmail", origin: `Mail ${id}`, command: "add", quotes: {}, confidence: 1, duplicate_of: null, batch: null,
  created: `${TODAY}T09:00`, source_text: null, repeat: null, guess_min: 60, input: { title, preset: "Assignment", due: `${TODAY}T23:59` }, ...more,
})
const late = (title: string, id = 90, more: Given = {}) => ({ kind: "late", key: `late:${id}`, title: `${title} will be late`, detail: "Friday can make room", items: [{ item_id: id, title, due: null, hours: 2, planned: true, waiting: [], ...more }], options: [] })
const task = (id: number, title: string) => ({ id, title, preset: "Assignment", area: null, due: null, status: "todo", duration_min: 60, done_min: 0, remaining_min: 60 })
const copies = (key: string, ...ids: number[]) => ({ key, keep: ids[0], items: ids.map((id) => task(id, key)) })
const gap = (item_id: number, title: string) => ({ item_id, title, planned_min: 60, spans: [[`${TODAY}T08:00`, `${TODAY}T09:00`]], answer: null, finished: false, last: false, done_min: null })
const saved = (command_id = 5, message = "Done") => ({ result: { message }, command_id, generation: 0 })

const quiet = (): Given => ({
  status: { decisions: [], timer: null, alongside: [] }, review: { date: TODAY, gaps: [], sleep: [] }, inbox: { suggestions: [], archived: [], set_aside: [] },
  duplicates: { groups: [], sources: {} }, to_review: { items: [], sources: {} }, calendar_repeats: [], learning: null, questions: { comparisons: [] },
  rules: [], rule_clashes: [], meals: null, sleep: null, apart: { asked: [] }, asks_later: { later: {} }, areas: [], items: [], plan: { blocks: [], fixed: [] },
  settings: { presets: { Assignment: {}, Errand: {} }, notes: [] },
})
/** The Inbox with these waiting, and Friday keeping what's answered: gone from its list until it's undone. Its commands
 * are numbered from 5. */
function inbox(suggestions: { id: number; batch?: string | null }[], more: Given = {}) {
  let taken: { command: number; ids: number[] }[] = []
  let n = 4
  const left = () => suggestions.filter((s) => !taken.some((t) => t.ids.includes(s.id)))
  const take = (ids: number[]) => (taken.push({ command: ++n, ids }), saved(n))
  const one = ({ body }: { body: Given }) => take([body.id as number])
  return {
    inbox: () => ({ suggestions: left(), archived: [], set_aside: [], ...more }),
    suggestion_accept: one,
    suggestion_reject: one,
    batch_accept: ({ body }: { body: Given }) => take(left().filter((s) => s.batch === body.batch).map((s) => s.id)),
    undo: ({ body }: { body: Given }) => ((taken = taken.filter((t) => t.command !== body.command_id)), saved(++n)),
  }
}

async function open(given: Given) {
  const page = onePage(TODAY, <InboxPage />, { ...quiet(), ...given })
  await waitFor(() => expect(page.client.isFetching()).toBe(0))
  return { ...page, user: userEvent.setup() }
}
const rows = inboxRows
const row = (title: string) => rows().find((r) => r.textContent?.includes(title)) as HTMLElement
const current = () => rows().find((r) => r.getAttribute("aria-current") === "true")?.textContent ?? ""
const accept = () => screen.getByRole("button", { name: /^Accept(?! all)/ }) // the open one's, not its whole source's
/** Undo in the open message, not a toast's. */
const undo = async () => within((await screen.findByText(/^Accepted\. /)).parentElement as HTMLElement).getByRole("button", { name: /^Undo/ })
const sent = (page: { asked: { name: string; body: Given }[] }, name: string) => page.asked.filter((a) => a.name === name).map((a) => a.body)

const edit = async (user: ReturnType<typeof userEvent.setup>, title: string) => {
  await user.click(screen.getByRole("button", { name: /^Edit/ }))
  const box = screen.getByRole("textbox", { name: "Title" })
  await user.clear(box)
  await user.type(box, title)
}

beforeEach(() => (localStorage.clear(), forgetTaken(new Set(), true), forgetEdits()))
afterEach(() => (cleanup(), vi.restoreAllMocks()))

describe("the message that's open", () => {
  // it had opened by itself, so newer mail or a replan's "will be late" took its place, the edits with it
  it.each(["Edit pressed", "E pressed", "a click in it"])("stays open when a more pressing one arrives, once touched: %s", async (how) => {
    // one question still loading: what's touched holds without waiting for the whole Inbox
    const page = onePage(TODAY, <InboxPage />, { ...quiet(), ...inbox([suggestion(1, "Lab report")]), learning: () => never() })
    const user = userEvent.setup()
    await screen.findByRole("button", { name: /^Accept/ })
    if (how === "Edit pressed") await user.click(screen.getByRole("button", { name: /^Edit/ }))
    else if (how === "E pressed") await user.keyboard("e")
    else await user.click(screen.getByText(/^Found in/))
    act(() => page.client.setQueryData(["status"], { decisions: [late("Essay")] }))
    await waitFor(() => expect(row("Essay will be late")).toBeTruthy())
    expect(current()).toContain("Lab report")
    if (how !== "a click in it") expect(screen.getByRole("textbox", { name: "Title" })).toBeTruthy()
  })

  it("stays open once everything is in, though only read", async () => {
    const page = await open(inbox([suggestion(1, "Lab report")]))
    act(() => page.client.setQueryData(["status"], { decisions: [late("Essay")] }))
    await waitFor(() => expect(row("Essay will be late")).toBeTruthy())
    expect(current()).toContain("Lab report")
  })

  // the hold was set after the page had drawn, over a click made in between (found by the screen tests, 23 Dec)
  it("is the one you click as the last of it loads", async () => {
    let go: (copies: unknown) => void = () => {}
    const ClickOnceIn = () => {
      const inNow = !!useDuplicates().data
      useLayoutEffect(() => void (inNow && row("Quiz 4").click()), [inNow])
      return null
    }
    onePage(TODAY, <><InboxPage /><ClickOnceIn /></>, { ...quiet(), ...inbox([suggestion(1, "Lab report"), suggestion(2, "Quiz 4")]), duplicates: () => new Promise((r) => (go = r)) })
    await waitFor(() => expect(current()).toContain("Lab report"))
    await act(async () => go({ groups: [copies("Copied", 8, 9)], sources: {} }))
    await waitFor(() => expect(row("Copied")).toBeTruthy())
    expect(current()).toContain("Quiz 4")
  })

  it("is the most pressing one while the Inbox still loads", async () => {
    let answer!: (v: unknown) => void
    onePage(TODAY, <InboxPage />, { ...quiet(), ...inbox([suggestion(1, "Lab report")]), status: () => new Promise((go) => (answer = go)) })
    await waitFor(() => expect(current()).toContain("Lab report"))
    await act(async () => answer({ decisions: [late("Essay")] }))
    await waitFor(() => expect(current()).toContain("Essay will be late"))
  })

  it("is brought into view as the keys move down the list", async () => {
    const page = await open(inbox([1, 2, 3].map((id) => suggestion(id, `Mail no. ${id}`))))
    const seen: string[] = []
    const real = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = function (this: Element, how?: unknown) {
      if ((how as { block?: string })?.block === "nearest") seen.push(this.textContent ?? "")
    }
    try {
      await page.user.keyboard("j")
      await waitFor(() => expect(current()).toContain("Mail no. 2"))
      expect(seen.at(-1)).toContain("Mail no. 2")
    } finally {
      Element.prototype.scrollIntoView = real
    }
  })
})

describe("one press, one answer", () => {
  const hold = (key: string, times = 6) => {
    for (let n = 0; n < times; n++) act(() => void window.dispatchEvent(new KeyboardEvent("keydown", { key, code: `Key${key.toUpperCase()}`, repeat: n > 0, bubbles: true, cancelable: true })))
  }
  it.each([["a", "suggestion_accept"], ["r", "suggestion_reject"]])("%s held down answers the open message alone", async (key, command) => {
    const page = await open(inbox([1, 2, 3, 4].map((id) => suggestion(id, `Mail no. ${id}`))))
    hold(key)
    await waitFor(() => expect(sent(page, command)).toHaveLength(1))
    expect(sent(page, command)[0].id).toBe(1)
    expect(current()).toContain("Mail no. 2")
  })

  it("e held down opens the edit and leaves it open", async () => {
    await open(inbox([suggestion(1, "Lab report")]))
    hold("e", 5)
    expect(screen.getByRole("textbox", { name: "Title" })).toBeTruthy()
    hold("e", 2)
    expect(screen.queryByRole("textbox", { name: "Title" })).toBeNull()
  })

  it("a number held down answers one of the day's gaps", async () => {
    const day = { date: TODAY, gaps: [gap(1, "Essay"), gap(2, "Reading"), gap(3, "Lab")], sleep: [] }
    const page = await open({ review: (asked: { params: URLSearchParams }) => (asked.params.get("date") === TODAY ? day : { date: "2026-11-11", gaps: [], sleep: [] }), review_task: () => saved() })
    hold("1")
    await waitFor(() => expect(sent(page, "review_task")).toHaveLength(1))
    expect(current()).toContain("Reading")
  })
})

describe("a suggestion you edited", () => {

  it("keeps the edits when Friday refuses it, and when you look at another one", async () => {
    const { user } = await open({ ...inbox([suggestion(1, "Lab report"), suggestion(2, "Quiz 4")]), suggestion_accept: () => refused("The end comes after the start") })
    await edit(user, "Lab report 2")
    await user.click(row("Quiz 4"))
    await user.click(row("Lab report"))
    expect(screen.queryAllByText("Lab report 2")).not.toEqual([])
    await user.click(accept())
    await screen.findByText("The end comes after the start")
    await user.click(row("Lab report"))
    expect(accept()).toBeTruthy() // waiting again
    expect(screen.queryAllByText("Lab report 2")).not.toEqual([])
  })

  it("reads as it was accepted, its row too", async () => {
    const { user } = await open(inbox([suggestion(1, "Lab report"), suggestion(2, "Quiz 4")]))
    await edit(user, "Lab report 2")
    await user.click(accept())
    await waitFor(() => expect(row("Lab report 2")?.textContent).toContain("Accepted"))
    await user.click(row("Lab report 2"))
    expect(await screen.findByText("Accepted. It's in your plan.")).toBeTruthy()
    expect(screen.queryByText("Lab report")).toBeNull() // not in the open one either
    // undone: as it was read
    await user.click(await undo())
    await waitFor(() => expect(row("Lab report").textContent).not.toContain("Lab report 2"))
  })

  it("goes in with your changes by Accept all, first, and only once", async () => {
    const page = await open(inbox([suggestion(1, "Lab report", { batch: "b" }), suggestion(2, "Quiz 4", { batch: "b" }), suggestion(3, "Reading")]))
    await edit(page.user, "Lab report 2")
    await page.user.click(screen.getByRole("button", { name: "Accept all 3" }))
    await waitFor(() => expect(sent(page, "suggestion_accept")).toHaveLength(2))
    expect(sent(page, "suggestion_accept")).toEqual([{ id: 1, edits: { title: "Lab report 2" } }, { id: 3, edits: {} }])
    expect(sent(page, "batch_accept")).toEqual([{ batch: "b" }])
    const names = page.asked.map((a) => a.name)
    expect(names.indexOf("suggestion_accept")).toBeLessThan(names.indexOf("batch_accept"))
  })

  it("is all that's sent when nothing else of its document waits: an empty batch is refused", async () => {
    const page = await open(inbox([suggestion(1, "Lab report", { batch: "b" }), suggestion(3, "Reading")]))
    await edit(page.user, "Lab report 2")
    await page.user.click(screen.getByRole("button", { name: "Accept all 2" }))
    await waitFor(() => expect(sent(page, "suggestion_accept")).toHaveLength(2))
    expect(sent(page, "batch_accept")).toEqual([])
  })

  it("refused in Accept all, nothing goes in as it was read behind it", async () => {
    const page = await open({ ...inbox([suggestion(1, "Lab report", { batch: "b" }), suggestion(2, "Quiz 4", { batch: "b" })]), suggestion_accept: () => refused("The end comes after the start") })
    await edit(page.user, "Lab report 2")
    await page.user.click(screen.getByRole("button", { name: "Accept all 2" }))
    await screen.findByText("The end comes after the start")
    await waitFor(() => expect(rows().some((r) => r.textContent?.includes("Accepted"))).toBe(false))
    expect(sent(page, "batch_accept")).toEqual([])
  })
})

describe("Accept all, with dates Friday doubts among them (24 Dec: it took them unread)", () => {
  const doubted = (id: number, title: string, more: Given = {}) => suggestion(id, title, { confidence: 0.4, quotes: { doubt: "the words don't say Thu, Nov 12" }, ...more })

  it("counts and takes the others, a document's and the ones alone, and leaves those for you", async () => {
    const page = await open(inbox([suggestion(1, "Lab report", { batch: "b" }), doubted(2, "Quiz 4", { batch: "b" }), suggestion(3, "Reading"), doubted(4, "Essay 2")]))
    expect(screen.queryByRole("button", { name: /^Accept all/ })).toBeNull()
    await page.user.click(screen.getByRole("button", { name: "Accept the 2 Friday is sure of" }))
    await waitFor(() => expect(sent(page, "suggestion_accept")).toEqual([{ id: 3, edits: {} }]))
    expect(sent(page, "batch_accept")).toEqual([{ batch: "b" }])
    expect(row("Quiz 4").textContent).not.toContain("Accepted")
    expect(row("Essay 2").textContent).not.toContain("Accepted")
    expect(row("Lab report").textContent).toContain("Accepted")
  })

  it("takes one whose date you've put right", async () => {
    const page = await open(inbox([doubted(1, "Quiz 4"), suggestion(2, "Reading")]))
    await edit(page.user, "Quiz 4b")
    await page.user.click(screen.getByRole("button", { name: "Accept all 2" }))
    await waitFor(() => expect(sent(page, "suggestion_accept")).toEqual([{ id: 1, edits: { title: "Quiz 4b" } }, { id: 2, edits: {} }]))
  })

  it("isn't offered when every date is doubted, and never asks for a document with nothing sure in it", async () => {
    const page = await open(inbox([doubted(1, "Quiz 4", { batch: "b" }), doubted(2, "Essay 2", { batch: "b" })]))
    expect(screen.queryByRole("button", { name: /^Accept (all|the)/ })).toBeNull()
    cleanup()
    const other = await open(inbox([doubted(1, "Quiz 4", { batch: "b" }), suggestion(2, "Reading"), suggestion(3, "Lab")]))
    await other.user.click(screen.getByRole("button", { name: "Accept the 2 Friday is sure of" }))
    await waitFor(() => expect(sent(other, "suggestion_accept")).toHaveLength(2))
    expect([...sent(other, "batch_accept"), ...sent(page, "batch_accept")]).toEqual([])
  })
})

describe("Undo under an accepted one", () => {
  it("says it takes back all of a document accepted in one go, and brings them all back", async () => {
    const page = await open(inbox([1, 2, 3].map((id) => suggestion(id, `Week ${id}`, { batch: "b" }))))
    await page.user.click(screen.getByRole("button", { name: "Accept all 3" }))
    await waitFor(() => expect(row("Week 2").textContent).toContain("Accepted"))
    await page.user.click(row("Week 2"))
    expect((await undo()).textContent).toBe("Undo all 3")
    await page.user.click(await undo())
    await waitFor(() => expect(rows().some((r) => r.textContent?.includes("Accepted"))).toBe(false))
    expect(sent(page, "undo")).toEqual([{ command_id: 5 }])
  })

  it("says Undo under one accepted alone", async () => {
    const page = await open(inbox([suggestion(1, "Week 1"), suggestion(2, "Week 2")]))
    await page.user.click(screen.getByRole("button", { name: "Accept all 2" }))
    await waitFor(() => expect(sent(page, "suggestion_accept")).toHaveLength(2))
    await page.user.click(row("Week 2"))
    expect((await undo()).textContent).toBe("Undo")
  })
})

// 24 Dec, the audit: two accepted a moment apart, the second went back to waiting and then left with no Accepted row
describe("an answer and a list read a moment before Friday had it", () => {
  it("stays answered, and waits again once a list asked for after it says so", async () => {
    const both = { suggestions: [suggestion(1, "Lab report"), suggestion(2, "Quiz 4")], archived: [], set_aside: [] }
    let arrive: ((x: unknown) => void) | null = null
    let late = false
    const page = await open({ ...inbox([suggestion(1, "Lab report"), suggestion(2, "Quiz 4")]), inbox: () => (late ? new Promise((go) => (arrive = go)) : both) })
    late = true
    act(() => void page.client.refetchQueries({ queryKey: ["inbox"] }))
    await waitFor(() => expect(arrive).toBeTruthy())
    await page.user.click(accept())
    await waitFor(() => expect(sent(page, "suggestion_accept")).toHaveLength(1))
    await new Promise((go) => setTimeout(go, 20)) // answered, a while after the list was asked for
    await act(async () => arrive?.(both))
    await waitFor(() => expect(page.client.isFetching()).toBe(0))
    expect(row("Lab report").textContent).toContain("Accepted")
    expect(screen.getByText("1 to deal with")).toBeTruthy()
    late = false // undone from anywhere: read again, it waits
    await act(() => page.client.refetchQueries({ queryKey: ["inbox"] }))
    await waitFor(() => expect(row("Lab report").textContent).not.toContain("Accepted"))
    expect(screen.getByText("2 to deal with")).toBeTruthy()
  })
})

describe("what the Inbox says", () => {
  it("counts archived work waiting for your OK, as the sidebar's badge does", async () => {
    await open(inbox([], { archived: [{ id: 4, title: "Practice prelim", why: "Its exam was at 9am" }] }))
    expect(screen.getByText("1 to deal with")).toBeTruthy()
    expect(screen.queryByText("All clear")).toBeNull()
    expect(screen.queryByText("Inbox is clear")).toBeNull()
  })

  it("is clear when nothing waits at all", async () => {
    await open({})
    expect(screen.getByText("All clear")).toBeTruthy()
    expect(screen.getByText("Inbox is clear")).toBeTruthy()
  })

  it.each([
    ["drop", { title: "Club" }, "Drop it", "Dropped", "Dropped. It's off your plan."],
    ["edit", { title: "Club", start: `${TODAY}T10:00`, end: `${TODAY}T11:00` }, "Update it", "Updated", "Updated. The change is in your plan."],
  ])("says what became of a %s once it's taken", async (command, input, button, word, line) => {
    const { user } = await open({ ...inbox([suggestion(1, "Club", { command, input }), suggestion(2, "Quiz 4")]), suggestion_effect: { event: false } })
    await user.click(screen.getByRole("button", { name: new RegExp(`^${button}`) }))
    await waitFor(() => expect(row("Club").textContent).toContain(word))
    expect(row("Club").textContent).not.toContain("Accepted")
    await user.click(row("Club"))
    expect(await screen.findByText(line)).toBeTruthy()
  })

  it("points to where what you wrote is kept, once Friday has it", async () => {
    const { user } = await open({ ...inbox([suggestion(1, "Club"), suggestion(2, "Quiz 4")]), settings_set: () => saved() })
    await user.keyboard("r")
    await user.click(row("Club"))
    await user.type(screen.getByRole("textbox"), "I left the club{Enter}")
    const link = await screen.findByRole("link", { name: "the Rules page" })
    expect(link.getAttribute("href")).toContain("/rules")
    expect(link.parentElement?.textContent).toBe("Friday will remember that. Edit it on the Rules page.") // it said Settings
  })

  it("keeps what you wrote when it's refused, and doesn't say it's remembered", async () => {
    const { user } = await open({ ...inbox([suggestion(1, "Club"), suggestion(2, "Quiz 4")]), settings_set: () => refused("Too long") })
    await user.keyboard("r")
    await user.click(row("Club"))
    await user.type(screen.getByRole("textbox"), "I left the club{Enter}")
    await screen.findByText("Too long")
    expect(screen.queryByText(/Friday will remember that/)).toBeNull()
    expect((screen.getByRole("textbox") as HTMLInputElement).value).toBe("I left the club")
  })
})

// 24 Dec, the audit: "All clear", "Nothing waiting." and "Inbox is clear" stood there before the Inbox had been read, and
// for good when it couldn't be
describe("before the Inbox has been read", () => {
  const clear = () => ["All clear", "Nothing waiting.", "Inbox is clear", "Only archived work is left"].filter((said) => screen.queryByText(said))
  it("says it's reading, then that it's clear", async () => {
    let answer!: (x: unknown) => void
    onePage(TODAY, <InboxPage />, { ...quiet(), inbox: () => new Promise((go) => (answer = go)) })
    await screen.findByText("Reading your Inbox…")
    expect(clear()).toEqual([])
    await act(async () => answer({ suggestions: [], archived: [], set_aside: [] }))
    await screen.findByText("Inbox is clear")
    expect(clear()).toEqual(["All clear", "Nothing waiting.", "Inbox is clear"])
    expect(screen.queryByText("Reading your Inbox…")).toBeNull()
  })

  it.each(["inbox", "duplicates"])("that %s couldn't be read is said, with a way to try again", async (name) => {
    let up = false
    const { user } = await open({ [name]: () => (up ? quiet()[name] : refused("Friday is busy", 500)) })
    expect((await screen.findByRole("alert")).textContent).toMatch(/Couldn’t read your Inbox: .*busy/)
    expect(clear()).toEqual([])
    up = true
    await user.click(screen.getByRole("button", { name: "Try again" }))
    await screen.findByText("Inbox is clear")
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("one part unread, the rest is still there to deal with", async () => {
    await open({ ...inbox([suggestion(1, "Lab report")]), duplicates: () => refused("Friday is busy", 500) })
    expect(row("Lab report")).toBeTruthy()
    expect(screen.getByRole("alert").textContent).toMatch(/Couldn’t read/)
    expect(screen.getByText("1 to deal with")).toBeTruthy()
  })
})

describe("a message in the list", () => {
  // 24 Dec, the audit: VoiceOver read each as a list item, with no sign that it opens
  it("is a button in an item of the list, and says which is open", async () => {
    const { user } = await open(inbox([suggestion(1, "Lab report"), suggestion(2, "Quiz 4")]))
    const items = within(screen.getByRole("list", { name: "Waiting for you" })).getAllByRole("listitem")
    expect(items).toHaveLength(2)
    for (const item of items) expect(within(item).getAllByRole("button")).toHaveLength(1)
    await user.click(row("Quiz 4"))
    expect(rows().map((r) => r.getAttribute("aria-current"))).toEqual([null, "true"])
  })

  // 24 Dec, the audit: the arrows meant for an open Kind or Tag list moved to the next message, and what had been picked
  // on the repeating event went with it
  it.each(["{ArrowDown}", "j"])("%s stays with a list open in it", async (key) => {
    const found = (batch: string, title: string) => ({ batch, title, kind: "Meeting", calendar: "School", pattern: "Every Wed, 5pm–6pm", count: 9, first: `${TODAY}T17:00`, tag: null, location: null })
    const { user } = await open({ calendar_repeats: [found("repeat:a", "Theory club"), found("repeat:b", "Choir")], areas: [{ id: 1, name: "Clubs", color: null, archived: false }] })
    await user.click(row("Theory club"))
    await user.click(screen.getByRole("button", { name: /Tag for Theory club/ }))
    await user.click(screen.getByRole("option", { name: "Clubs" }))
    await user.click(screen.getByRole("button", { name: /Kind for Theory club/ }))
    await user.keyboard(key)
    expect(current()).toContain("Theory club")
    await user.keyboard("{Escape}")
    expect(screen.getByRole("button", { name: /Tag for Theory club/ }).textContent).toContain("Clubs")
    await user.keyboard(key) // closed, the keys move again
    expect(current()).toContain("Choir")
  })
})

// 24 Dec, the audit: an event that starts as your day does, Friday at 4am, read as "Thu, end of day"; a due then is
// still the end of the day before
describe("something at 4am", () => {
  const FRIDAY = "2026-11-13T04:00"
  it("starts then, in its row, its details and what it clashes with; due then, it's the day before's end", async () => {
    const effect = { event: true, clashes: [{ title: "Flight prep", start: "2026-11-14T04:00", end: "2026-11-14T05:00" }], takes: [], later: [] }
    const { user } = await open({ ...inbox([suggestion(1, "Flight", { input: { title: "Flight", start: FRIDAY, end: "2026-11-13T07:00" } }), suggestion(2, "Essay", { input: { title: "Essay", preset: "Assignment", due: FRIDAY } })]), suggestion_effect: effect })
    expect(row("Flight").textContent).toContain("Fri 4am")
    expect(row("Essay").textContent).toContain("due Thu, end of day")
    await user.click(row("Flight"))
    expect(await screen.findByText(/Sat 4am–5am/)).toBeTruthy()
    expect(screen.getAllByText("Fri 4am")).toHaveLength(2) // its row and its details
    await user.click(row("Essay"))
    expect(await screen.findByText("Thu, end of day")).toBeTruthy()
  })

  it.each([["Every Fri, 4am–5am", "Fri 4am"], ["Every Fri, due 4am", "Thu, end of day"]])("a repeat, %s, next: %s", async (pattern, said) => {
    await open({ calendar_repeats: [{ batch: "repeat:a", title: "Rowing", kind: "Meeting", calendar: "School", pattern, count: 9, first: FRIDAY, tag: null, location: null }] })
    expect(screen.getByText(said)).toBeTruthy()
  })
})

// 24 Dec, the audit: a tag Friday read wrongly could only be changed for another
describe("a suggestion's tag", () => {
  it("can be taken off, and says so", async () => {
    const page = await open({ ...inbox([suggestion(1, "Lab report", { input: { title: "Lab report", preset: "Assignment", area: "CHEM 2080" } })]), areas: [{ id: 1, name: "CHEM 2080", color: null, archived: false }] })
    const chip = (name: string) => screen.getByRole("button", { name })
    await page.user.click(screen.getByRole("button", { name: /^Edit/ }))
    expect([chip("CHEM 2080").getAttribute("aria-pressed"), chip("No tag").getAttribute("aria-pressed")]).toEqual(["true", "false"])
    await page.user.click(chip("No tag"))
    expect([chip("CHEM 2080").getAttribute("aria-pressed"), chip("No tag").getAttribute("aria-pressed")]).toEqual(["false", "true"])
    expect(screen.getAllByText("No tag").length).toBeGreaterThan(1) // the field itself too, not a blank
    await page.user.click(accept())
    await waitFor(() => expect(sent(page, "suggestion_accept")).toEqual([{ id: 1, edits: { area: "" } }]))
  })
})

describe("going over a task again", () => {
  const going = () => ({ to_review: { items: [task(7, "Read ch. 4")], sources: { 7: "Canvas" } }, settings: { ...(quiet().settings as Given), presets: { Assignment: {}, Reading: {} }, kind_order: ["Assignment", "Reading"] } })
  // 24 Dec, the audit: another kind picked, the menu, the line and the row said the old one until the list was read again
  it("another kind picked shows at once, and is as it was when Friday refuses", async () => {
    let answer!: (x: unknown) => void
    const { user } = await open({ ...going(), edit: () => new Promise((go) => (answer = go)) })
    await user.click(screen.getByRole("button", { name: /Kind of Read ch. 4/ }))
    await user.click(screen.getByRole("option", { name: "Reading" }))
    await waitFor(() => expect(row("Read ch. 4").textContent).toContain("Reading"))
    expect(screen.getByRole("button", { name: /Kind of Read ch. 4/ }).textContent).toContain("Reading")
    await act(async () => answer(refused("Friday is busy", 500)))
    await waitFor(() => expect(row("Read ch. 4").textContent).toContain("Assignment"))
  })

  // 24 Dec, the audit: "· from Google Calendar", which tells two copies apart, ran off a narrow message
  it("its line breaks between its parts, not off the message", async () => {
    await open({ to_review: { items: [{ ...task(7, "Read ch. 4"), due: "2099-11-12T23:59" }], sources: { 7: "Google Calendar" } } }) // by the real clock, never late
    const line = screen.getAllByText((_, el) => !!el?.classList.contains("fr-mono") && !!el.textContent?.includes("from Google Calendar"))[0]
    expect(line.style.whiteSpace).not.toBe("nowrap")
    const parts = [...line.children] as HTMLElement[]
    expect(parts.map((x) => x.textContent?.replace(/^\s*· /, ""))).toEqual(["Assignment", expect.stringMatching(/^due /), "1h", "from Google Calendar"])
    expect(parts.every((x) => x.style.whiteSpace === "nowrap")).toBe(true)
  })
})

describe("what Friday learned about your hours", () => {
  const worst = [{ day: "Mon", time: "20:00", price: 3 }, { day: "Fri", time: "09:00", price: 2 }, { day: "Mon", time: "08:00", price: 1 }]
  const learned = (more: Given = {}) => ({ learning: { energy: { in_use: false, observations: 40, worst, ...more } } })
  const asks = () => row("Plan less deep work when it tends to slip")

  // 24 Dec, the audit: Not now lasted until the next night, when one more day had been counted
  it("Not now holds while the hours are the same, however many more days Friday has watched", async () => {
    const page = await open({ ...learned(), ask_later: saved() })
    await page.user.click(screen.getByRole("button", { name: "Not now" }))
    await waitFor(() => expect(sent(page, "ask_later")).toHaveLength(1))
    const { key, evidence } = sent(page, "ask_later")[0] as { key: string; evidence: string }
    const later = { asks_later: { later: { [key]: evidence } } }
    cleanup()
    const [a, b, c] = worst
    await open({ ...learned({ observations: 43, worst: [c, a, b] }), ...later }) // the same hours, weighed another way
    expect(asks()).toBeUndefined()
    cleanup()
    await open({ ...learned({ worst: [a, b, { day: "Tue", time: "08:00", price: 1 }] }), ...later })
    expect(asks()).toBeTruthy()
  })

  it("No is said, and it isn't asked again, nor while the setting is off", async () => {
    const page = await open({ ...learned(), learn_module: saved() })
    await page.user.click(screen.getByRole("button", { name: "No" }))
    await waitFor(() => expect(sent(page, "learn_module")).toEqual([{ module: "energy", use: false }]))
    cleanup()
    await open(learned({ declined: true }))
    expect(asks()).toBeUndefined()
  })
})

// change 1, as drawn: the later one stands, and the Inbox asks once
describe("changed on two of your devices", () => {
  const essay = {
    key: '["items","[7000000001]","when"]', evidence: "1:7 2:8", title: "When is History essay due?",
    why: "Your laptop said Friday, 5pm. Your phone, later, said Thursday, 11:59pm. Planned for Thursday until you say.",
    choices: [{ said: "1:7", label: "Friday, 5pm", text: null }, { said: "2:8", label: "Thursday, 11:59pm", text: null }],
  }

  it.each(essay.choices)("asks which: $label", async ({ label, said }) => {
    let asked = [essay]
    const page = await open({ apart: () => ({ asked }), apart_say: () => ((asked = []), saved(5, `History essay: ${label}`)) })
    expect(row(essay.title)).toBeTruthy()
    expect(screen.getAllByText(essay.why).length).toBeGreaterThan(0)
    expect(screen.queryByRole("button", { name: "Not now" })).toBeNull() // what stands is one of the answers
    await page.user.click(screen.getByRole("button", { name: label }))
    await waitFor(() => expect(sent(page, "apart_say")).toEqual([{ key: essay.key, said }]))
    await waitFor(() => expect(row(essay.title)).toBeUndefined())
  })

  it("leaves as it's answered, before Friday has, and is back if that's refused", async () => {
    let answer = (_: unknown) => {}
    const page = await open({ apart: () => ({ asked: [essay] }), apart_say: () => new Promise((go) => (answer = go)) })
    await page.user.click(screen.getByRole("button", { name: "Friday, 5pm" }))
    await waitFor(() => expect(row(essay.title)).toBeUndefined())
    answer(refused("Changed again since"))
    await waitFor(() => expect(row(essay.title)).toBeTruthy())
  })

  it("shows your notes, each by whose they are", async () => {
    const choices = [{ said: "1:7", label: "Your laptop's", text: "Chapters 1–4" }, { said: "2:8", label: "Your phone's", text: "Due in class" }]
    await open({ apart: { asked: [{ ...essay, title: "Which notes should Essay have?", choices }] } })
    for (const { label, text } of choices) {
      expect(within(screen.getByRole("region", { name: label })).getByText(text)).toBeTruthy()
      expect(screen.getByRole("button", { name: label })).toBeTruthy()
    }
  })
})

// 24 Dec, the audit: the page read the rule's name where Friday doesn't send it, so whether to keep a hard rule you had
// worked past was never asked
describe("a hard rule you worked past", () => {
  const LATE = "you:no-work-after-11pm"
  const wall = (last: string) => ({ questions: { comparisons: [], proposal: null, wall: { rule: LATE, sentence: `You worked during '${LATE}'.`, last }, checkin: false }, rules: [{ name: LATE, sentence: "No work after 11pm", strength: "Always", enabled: true }] })

  it.each([["Keep it hard", true], ["Let it bend", false]])("is asked in its own words; %s", async (button, yes) => {
    const page = await open({ ...wall("2026-11-10T23:15"), proposal_answer: saved() })
    expect(row("No work after 11pm")).toBeTruthy()
    expect(document.body.textContent).not.toContain(LATE)
    await page.user.click(screen.getByRole("button", { name: button }))
    await waitFor(() => expect(sent(page, "proposal_answer")).toEqual([{ kind: "wall", name: LATE, yes }]))
  })

  it("Not now sets it aside until you've worked past it again", async () => {
    const page = await open({ ...wall("2026-11-10T23:15"), ask_later: saved() })
    await page.user.click(screen.getByRole("button", { name: "Not now" }))
    await waitFor(() => expect(sent(page, "ask_later")).toEqual([{ key: `wall:${LATE}`, evidence: "2026-11-10T23:15" }]))
    const later = { asks_later: { later: { [`wall:${LATE}`]: "2026-11-10T23:15" } } }
    cleanup()
    await open({ ...wall("2026-11-10T23:15"), ...later })
    expect(row("No work after 11pm")).toBeUndefined()
    cleanup()
    await open({ ...wall("2026-11-12T23:30"), ...later })
    expect(row("No work after 11pm")).toBeTruthy()
  })
})

describe("copies of several tasks", () => {
  it("Keep one of each leaves out the ones just said to be different", async () => {
    const page = await open({ duplicates: { groups: [copies("Essay", 1, 2), copies("Lab", 3, 4), copies("Quiz", 5, 6)], sources: {} }, not_duplicates: () => saved(), duplicates_merge: () => saved() })
    await page.user.click(screen.getByRole("button", { name: "They’re different" }))
    await page.user.click(await screen.findByRole("button", { name: "Keep one of each (2)" }))
    await waitFor(() => expect(sent(page, "duplicates_merge")).toHaveLength(1))
    expect((sent(page, "duplicates_merge")[0].groups as { keep: number }[]).map((g) => g.keep)).toEqual([3, 5])
  })

  it("Keep all leaves out the task just taken off your list", async () => {
    const page = await open({ to_review: { items: [task(1, "Essay"), task(2, "Lab"), task(3, "Quiz")], sources: {} }, reviewed: () => saved() })
    await page.user.click(screen.getByRole("button", { name: "Take it off my list" }))
    await page.user.click(await screen.findByRole("button", { name: "Keep all 2" }))
    await waitFor(() => expect(sent(page, "reviewed")).toHaveLength(2))
    expect(sent(page, "reviewed")[1]).toEqual({ ids: [2, 3], keep: true })
  })
})

describe("days to compare, three at once", () => {
  const day = (id: number) => ({ id, day: `2026-11-1${id + 2}`, a: [{ item_id: 1, title: `Work ${id}`, start: `2026-11-1${id + 2}T09:00`, end: `2026-11-1${id + 2}T10:00` }], b: [], fixed: [] })
  const three = { questions: { comparisons: [day(1), day(2), day(3)] } }
  const TITLE = "Which version of the day looks better?"

  it("the next comes up once one is answered", async () => {
    const page = await open({ ...three, compare_answer: () => saved() })
    expect(rows()).toHaveLength(1)
    await page.user.click(screen.getByRole("button", { name: /Skip/ }))
    await waitFor(() => expect(sent(page, "compare_answer")).toEqual([{ id: 1, answer: "skip" }]))
    await waitFor(() => expect(row(TITLE)).toBeTruthy())
    expect(screen.getByText("1 to deal with")).toBeTruthy()
    expect(screen.getAllByText(/Work 2/).length).toBeGreaterThan(0)
  })

  it("Not now on one brings the next up, and the one after answers for itself", async () => {
    const page = await open({ ...three, asks_later: { later: { compare: "1" } }, compare_answer: () => saved() })
    expect(row(TITLE)).toBeTruthy()
    expect(screen.getAllByText(/Work 2/).length).toBeGreaterThan(0)
    expect(screen.queryByText(/Work 1/)).toBeNull()
    await page.user.click(screen.getByRole("button", { name: /Skip/ }))
    await waitFor(() => expect(sent(page, "compare_answer")).toEqual([{ id: 2, answer: "skip" }]))
  })

  // 24 Dec, the end-to-end run: on a fresh load one set aside was back in the list for a moment
  it("one set aside isn't listed while what's set aside is still being read, nor counted", async () => {
    let answer!: (x: unknown) => void
    const page = onePage(TODAY, <InboxPage />, { ...quiet(), ...three, asks_later: () => new Promise((ok) => (answer = ok)) })
    await waitFor(() => expect(page.client.isFetching()).toBe(1)) // all but that
    expect(screen.queryByText(TITLE)).toBeNull()
    expect(document.body.textContent).not.toContain("to deal with")
    await act(async () => answer({ later: { compare: "2" } }))
    await waitFor(() => expect(row(TITLE)).toBeTruthy())
    expect(screen.getAllByText(/Work 3/).length).toBeGreaterThan(0)
  })

  it("they're asked all the same when what's set aside can't be read", async () => {
    await open({ ...three, asks_later: () => refused("no", 500) })
    expect(row(TITLE)).toBeTruthy()
  })

  it("all set aside, none is asked", async () => {
    await open({ ...three, asks_later: { later: { compare: "3" } } })
    expect(rows()).toHaveLength(0)
  })
})

describe("what waits behind work with no room", () => {
  const waiting = (...why: string[]) => late("Cram", 90, { planned: false, waiting: why.map((w, n) => ({ id: 40 + n, title: `Write ${"BCD"[n]}`, why: w })) })
  it("all of it goes on at once, asked for by what it waited for", async () => {
    const page = await open({ status: { decisions: [waiting("step", "yours")] }, go_on_without: () => never() })
    await page.user.click(screen.getByRole("button", { name: "Let them go on without it" }))
    await waitFor(() => expect(screen.queryByText(/^Write B and Write C wait for it/)).toBeNull())
    expect(sent(page, "go_on_without")).toEqual([{ id: 90 }])
    expect(sent(page, "step_any_time")).toEqual([])
  })

  it("says who waits, with no button for a wait that isn't yours to take off", async () => {
    await open({ status: { decisions: [waiting("spacing")] } })
    expect(screen.getByText(/^Write B waits for it/)).toBeTruthy()
    expect(screen.queryByRole("button", { name: /go on without it/ })).toBeNull()
    expect(screen.getByRole("button", { name: "Drop Cram" })).toBeTruthy()
  })
})

// 24 Dec, the audit: a tag you archived was offered for new things here, and in Settings' card of them
describe("the tags it offers", () => {
  const areas = [{ id: 1, name: "Home", archived: false }, { id: 2, name: "Old job", archived: true }]
  const repeat = (tag: string | null) => ({ batch: "repeat:1", title: "Shift", kind: "Event", calendar: "Work", pattern: "Every Mon", count: 9, first: `${TODAY}T10:00`, tag, location: null })

  it("leave out the ones you archived, unless it came with one", async () => {
    for (const [tag, offered] of [[null, ["No tag", "Home"]], ["Old job", ["No tag", "Home", "Old job"]]] as const) {
      const page = await open({ areas, calendar_repeats: [repeat(tag)] })
      await page.user.click(await screen.findByRole("button", { name: /^Tag for Shift/ }))
      expect(within(screen.getByRole("listbox")).getAllByRole("option").map((o) => o.textContent)).toEqual(offered)
      cleanup()
    }
  })

  it("leave them out when you edit a suggestion too, but for its own", async () => {
    for (const [area, offered] of [["Home", ["Home"]], ["Old job", ["Home", "Old job"]]] as const) {
      const page = await open({ areas, ...inbox([suggestion(1, "Lab report", { input: { title: "Lab report", preset: "Assignment", due: `${TODAY}T23:59`, area } })]) })
      await page.user.click(screen.getByRole("button", { name: /^Edit/ }))
      expect(["Home", "Old job"].filter((name) => screen.queryByRole("button", { name }))).toEqual(offered)
      cleanup()
    }
  })
})

describe("how long a to-do is, asked when it decides whether something is late (24 Dec, change 7)", () => {
  const lab = {
    key: "length:7", kind: "length", title: "How long is Lab 6?", detail: "Anywhere from 2h to 7h. At 7h it isn't done by Fri, Nov 13, 5pm.", item_id: 7, items: [],
    options: [["120", "About 2h"], ["240", "About 4h"], ["420", "About 7h"], ["unsure", "Not sure"]].map(([id, label]) => ({ id, label, detail: "", recommended: false })),
  }
  const answers = ["About 2h", "About 4h", "About 7h", "Not sure"]

  it("shows the question, its range, and each answer, none of them Friday's pick", async () => {
    await open({ status: { decisions: [lab], timer: null, alongside: [] } })
    expect(row("How long is Lab 6?").textContent).toContain("Anywhere from 2h to 7h")
    expect(screen.getByText(/To decide/).textContent).toBe("To decide · A length, when it matters")
    expect(screen.getAllByText(/At 7h it isn't done by Fri, Nov 13, 5pm\./).length).toBeGreaterThan(0)
    for (const name of answers) expect(screen.getByRole("button", { name }).className).not.toContain("btn-primary")
    expect(screen.getByText("Leave it and Friday plans the most likely length.")).toBeTruthy()
  })

  it.each([["About 7h", "420"], ["Not sure", "unsure"]])("sends %s and leaves the list at once", async (name, option) => {
    const page = await open({ status: { decisions: [lab], timer: null, alongside: [] }, conflict_resolve: never })
    await page.user.click(screen.getByRole("button", { name }))
    await waitFor(() => expect(sent(page, "conflict_resolve")).toMatchObject([{ key: "length:7", option }]))
    expect(row("How long is Lab 6?")).toBeUndefined()
  })
})
