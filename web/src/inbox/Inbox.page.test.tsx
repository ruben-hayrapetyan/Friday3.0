// @vitest-environment happy-dom
// The Inbox with its messages given to it (23 Dec, the audit): the message you're on stays open, one press answers one
// message, what you edited is what's accepted and is kept through a refusal, and what it says of each is so.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLayoutEffect } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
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
  rules: [], rule_clashes: [], meals: null, sleep: null, asks_later: { later: {} }, areas: [], items: [], plan: { blocks: [], fixed: [] },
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
const rows = () => within(screen.getByRole("list", { name: "Waiting for you" })).queryAllByRole("listitem")
const row = (title: string) => rows().find((r) => r.textContent?.includes(title)) as HTMLElement
const current = () => rows().find((r) => r.getAttribute("aria-current") === "true")?.textContent ?? ""
const accept = () => screen.getByRole("button", { name: /^Accept(?! all)/ }) // the open one's, not its whole source's
/** Undo in the open message, not a toast's. */
const undo = async () => within((await screen.findByText(/^Accepted\. /)).parentElement as HTMLElement).getByRole("button", { name: /^Undo/ })
const sent = (page: { asked: { name: string; body: Given }[] }, name: string) => page.asked.filter((a) => a.name === name).map((a) => a.body)

beforeEach(() => (localStorage.clear(), forgetTaken(new Set(), true), forgetEdits()))
afterEach(() => (cleanup(), vi.restoreAllMocks()))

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
