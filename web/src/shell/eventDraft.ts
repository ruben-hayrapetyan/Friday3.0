// The event open in the drawer, as it's held there: opened, changed, and what saving it sends.

import type { Item } from "@/api/client"
import { clock, weekday } from "@/lib/format"
import { addDays, fromMin, toMin } from "@/lib/time"
import { lastDayOf } from "@/lib/timeRange"
import { firstAlert } from "./alerts"
import { movedRule } from "./repeats"
import type { EventDraft } from "./ShellContext"

let openings = 0 // each opening is its own, the same event twice too

/** A new event's draft: an hour from the quarter hour it was asked for. */
export function draftAt(start: string, end?: string): EventDraft {
  return { opened: ++openings, id: null, title: "", start, end: end ?? fromMin(toMin(start) + 60), allDay: false, color: null, notes: "", location: "", every: null, seriesId: null, calendar: null, savesToCalendar: false }
}

/** An event to edit, as the drawer holds it. */
export function draftOf(
  item: Pick<Item, "id" | "title" | "start" | "end" | "series_id" | "color" | "notes" | "calendar" | "saves_to_calendar" | "calendar_repeat" | "chroma_color" | "category" | "category_color" | "calendar_color" | "location" | "alert_min">,
): EventDraft {
  const was = asSaved(item)
  return {
    opened: ++openings,
    id: item.id,
    ...was,
    was,
    every: null,
    seriesId: item.series_id ?? null,
    calendar: item.calendar ?? null,
    savesToCalendar: item.saves_to_calendar ?? false,
    calendarRepeat: item.calendar_repeat ?? false,
    auto: item.chroma_color
      ? { color: item.chroma_color, from: "as in Chroma" }
      : item.category_color
        ? { color: item.category_color, from: item.category ?? "its category" }
        : item.calendar_color
          ? { color: item.calendar_color, from: item.calendar ?? "its calendar" }
          : { color: null, from: "no category matches" },
  }
}

type Saved = NonNullable<EventDraft["was"]>

/** What the drawer can change of an event, as it's saved. */
function asSaved(item: Pick<Item, "title" | "start" | "end" | "color" | "notes" | "location" | "alert_min">): Saved {
  const start = item.start ?? ""
  const end = item.end ?? start
  return { title: item.title, start, end, allDay: start.endsWith("T00:00") && end.endsWith("T00:00") && end > start, alert: item.alert_min, color: item.color ?? null, notes: item.notes ?? "", location: item.location ?? "" }
}

/** Everything of a draft, as `add` takes it. Whether it keeps its time from work goes only with all day: saving
 * anything else used to send it, and undid "Skip it" (8 Nov). Its alert only when you set it (21 Dec): a calendar's own
 * stays as the calendar has it, a new one's is Friday's. */
export function allOf(draft: EventDraft): Record<string, unknown> {
  const { was } = draft
  return {
    title: draft.title.trim(),
    start: draft.start,
    end: draft.end,
    color: draft.color,
    notes: draft.notes,
    location: draft.location.trim() || null,
    ...(!was || draft.allDay !== was.allDay ? { blocks_time: !draft.allDay } : {}),
    ...(draft.alert !== undefined && draft.alert !== was?.alert ? { alert_min: draft.alert } : {}),
  }
}

/** What you changed of a saved event, its times as a pair; all of a new one. Only that is sent (23 Dec, the audit: a
 * note typed on an event dragged meanwhile put it back to its old time). */
export function changedOf(draft: EventDraft): Record<string, unknown> {
  const all = allOf(draft)
  if (!draft.was) return all
  const before = allOf({ ...draft, ...draft.was })
  const moved = all.start !== before.start || all.end !== before.end
  return Object.fromEntries(Object.entries(all).filter(([k, v]) => (k === "start" || k === "end" ? moved : v !== before[k])))
}

/** Something typed or changed, that closing would lose. */
export function unsaved(draft: EventDraft): boolean {
  if (draft.every) return true
  return draft.id === null ? !!(draft.title.trim() || draft.notes.trim() || draft.location.trim()) : Object.keys(changedOf(draft)).length > 0
}

/** An open event changed elsewhere (dragged, or its calendar read again): what you haven't touched follows it. */
export function refreshedDraft(draft: EventDraft, item: Parameters<typeof asSaved>[0]): EventDraft {
  const { was } = draft
  const now = asSaved(item)
  if (!was || (Object.keys(now) as (keyof Saved)[]).every((k) => now[k] === was[k])) return draft
  const kept = (Object.keys(now) as (keyof Saved)[]).filter((k) => draft[k] !== was[k])
  const times = kept.some((k) => k === "start" || k === "end" || k === "allDay") ? { start: draft.start, end: draft.end, allDay: draft.allDay } : {}
  return { ...draft, ...now, ...Object.fromEntries(kept.map((k) => [k, draft[k]])), ...times, was: now }
}

