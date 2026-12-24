// A project's timeline, worked out apart from drawing it: the days it spans, the hours of each day it shows
// (nights fold away so a two-hour session reads as more than a sliver), and where a time falls across them.

import type { Schemas } from "@/api/client"
import { when } from "@/lib/format"
import { addDays, type Span, toMin } from "@/lib/time"

export interface Frame {
  first: string // the first day shown
  days: number
  from: number // minutes after midnight each day's column opens at
  to: number // and closes at
}

const OPEN = 7 * 60 // a day shows 7am to 11pm, wider when something is planned outside it
const CLOSE = 23 * 60

/** A due date without a time is due by the end of that day. */
export function dueAt(due: string): string {
  return due.length > 10 ? due : `${due}T23:59`
}

/** Today (or the first session, if earlier) through the due date or the last session, whichever is later; at
 * least three days. */
export function frame(today: string, due: string | null, blocks: Span[]): Frame {
  const starts = blocks.map((b) => b.start).sort()
  // A session ending at midnight ends the day before.
  const ends = blocks.map((b) => (b.end.slice(11, 16) === "00:00" ? addDays(b.end.slice(0, 10), -1) : b.end.slice(0, 10)))
  const first = [today, ...starts.map((s) => s.slice(0, 10))].sort()[0]
  const last = [first, ...(due ? [dueAt(due).slice(0, 10)] : []), ...ends].sort().at(-1) as string
  const days = Math.max(3, Math.round((toMin(last) - toMin(first)) / 1440) + 1)
  let from = OPEN
  let to = CLOSE
  for (const b of blocks) {
    const s = toMin(b.start) - toMin(b.start.slice(0, 10))
    const e = b.end.slice(0, 10) > b.start.slice(0, 10) ? 1440 : toMin(b.end) - toMin(b.end.slice(0, 10))
    from = Math.min(from, Math.floor(s / 60) * 60)
    to = Math.max(to, Math.ceil(e / 60) * 60)
  }
  return { first, days, from, to }
}

type Project = Schemas["ProjectOut"]

/** The line under a project's timeline: when it's planned to finish against its due, and, behind for another reason,
 * which steps and why (24 Dec, the audit: "Behind" stood over "Planned to finish Sat 11:15am, 2 days before it's due",
 * with nothing said of the step planned past its own due). A step has no room when the plan says so of it
 * (`step_note`); one with no time and nothing said just waits for the plan (24 Dec: a step added a moment ago "didn't
 * fit before the due", in a project with no due). */
export function finishLine(p: Project, today: string, now: string): string {
  const over = new Set(p.children.map((c) => c.parent_id))
  const open = p.children.filter((c) => c.status === "todo" && !over.has(c.id))
  const note = (id: number) => p.step_note?.[String(id)] ?? ""
  const due = p.item.due ? dueAt(p.item.due) : null
  if (p.status === "unplanned") return open.some((s) => /^No room/.test(note(s.id))) ? `Some steps don't fit before ${due ? "the due" : "their due"}: free up time, or move the due.` : "Some steps aren't planned yet."
  const finish = p.planned_finish && due ? `Planned to finish ${when(p.planned_finish, today)}, ${finishWords(p.planned_finish, due)}` : ""
  if (p.status !== "late" || finish.endsWith("after it's due")) return finish && `${finish}.`
  const why = new Map<string, string[]>()
  const say = (one: string, title: string) => why.set(one, [...(why.get(one) ?? []), `“${title}”`])
  for (const s of open) {
    if (s.due && (p.step_finish?.[String(s.id)] ?? "") > s.due) say("planned past its own due", s.title)
    else if (/^No room/.test(note(s.id))) say(note(s.id).replace(/^No/, "no"), s.title)
    else if (/^Its last day/.test(note(s.id))) say("past its last day under your rule", s.title)
    else if (!s.remaining_min && (s.due ?? due ?? now) < now) say(s.due ? "past its own due" : "still open past the due", s.title)
  }
  const reasons = [...why].map(([one, titles]) => {
    const many = titles.length > 1
    const words = many ? one.replace("its own due", "their own dues").replace("its due", "their dues").replace("its last day", "their last day") : one
    return `${listed(titles)} ${one.startsWith("no") ? (many ? "have" : "has") : many ? "are" : "is"} ${words}`
  })
  if (!reasons.length) return finish && `${finish}.`
  return `${finish && `${finish}, but `}${reasons.join(", and ")}.`
}

/** "A", "A and B", "A, B and 2 more". */
const listed = (names: string[]) => (names.length <= 2 ? names.join(" and ") : `${names[0]}, ${names[1]} and ${names.length - 2} more`)

/** Where a time falls across the frame, from 0 (its first day opening) to 1 (its last day closing). A time in the
 * folded night sits at the edge of its day. */
export function place(f: Frame, local: string): number {
  const minute = toMin(local) - toMin(f.first)
  const day = Math.floor(minute / 1440)
  if (day < 0) return 0
  if (day >= f.days) return 1
  const within = Math.min(f.to, Math.max(f.from, minute - day * 1440))
  return (day + (within - f.from) / (f.to - f.from)) / f.days
}

/** How long before the due date, said plainly: "under an hour", "5 hours", "1 day", "3 days". */
export function ahead(minutes: number): string {
  if (minutes < 60) return "under an hour"
  const hours = Math.round(minutes / 60)
  const [n, unit] = hours < 24 ? [hours, "hour"] : [Math.round(minutes / 1440), "day"]
  return `${n} ${unit}${n === 1 ? "" : "s"}`
}

/** When a project finishes against its due: "3 days before it's due", "the day it's due", "after it's due". A finish
 * that's only a day (work past the plan's detailed days) ends with that day, or at the due when that's the day (23 Dec,
 * the audit: read as its midnight, a finish on Sunday was "2 days before" a due on Monday 11:59pm). */
export function finishWords(finish: string, due: string): string {
  const timed = finish.length > 10
  if (timed ? toMin(finish) > toMin(due) : finish > due.slice(0, 10)) return "after it's due"
  const slack = toMin(due) - (timed ? toMin(finish) : Math.min(toMin(due), toMin(`${finish}T23:59`)))
  return slack ? `${ahead(slack)} before it's due` : "the day it's due"
}
