// ⌘K finds open tasks only (3 Nov).
import { describe, expect, it } from "vitest"
import { openMatches } from "./tasks"

const t = (id: number, title: string, status = "todo") => ({ id, title, status })

describe("glass box", () => {
  it("leaves out done, deleted and skipped tasks", () => {
    const items = [t(1, "Chem chapter 9", "done"), t(2, "Chem chapter 10"), t(3, "Chem lab", "dropped"), t(4, "Chem quiz", "skipped")]
    expect(openMatches(items, "chem").map((i) => i.id)).toEqual([2])
  })
  it("a title starting with what you typed comes first, the rest in their order", () => {
    const items = [t(1, "Read chem notes"), t(2, "Chem chapter 10"), t(3, "Old chem quiz prep"), t(4, "Chemistry lab")]
    expect(openMatches(items, "chem").map((i) => i.id)).toEqual([2, 4, 1, 3])
  })
  it("nothing typed: the open ones, as listed", () => {
    expect(openMatches([t(1, "A", "done"), t(2, "B"), t(3, "C")], " ").map((i) => i.id)).toEqual([2, 3])
  })
  it("eight at most", () => {
    expect(openMatches(Array.from({ length: 20 }, (_, n) => t(n, `Task ${n}`)), "task")).toHaveLength(8)
  })
})

describe("black box", () => {
  it("done tasks never take an open one's place", () => {
    const items = [...Array.from({ length: 10 }, (_, n) => t(n, `Reading ${n}`, "done")), t(99, "Reading 99")]
    expect(openMatches(items, "reading").map((i) => i.id)).toEqual([99])
  })
  it("whatever is typed, every hit is open and matches, each once", () => {
    const items = [t(1, "Essay draft"), t(2, "essay outline", "done"), t(3, "Draft email"), t(4, "Essay", "dropped")]
    for (const typed of ["", "e", "essay", "DRAFT", "zzz"]) {
      const hits = openMatches(items, typed)
      for (const h of hits) {
        expect(h.status).toBe("todo")
        expect(h.title.toLowerCase()).toContain(typed.trim().toLowerCase())
      }
      expect(new Set(hits.map((h) => h.id)).size).toBe(hits.length)
    }
  })
})

// 23 Dec, the audit: a daily "Read 20 min" was listed eight times, and "Reading 16.4 for Friday" wasn't there at all
describe("a to-do that repeats", () => {
  const daily = (n: number, title = "Read 20 min") => ({ ...t(100 + n, title), series_id: 7, release: `2026-10-${20 + n}T04:00`, due: `2026-10-${21 + n}T04:00` })
  const reading = { ...t(1, "Reading 16.4 for Friday"), series_id: null, release: null, due: "2026-10-29T10:00" }

  it("is one row, its next open time, so the rest of what matches is there", () => {
    const items = [daily(3), daily(1), daily(2), ...Array.from({ length: 5 }, (_, n) => daily(4 + n)), reading]
    expect(openMatches(items, "read").map((i) => i.id)).toEqual([101, 1])
  })
  it("is folded before the eight are taken, whatever is typed, and its done times don't count", () => {
    const items = [{ ...daily(0), status: "done" }, ...Array.from({ length: 9 }, (_, n) => daily(n + 1)), ...Array.from({ length: 9 }, (_, n) => ({ ...reading, id: n + 1 }))]
    expect(openMatches(items, "").map((i) => i.id)).toEqual([101, 1, 2, 3, 4, 5, 6, 7])
  })
  it("goes by when it's planned next, and one time you renamed is found by its own name", () => {
    const next = new Map([[102, { start: "2026-10-20T09:00" }]])
    expect(openMatches([daily(1), daily(2)], "read", 8, next).map((i) => i.id)).toEqual([102])
    expect(openMatches([daily(1), daily(2, "Read the preface")], "preface").map((i) => i.id)).toEqual([102])
  })
})
