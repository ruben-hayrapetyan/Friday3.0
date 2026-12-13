// Exams ahead, worked out apart from drawing them: how far off each is, said plainly; how ready you are; where each
// piece of prep stands against the plan; and the one line that sums it up.

import type { Block, Item, Schemas } from "@/api/client"
import { clock, dayLabel, dur, when } from "@/lib/format"
import { toMin } from "@/lib/time"
import { ahead } from "./gantt"

export type Exam = Schemas["ExamOut"]
export type Tone = "good" | "warn" | "due" | "quiet"

/** How far off an exam is: "Now" while it runs, "Today" and "Tomorrow", then days, then weeks. */
export function countdown(start: string, end: string, nowMin: number, today: string): string {
  if (nowMin >= toMin(start) && nowMin < toMin(end)) return "Now"
  return away(start, today)
}

/** How far off a day is: "Today", "Tomorrow", "In 3 days", "In 2 weeks"; "Overdue" once it has passed. */
export function away(local: string, today: string): string {
  const days = Math.round((toMin(local.slice(0, 10)) - toMin(today)) / 1440)
  if (days < 0) return "Overdue"
  if (days === 0) return "Today"
  if (days === 1) return "Tomorrow"
  if (days < 14) return `In ${days} days`
  return `In ${Math.round(days / 7)} weeks`
}

/** Its date and time, written out: "Fri, Oct 23, 7:30–9pm". */
export function sitting(start: string, end: string): string {
  const day = dayLabel(start.slice(0, 10))
  const sameDay = end.slice(0, 10) === start.slice(0, 10)
  return `${day}, ${clock(start)}${sameDay ? `–${clock(end)}` : ""}`
}

/** The share of its prep done, 0–100, by time; null with nothing to prepare. */
export function readiness(exam: Exam): number | null {
  const total = exam.done_min + exam.remaining_min
  if (!exam.prep.length) return null
  if (!total) return exam.status === "ready" ? 100 : 0
  return Math.round((exam.done_min / total) * 100)
}

export interface PrepState {
  item: Item
  state: "done" | "planned" | "late" | "unplanned"
  sessions: Block[] // its planned sessions in the plan ahead, soonest first
  note: string // where it stands, in a few words
  left: number // minutes still to do
}

/** One piece of prep against the plan: done, planned before the exam, planned after it, or not planned at all. */
export function prepState(prep: Exam["prep"][number], blocks: Block[], examStart: string, today: string): PrepState {
  const item = prep.item
  const left = item.remaining_min ?? item.duration_min ?? 0
  const sessions = blocks.filter((b) => b.item_id === item.id).sort((a, b) => a.start.localeCompare(b.start))
  if (item.status === "done") return { item, state: "done", sessions, note: "Done", left: 0 }
  const finish = prep.planned_finish
  if (!finish && !sessions.length) return { item, state: "unplanned", sessions, note: "Not planned yet", left }
  if (finish && finish > examStart) return { item, state: "late", sessions, note: `Planned after the exam, ${when(finish, today)}`, left }
  const first = sessions[0]
  const at = (local: string) => (local.startsWith(today) && local.length > 10 ? `today ${clock(local)}` : when(local, today))
  const note = !first
    ? `Planned by ${when(finish as string, today)}`
    : sessions.length === 1
      ? `${at(first.start)}–${clock(first.end)}`
      : `${sessions.length} sessions, from ${at(first.start)}`
  return { item, state: "planned", sessions, note, left }
}

/** Your rule's cut of this exam's prep, when not all exams' prep fits (planner/even_cut.py): its own share, as each
 * exam's is what fits before it, the same where exams share their days (13 Dec: an exam that morning had cut a final
 * three days on to 6%); null when nothing was cut. */
export function cutSaid(exam: Exam): string | null {
  const share = exam.cut_share
  if (share == null || share >= 1 || !exam.cut_from_min) return null
  return `Your rule cut this exam's prep to ${Math.round(share * 100)}%: ${dur(exam.cut_to_min ?? 0)} of its ${dur(exam.cut_from_min)}`
}

/** The one line under an exam that says where its prep stands, and how it should read. As the plan says it, all of
 * it: what isn't planned yet is only what has nothing planned (8 Dec, a tester's notes: "If this isn't planned, idk
 * what is": an exam with most of its prep planned said "35h 4m of prep isn't planned yet"), and prep your rule cut
 * says so, rather than counting the part it cut as not planned or doesn't fit. */
export function summary(exam: Exam, states: PrepState[], today: string): { text: string; tone: Tone } {
  const start = exam.item.start ?? ""
  const unplaced = exam.unplanned_min || states.filter((s) => s.state === "unplanned").reduce((sum, s) => sum + s.left, 0)
  const cut = cutSaid(exam)
  switch (exam.status) {
    case "no_prep":
      return { text: "Nothing to prepare yet. Add a study guide or a practice exam.", tone: "quiet" }
    case "ready":
      return { text: "All prep done.", tone: "good" }
    case "late": {
      // late, yet the planned part finishes in time: some has no room before the exam (the learned cushion, say), or
      // some is after its own earlier due (19 Nov, a user's notes: "Prep runs past the exam: it's planned to finish
      // 18:30" of an exam at 19:00: "this is technically not running past the exam")
      const finish = exam.planned_finish
      const unfit = exam.unfit_min ?? 0
      if (!finish) return { text: `${cut ? `${cut}; none` : "None"} of it has room before the exam.`, tone: "due" }
      const past = finish.length > 10 ? finish > start : finish > start.slice(0, 10)
      if (!past && unfit > 0)
        return {
          text: cut
            ? `${cut}, planned to finish ${when(finish, today)}; ${dur(unfit)} of that doesn't fit before the exam.`
            : `${dur(unfit)} of prep doesn't fit before the exam; the rest is planned to finish ${when(finish, today)}.`,
          tone: "due",
        }
      if (!past) return { text: `Some prep is planned after its own due; all of it finishes ${when(finish, today)}, before the exam.`, tone: "warn" }
      return { text: `Prep runs past the exam: it's planned to finish ${when(finish, today)}.`, tone: "due" }
    }
    case "unplanned":
      // never all of it for want of a count: what it counted was planned
      return { text: `${unplaced ? `${dur(unplaced)} of prep` : "Some prep"} isn't planned yet${cut ? `. ${cut}` : ""}.`, tone: "warn" }
    default: {
      const finish = exam.planned_finish as string
      const slack = toMin(start) - toMin(finish.length > 10 ? finish : `${finish}T23:59`)
      const before = slack > 0 ? `, ${ahead(slack)} before` : ""
      if (cut) return { text: `${cut}, planned to finish ${when(finish, today)}${before}.`, tone: "warn" }
      return { text: `${dur(exam.remaining_min)} to go, planned to finish ${when(finish, today)}${before}.`, tone: "good" }
    }
  }
}

/** Exams in the next three weeks show in full; the rest of the term waits behind a "later" fold. */
export function soonAndLater(exams: Exam[], today: string, days = 21): [Exam[], Exam[]] {
  const edge = toMin(today) + days * 1440
  const soon = exams.filter((e) => toMin((e.item.start ?? today).slice(0, 10)) < edge)
  return [soon, exams.filter((e) => !soon.includes(e))]
}

/** The course an exam is for: its tag, else a course code in its title ("MATH 2940"), else nothing. */
export function course(item: Item): string | null {
  if (item.area) return item.area
  const code = /\b([A-Z]{2,5})\s?(\d{4})\b/.exec(item.title)
  return code ? `${code[1]} ${code[2]}` : null
}
