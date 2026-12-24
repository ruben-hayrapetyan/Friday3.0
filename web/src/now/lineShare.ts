import type { Block, Item } from "@/api/client"
import { dur } from "@/lib/format"
import { progress } from "@/todo/groups"
import { toMin } from "@/lib/time"
import { fridays, underWay } from "@/lib/whatsLeft"

/** What the Now bar's line says: how full it is and, on hover, in words. */
export type Line = { pct: number; words: string }

/** For work: how much of the task is done, as To-do details counts it (done of done + left), with the minutes the
 * timer has run so far (30 Nov: the line was how far through the planned block you were, and read as how much of the
 * assignment was done; you chose "Share of the task done"). Open-ended work and work with no length fill nothing. */
export function taskLine(item: Item | undefined, runningMin = 0): Line {
  if (!item) return { pct: 0, words: "" }
  if (item.amount === "open") return { pct: 0, words: "Fills free time: no length to fill" }
  const total = item.done_min + (item.remaining_min ?? 0)
  if (!total) return { pct: 0, words: "No length yet" }
  if (fridays(item)) {
    // its length grows with the work; how much you said is done is how full it is, as in its details (24 Dec)
    const now = underWay(item, Math.max(0, runningMin))
    const { pct, text } = progress(now)
    if (now.done_min) return { pct, words: now.share == null ? `${text} done` : `${text}, about ${dur(now.remaining_min ?? 0) || "0m"} left` }
  }
  const done = item.done_min + Math.max(0, runningMin)
  return { pct: Math.min(100, Math.round((done / total) * 100)), words: `${dur(done)} of ${dur(total)} done` }
}

/** In a class or another event: how much of it has gone by. */
export function eventLine(cur: Pick<Block, "start" | "end">, nowMin: number): Line {
  const start = toMin(cur.start)
  const length = Math.max(1, toMin(cur.end) - start)
  const gone = Math.max(0, Math.min(length, nowMin - start))
  return { pct: Math.round((gone / length) * 100), words: `${dur(gone)} of ${dur(length)} gone` }
}
