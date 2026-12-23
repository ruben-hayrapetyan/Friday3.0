// The tasks ⌘K finds (3 Nov: "items marked as done still show up in my cmd k"; it asked for every task, done,
// deleted and skipped too, and kept the first eight that matched). Only what's still open, a title starting with
// what you typed first, and one that repeats once, as its next open time (23 Dec, the audit: a daily "Read 20 min"
// took all eight places from "Reading 16.4 for Friday").

import { nextOccurrences } from "@/lib/todo"

interface Task {
  id: number
  title: string
  status: string
  series_id?: number | null
  release?: string | null
  due?: string | null
}

/** `next`: when each is planned next, to say which time of a repeat that is. */
export function openMatches<T extends Task>(items: readonly T[], typed: string, limit = 8, next: ReadonlyMap<number, { start: string }> = new Map()): T[] {
  const q = typed.trim().toLowerCase()
  const open = items.filter((i) => i.status === "todo" && i.title.toLowerCase().includes(q))
  const once = new Set(nextOccurrences(open, next).map(({ item }) => item.id))
  const starts = (i: T) => (q && i.title.toLowerCase().startsWith(q) ? 0 : 1)
  return open
    .filter((i) => once.has(i.id))
    .map((i, n) => ({ i, n }))
    .sort((a, b) => starts(a.i) - starts(b.i) || a.n - b.n)
    .slice(0, limit)
    .map(({ i }) => i)
}
