import { describe, expect, it } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { leftWaiting, type Message, messagesOf, nextAfter, rowOf, shownFields, type Sources, spans, waitingCount } from "./messages"

const TODAY = "2026-10-29"
const YESTERDAY = "2026-10-28"

const gap = (item_id: number, title: string, more: Partial<Schemas["ReviewGap"]> = {}): Schemas["ReviewGap"] => ({
  item_id,
  title,
  planned_min: 90,
  spans: [["2026-10-28T10:15", "2026-10-28T11:45"]],
  blocks: [`T${item_id}@x`],
  ...more,
})
const suggestion = (id: number, title: string, source = "Gmail"): Schemas["SuggestionOut"] =>
  ({ id, source, origin: title, command: "add", input: { title, due: "2026-10-31T23:59" }, quotes: {}, confidence: 1, duplicate_of: null, batch: null, created: "2026-10-29T09:00", source_kind: "gmail" }) as Schemas["SuggestionOut"]
const late = { kind: "late", key: "late", title: "3 things will be late", detail: "Nothing fits before their dues.", items: [{ item_id: 1, title: "PS 9", hours: 2, due: null }] } as unknown as Schemas["Decision"]
const item = (id: number, title: string) => ({ id, title, preset: "Assignment" }) as Item

const SOURCES: Sources = {
  decisions: [late],
  days: [
    { date: YESTERDAY, gaps: [gap(10, "Psych WA8"), gap(11, "Answered already", { answer: "done" }), gap(12, "Checked off", { finished: true })], sleep: [{ kind: "bed", date: YESTERDAY, at: "2026-10-28T23:30", question: "When did you go to bed?" }] },
    { date: TODAY, gaps: [gap(20, "Chem pre-lab")], sleep: [] },
  ],
  suggestions: [suggestion(100, "Palantir screening"), suggestion(101, "CUAI zoom")],
  answered: [suggestion(99, "Accepted earlier")],
  copies: [{ key: "ps 9", keep: 1, items: [item(1, "PS 9"), item(2, "PS 9")] }],
  again: [item(30, "Read ch. 4")],
  repeats: [{ batch: "repeat:club", title: "CS Theory Club", kind: "Meeting", calendar: "student@school.edu", pattern: "Every Wednesday until May 31, 5pm–6:30pm", count: 12, first: "2026-11-04T17:00", location: "CIS Building" }],
}

describe("the Inbox as one list of messages", () => {
  const list = messagesOf(SOURCES)

  it("puts what only you can decide first, then yesterday's gaps and today's, missed sleep taps, what came in, copies, a go-over and repeating events", () => {
    expect(list.map((m) => m.key)).toEqual(["d:late", `gap:${YESTERDAY}:10`, `gap:${TODAY}:20`, `sleep:${YESTERDAY}:bed`, "s:100", "s:101", "s:99", "copies:ps 9", "again:30", "repeat:club"])
  })

  it("asks only the gaps not answered and not checked off", () => {
    expect(list.filter((m) => m.kind === "gap").map((m) => (m as Extract<Message, { kind: "gap" }>).gap.title)).toEqual(["Psych WA8", "Chem pre-lab"])
  })

  it("counts what's waiting, not suggestions you've already answered here", () => {
    expect(waitingCount(list)).toBe(9)
    expect(waitingCount(messagesOf({ ...SOURCES, repeats: [], answered: [] }))).toBe(8)
  })

  it("an answered suggestion still waiting on the server is listed once, as answered", () => {
    const twice = messagesOf({ ...SOURCES, answered: [suggestion(100, "Palantir screening")] })
    expect(twice.filter((m) => m.key === "s:100")).toHaveLength(1)
    // 22 Nov: accepted quickly, one after another, they looked unanswered while Friday saved them, and the next one
    // to open could be one already accepted
    expect(twice.find((m) => m.key === "s:100")).toMatchObject({ answered: true })
    expect(waitingCount(twice)).toBe(waitingCount(messagesOf({ ...SOURCES, answered: [] })) - 1)
    expect(nextAfter(twice, "s:101", new Set())).not.toBe("s:100")
  })

  // 24 Dec, the audit: an event that starts as the day does, Friday at 4am, was "Thu, end of day"
  it("says when an event starts, and when work is due, at the day's start", () => {
    const line = (input: object) => rowOf({ kind: "suggestion", key: "s:1", s: { ...suggestion(1, "Flight"), input: input as never } }, TODAY).line
    expect(line({ title: "Flight", start: "2026-10-30T04:00", end: "2026-10-30T06:00" })).toBe("Fri 4am")
    expect(line({ title: "Essay", due: "2026-10-30T04:00" })).toBe("due Thu, end of day")
  })

  it("says each in a row: the decision in warm, a gap's day and question, a suggestion's source", () => {
    expect(rowOf(list[0], TODAY)).toMatchObject({ title: "3 things will be late", warn: true, meta: "Decide" })
    expect(rowOf(list[1], TODAY)).toMatchObject({ title: "Psych WA8", meta: "Yesterday", line: "1h 30m planned, 10:15–11:45am: did you do it?" })
    expect(rowOf(list[2], TODAY).meta).toBe("Today")
    expect(rowOf(list[4], TODAY)).toMatchObject({ title: "Palantir screening", meta: "Gmail", icon: "envelope-simple" })
    expect(rowOf(list[7], TODAY).line).toBe("On your list 2 times: keep one")
    expect(rowOf(list[9], TODAY)).toMatchObject({ title: "CS Theory Club", line: "Every Wednesday until May 31, 5pm–6:30pm · CIS Building: do you go?" })
  })

  it("opens the next one once you've dealt with one, else the one before", () => {
    expect(nextAfter(list, "d:late", new Set())).toBe(`gap:${YESTERDAY}:10`)
    expect(nextAfter(list, "s:101", new Set())).toBe("copies:ps 9") // the answered one is passed over
    expect(nextAfter(list, "repeat:club", new Set())).toBe("again:30")
    expect(nextAfter(list, "copies:ps 9", new Set(["again:30", "repeat:club"]))).toBe("s:101")
    expect(nextAfter([list[0]], "d:late", new Set())).toBeNull()
  })
})

