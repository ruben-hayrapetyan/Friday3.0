// The Inbox as one list of messages (29 Oct: "there are too many subcategories of inbox, simplify it and make
// everything just a message the user needs to deal with in inbox"): each thing waiting is a message with a line to
// say what it is, opened beside the list to deal with, and gone once you have. Most pressing first: what only you can
// decide; then the planned time Friday can't account for, yesterday's before today's, and sleep taps you missed; what
// came in from mail, calendars and syllabi; copies of a task; a go-over you started; each repeating calendar event not
// planned around yet (29 Oct: "i don't see any concrete action": go, or leave it out).

import type { Item, Schemas } from "@/api/client"
import type { Ask } from "./asks"
import { clockTime, clock, dayLabel, dur, lateBy, startWhen, when } from "@/lib/format"
import { addDays } from "@/lib/time"

type Decision = Schemas["Decision"]
type Gap = Schemas["ReviewGap"]
type SleepAsk = Schemas["SleepAsk"]
type Suggestion = Schemas["SuggestionOut"]
type Group = Schemas["DuplicateGroup"]
type Repeat = Schemas["RepeatFound"]

export type Message =
  | { kind: "decision"; key: string; decision: Decision }
  | { kind: "gap"; key: string; date: string; gap: Gap }
  | { kind: "sleep"; key: string; ask: SleepAsk }
  | { kind: "suggestion"; key: string; s: Suggestion; answered?: boolean }
  | { kind: "copies"; key: string; group: Group; from: Record<number, string> }
  | { kind: "again"; key: string; item: Item; from?: string }
  | { kind: "repeat"; key: string; found: Repeat }
  | { kind: "ask"; key: string; ask: Ask }

export interface Sources {
  decisions: Decision[]
  days: { date: string; gaps: Gap[]; sleep: SleepAsk[] }[] // yesterday, then today
  suggestions: Suggestion[]
  answered?: Suggestion[] // dealt with here this visit, shown grayed after the rest
  copies: Group[]
  copySources?: Record<number, string>
  again: Item[]
  againSources?: Record<number, string>
  repeats: Repeat[] // repeating calendar events waiting to come in, one message each
  asks?: Ask[] // Friday's questions: what it learned, which day, meals, sleep (C75)
}

/** A gap still to answer: no answer yet and the task not checked off. */
export const open = (g: Gap) => !g.answer && !g.finished

export function messagesOf(src: Sources): Message[] {
  const out: Message[] = src.decisions.map((d) => ({ kind: "decision", key: `d:${d.key}`, decision: d }))
  for (const day of src.days)
    for (const gap of day.gaps.filter(open)) out.push({ kind: "gap", key: `gap:${day.date}:${gap.item_id}`, date: day.date, gap })
  for (const day of src.days) for (const ask of day.sleep) out.push({ kind: "sleep", key: `sleep:${ask.date}:${ask.kind}`, ask })
  // with what it's based on: the next day to compare is another message, not the one just answered (23 Dec, the audit:
  // they shared a key, so the next stayed hidden as dealt with until you left the Inbox)
  for (const ask of src.asks ?? []) out.push({ kind: "ask", key: `ask:${ask.key}:${ask.evidence}`, ask })
  // answered here wins over the server's list, which has it until Friday has saved it (22 Nov: accepted quickly, they
  // looked unanswered meanwhile)
  const answered = new Set((src.answered ?? []).map((s) => s.id))
  for (const s of src.suggestions) if (!answered.has(s.id)) out.push({ kind: "suggestion", key: `s:${s.id}`, s })
  for (const s of src.answered ?? []) out.push({ kind: "suggestion", key: `s:${s.id}`, s, answered: true })
  for (const group of src.copies) out.push({ kind: "copies", key: `copies:${group.key}`, group, from: src.copySources ?? {} })
  for (const item of src.again) out.push({ kind: "again", key: `again:${item.id}`, item, from: src.againSources?.[item.id] })
  for (const found of src.repeats) out.push({ kind: "repeat", key: found.batch, found })
  return out
}

/** Messages still to deal with: answered suggestions aside. */
export const waitingCount = (messages: Message[]) => messages.filter((m) => !(m.kind === "suggestion" && m.answered)).length

/** "Thursday, October 29". */
export const dayName = (date: string) => dayLabel(date, { long: true })

/** "Today", "Yesterday", or the day. */
export function dayWord(date: string, today: string): string {
  return date === today ? "Today" : date === addDays(today, -1) ? "Yesterday" : dayLabel(date)
}

/** When a gap's blocks were: "8–8:45am, 10:15–11:30am". */
export function spans(g: Pick<Gap, "spans">): string {
  return g.spans.map(([s, e]) => `${clock(s).replace(/(am|pm)$/, (m) => (clock(e).endsWith(m) ? "" : m))}–${clock(e)}`).join(", ")
}

export const SOURCE_ICONS: Record<string, string> = { gmail: "envelope-simple", ics: "rss", gcal: "google-logo", upload: "file-text" }
const DECISION_ICONS: Record<string, string> = { lock: "lock-simple", learned: "scales", late: "clock-countdown", length: "hourglass-medium" }

export interface Row {
  icon: string
  title: string
  line: string
  meta: string
  warn?: boolean // what only you can decide
}