/** What What if answered of the change that made an event: of one that repeats, its first time and its rule. */
export interface TriedMade {
  created?: number[]
  start?: string | null
  end?: string | null
  every?: string | null
}

/** A tried event (What if) saved again: the change that made it, its words too, with what you changed here laid over it
 * (23 Dec, the audit: a weekly event changed once became a single one; 24 Dec: so did one tried in words). The change is
 * the whole repeat's, so another of its times moved moves them all by as much, from its own first one: the day only
 * where its rule moves with it ("every Wed" to "every Thu"; every day stays every day). */
export function restaged(input: Record<string, unknown>, draft: EventDraft, made: TriedMade = {}): Record<string, unknown> {
  const { start, end: _, ...changed } = changedOf(draft)
  const was = draft.was ?? draft
  const rule = (input.every ?? made.every ?? null) as string | null
  const every = draft.every ?? movedRule(rule, was.start, draft.start)
  const kept = { ...input, ...changed, ...(every && every !== rule ? { every } : {}), when: "fixed" }
  if (start === undefined) return kept
  const to = rule && every === rule ? was.start.slice(0, 11) + draft.start.slice(11) : draft.start
  const first = toMin((input.start ?? made.start ?? was.start) as string) + toMin(to) - toMin(was.start)
  return { ...kept, start: fromMin(first), end: fromMin(first + toMin(draft.end) - toMin(draft.start)) }
}

/** Its end at another time of day: for an event of a day or more, on the day it ends now; for a shorter one, the next
 * such time after its start (23 Dec, the audit: a trip to Sunday at 2pm, ended at 3pm, ended on Saturday). One that
 * ends at midnight is on the day before it, and midnight typed is its last day's end (24 Dec, the audit: a trip through
 * Saturday, ended at 11pm, ended on Sunday). */
export function withEnd(draft: EventDraft, time: string): { end: string } {
  const long = toMin(draft.end) - toMin(draft.start) >= 24 * 60
  const day = long ? lastDayOf(draft.end) : draft.start.slice(0, 10)
  const end = `${long && time === "00:00" ? addDays(day, 1) : day}T${time}`
  return { end: toMin(end) > toMin(draft.start) ? end : fromMin(toMin(end) + 24 * 60) }
}

/** All day switched on, or off again: back to the time it had, on the day it's on now (23 Dec, the audit: a look at
 * All day made a 2pm event one at nine). On, one of a day or more covers every day it's on (24 Dec, the audit: a weekend
 * away became its Friday); one that ends at midnight, not the day after. One that never had a time gets nine, on its
 * first day, to ten on its last. */
export function withAllDay(draft: EventDraft, on: boolean): Partial<EventDraft> {
  const day = draft.start.slice(0, 10)
  const long = toMin(draft.end) - toMin(draft.start) >= 24 * 60
  const last = long ? fromMin(toMin(draft.end) - 1).slice(0, 10) : day
  if (on) return { allDay: true, start: `${day}T00:00`, end: `${addDays(last, 1)}T00:00`, timed: { start: draft.start, end: draft.end } }
  const had = draft.timed ?? { start: `${day}T09:00`, end: `${last}T10:00` }
  const start = `${day}T${had.start.slice(11, 16)}`
  return { allDay: false, start, end: fromMin(toMin(start) + toMin(had.end) - toMin(had.start)) }
}

/** Its alert as All day is switched: the other kind's first one goes to this kind's (10 minutes before, the day before
 * at 9am), and so does one on an all-day event's own day, which would come after a timed one's start (24 Dec, the audit:
 * 9 hours after it). Switched back, it has the alert it was saved with. */
export function alertSwitched(draft: EventDraft, on: boolean): Partial<EventDraft> {
  if (draft.alert !== firstAlert(!on) && (on || (draft.alert ?? 0) >= 0)) return {}
  return { alert: draft.was?.allDay === on ? draft.was.alert : firstAlert(on) }
}

/** When it is, in words, under its times: "Thu 12, 2pm–3pm · 1 h"; one of a day or more names the day it ends too. */
export function saidTimes(d: Pick<EventDraft, "start" | "end" | "allDay">): string {
  const day = d.start.slice(0, 10)
  const name = (date: string) => `${weekday(date)} ${Number(date.slice(8, 10))}`
  if (d.allDay) {
    const last = addDays(d.end.slice(0, 10), -1)
    return last === day ? `${name(day)}, all day` : `${name(day)} to ${name(last)}, all day`
  }
  const minutes = toMin(d.end) - toMin(d.start)
  const h = Math.floor(minutes / 60)
  const length = h && minutes % 60 ? `${h} h ${minutes % 60} min` : h ? `${h} h` : `${minutes} min`
  const ends = minutes >= 24 * 60 ? `${name(d.end.slice(0, 10))}, ` : ""
  return `${name(day)}, ${clock(d.start)}–${ends}${clock(d.end)} · ${length}`
}