describe("when a task's time was", () => {
  it("drops the first am or pm when both ends share it", () => {
    expect(spans({ spans: [["2026-10-28T08:00", "2026-10-28T08:45"]] })).toBe("8–8:45am")
  })
  it("keeps both when the time crosses noon", () => {
    expect(spans({ spans: [["2026-10-28T11:30", "2026-10-28T12:30"]] })).toBe("11:30am–12:30pm")
  })
  it("lists each block", () => {
    const two = spans({ spans: [["2026-10-28T08:00", "2026-10-28T08:45"], ["2026-10-28T22:15", "2026-10-28T23:30"]] })
    expect(two).toBe("8–8:45am, 10:15–11:30pm")
  })
})

describe("a suggestion's fields", () => {
  const event = { title: "Advising", start: "2026-10-30T11:40", end: "2026-10-30T12:10", location: "Day Hall" }
  const keys = (shown: [string, string][]) => shown.map(([k]) => k)

  it("lists those it has, and work's length always", () => {
    expect(keys(shownFields(event, "add", false, {}))).toEqual(["title", "start", "end", "location"])
    expect(keys(shownFields({ title: "PS 9", due: "2026-10-31T23:59" }, "add", false, {}))).toEqual(["title", "due", "duration_min"])
  })

  it("lists a due date a change takes away (23 Dec: one removed in Todoist leaves it here too)", () => {
    expect(keys(shownFields({ id: 4, due: null }, "edit", false, {}))).toEqual(["due"])
    expect(keys(shownFields({ id: 4, end: "2026-10-30T12:10" }, "edit", false, {}))).toEqual(["end"])
  })

  it("lists a place a change takes away (24 Dec, the audit: its card said nothing had changed)", () => {
    expect(keys(shownFields({ id: 4, title: "Advising", location: null }, "edit", false, {}))).toEqual(["title", "location"])
    expect(keys(shownFields({ title: "Advising", start: "2026-10-30T11:40", location: null }, "add", false, {}))).toEqual(["title", "start"])
  })

  it("keeps a field you emptied while you edit it, to type another", () => {
    const edits = { location: null }
    expect(keys(shownFields({ ...event, ...edits }, "add", true, edits))).toContain("location")
    expect(keys(shownFields({ ...event, ...edits }, "add", false, edits))).not.toContain("location")
  })
})

describe("a syllabus accepted in one go (23 Dec, the audit)", () => {
  const three = [{ id: 1 }, { id: 2 }, { id: 3 }]
  it("leaves the one Friday couldn't add waiting, the rest answered", () => {
    expect(leftWaiting(three, { message: "Accepted 2; CS section couldn't be added: its end must be after the start", waiting: [2] })).toEqual([{ id: 2 }])
  })
  it("leaves none when all went in, or from a Friday that doesn't say", () => {
    expect(leftWaiting(three, { message: "Accepted 3", waiting: [] })).toEqual([])
    expect(leftWaiting(three, { message: "Accepted 3" })).toEqual([])
  })
})