/** A message as its row in the list says it. */
export function rowOf(m: Message, today: string): Row {
  switch (m.kind) {
    case "decision": {
      const d = m.decision
      const items = d.items ?? []
      const line = items.length ? items.map((i) => `${i.title} (${i.planned === false ? "not planned" : `${lateBy(i.hours)} late`})`).join(", ") : d.detail
      return { icon: DECISION_ICONS[d.kind] ?? "hand-pointing", title: d.title, line, meta: "Decide", warn: true }
    }
    case "gap":
      return { icon: "cards", title: m.gap.title, line: `${dur(m.gap.planned_min)} planned, ${spans(m.gap)}: did you do it?`, meta: dayWord(m.date, today) }
    case "sleep":
      return { icon: "moon", title: m.ask.question, line: `A sleep tap you missed; usually ${clockTime(m.ask.at.slice(11, 16))}`, meta: dayWord(m.ask.date, today) }
    case "suggestion": {
      const f = m.s.input as Record<string, unknown>
      const at = (f.due ?? f.start) as string | undefined
      if (m.s.command === "drop") return { icon: SOURCE_ICONS[m.s.source_kind ?? ""] ?? "tray", title: String(f.title ?? m.s.origin), line: "Gone from its calendar", meta: m.s.source }
      const said = at ? (f.due ? `due ${when(at, today)}` : startWhen(at, today)) : (f.preset as string | undefined)
      // a change says only what changed, so one of an event's place or name has no time (24 Dec: it said "To add")
      const line = m.s.command === "edit" ? ["A change", said ?? f.location].filter(Boolean).join(" · ") : (said ?? "To add")
      return { icon: SOURCE_ICONS[m.s.source_kind ?? ""] ?? "tray", title: String(f.title ?? m.s.origin), line, meta: m.s.source }
    }
    case "copies":
      return { icon: "copy", title: m.group.items[0]?.title ?? m.group.key, line: `On your list ${m.group.items.length} times: keep one`, meta: "Copies" }
    case "again":
      return { icon: "arrow-counter-clockwise", title: m.item.title, line: `${m.item.preset ?? "No kind"} · from ${m.from ?? "you"}: keep it?`, meta: "Go over" }
    case "repeat":
      return { icon: "repeat", title: m.found.title, line: `${m.found.pattern}${m.found.location ? ` · ${m.found.location}` : ""}: do you go?`, meta: "Repeats" }
    case "ask":
      return { icon: m.ask.icon, title: m.ask.title, line: m.ask.why, meta: "Question" }
  }
}

/** What became of a suggestion you took, in a word for its row and in a line: dropped, updated or added (23 Dec, the
 * audit: an event taken off the plan said "Accepted. It's in your plan."). */
export function taken(s: Pick<Schemas["SuggestionOut"], "command" | "duplicate_of">): { word: string; line: string } {
  if (s.command === "drop") return { word: "Dropped", line: "Dropped. It's off your plan." }
  if (s.command === "edit" || s.duplicate_of != null) return { word: "Updated", line: "Updated. The change is in your plan." }
  return { word: "Accepted", line: "Accepted. It's in your plan." }
}

/** The message after `key` once it's dealt with: the next still waiting, else the one before, else none. */
export function nextAfter(messages: Message[], key: string, gone: Set<string>): string | null {
  const live = (m: Message) => !gone.has(m.key) && m.key !== key && !(m.kind === "suggestion" && m.answered)
  const at = messages.findIndex((m) => m.key === key)
  const after = messages.slice(at + 1).find(live)
  const before = [...messages.slice(0, Math.max(0, at))].reverse().find(live)
  return (after ?? before)?.key ?? null
}

const FIELDS: [string, string][] = [
  ["title", "Title"],
  ["preset", "Kind"],
  ["area", "Tag"],
  ["due", "Due"],
  ["start", "Starts"],
  ["end", "Ends"],
  ["location", "Where"],
  ["duration_min", "Length"],
  ["every", "Repeats"],
]

/** A suggestion's fields as its message lists them, [key, label]: those it has; work's length always, so a 12-hour
 * assignment isn't accepted as Friday's 2-hour guess unnoticed; and while you edit, the kind, tag, due and length to
 * set, and any you've changed, emptied too (audit, 12 Nov: clearing Where to type another took its box away). A
 * change that takes the due date away says so (23 Dec: a due removed in Todoist leaves it here too), or the place (24
 * Dec: a change says only what its calendar changed, and this one's card said nothing). */
export function shownFields(fields: Record<string, unknown>, command: string, editing: boolean, edits: Record<string, unknown>): [string, string][] {
  const work = fields.start == null && command === "add"
  return FIELDS.filter(([k]) => fields[k] != null || (k === "duration_min" && work) || (["due", "location"].includes(k) && command === "edit" && k in fields) || (editing && (["preset", "area", "due", "duration_min"].includes(k) || k in edits)))
}

/** Of a source's suggestions accepted in one go, those Friday couldn't add (its answer names them and says why): they
 * still wait (23 Dec, the audit: one wrong refused them all). */
export function leftWaiting<T extends { id: number }>(these: T[], answer: { message: string; waiting?: number[] }): T[] {
  return these.filter((x) => answer.waiting?.includes(x.id))
}
