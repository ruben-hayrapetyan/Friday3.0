import { beforeEach, describe, expect, it } from "vitest"
import { answer, answersNow, forgetTaken, settled, unanswer, withEdit } from "./answers"
import type { Schemas } from "@/api/client"

const s = (id: number) => ({ id }) as Schemas["SuggestionOut"]

// 22 Nov: accepted quickly, then the Inbox left and opened again: they were waiting again, and accepting them a
// second time said there was no such suggestion waiting. What you answered outlives the page until Friday has it.
describe("suggestions answered in the Inbox", () => {
  beforeEach(() => forgetTaken(new Set(), true))

  it("stay answered after the Inbox closes, while Friday saves them", () => {
    answer([{ s: s(1), accepted: true, commandId: null }])
    answer([{ s: s(2), accepted: false, commandId: 7 }])
    forgetTaken(new Set([1, 2])) // opened again: the server's list still has both
    expect(answersNow().map((r) => r.s.id)).toEqual([1, 2])
  })

  it("are let go on the next visit once the server's list no longer has them, unless still being saved", () => {
    answer([{ s: s(1), accepted: true, commandId: null }])
    answer([{ s: s(2), accepted: true, commandId: 8 }])
    forgetTaken(new Set())
    expect(answersNow().map((r) => r.s.id)).toEqual([1])
  })

  it("a refused one goes back to waiting", () => {
    answer([{ s: s(3), accepted: true, commandId: null }])
    unanswer(3)
    expect(answersNow()).toEqual([])
  })
})

// 23 Nov, found debugging 0.6.6: Undo (its toast, ⌘Z, a history view) put a suggestion back on the server's list, and
// the Inbox kept it "Accepted": the server's list wins once Friday has the answer.
describe("an answer against the server's list", () => {
  const r = (id: number, commandId: number | null, savedAt?: number) => ({ s: s(id), accepted: true, commandId, savedAt })
  it("holds while Friday saves it, whatever the list says", () => {
    expect(settled([r(1, null)], new Set([1]), 5_000)).toHaveLength(1)
  })
  it("holds against a list fetched before Friday had it", () => {
    expect(settled([r(1, 7, 6_000)], new Set([1]), 5_000)).toHaveLength(1)
  })
  it("lets go when a list fetched after still has it waiting: you undid it", () => {
    expect(settled([r(1, 7, 4_000)], new Set([1]), 5_000)).toEqual([])
  })
  it("holds when the list no longer has it", () => {
    expect(settled([r(1, 7, 4_000)], new Set([2]), 5_000)).toHaveLength(1)
  })
})

// 24 Dec, the audit: the end alone was sent, so a weekly event whose card had moved on to its next time got its old
// start and a new end a week later
describe("an edited field of a suggestion", () => {
  const shown = { title: "Chess club", start: "2026-10-27T18:00", end: "2026-10-27T19:00" }
  it("takes the other half of an event's time with it, as the card shows it", () => {
    expect(withEdit({}, shown, "end", "2026-10-27T20:00")).toEqual({ start: "2026-10-27T18:00", end: "2026-10-27T20:00" })
    expect(withEdit({}, shown, "start", "2026-10-27T17:30")).toEqual({ start: "2026-10-27T17:30", end: "2026-10-27T19:00" })
  })
  it("keeps what you changed before", () => {
    const first = withEdit({ title: "Chess" }, shown, "end", "2026-10-27T20:00")
    expect(withEdit(first, shown, "start", "2026-10-27T17:30")).toEqual({ title: "Chess", start: "2026-10-27T17:30", end: "2026-10-27T20:00" })
  })
  it("adds nothing that isn't there", () => {
    expect(withEdit({}, { title: "Essay", due: "2026-10-27T23:59" }, "due", null)).toEqual({ due: null })
    expect(withEdit({}, { end: "2026-10-27T19:00" }, "end", "2026-10-27T20:00")).toEqual({ end: "2026-10-27T20:00" })
  })
})
