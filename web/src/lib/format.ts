import { parseLength as readLength } from "./lengths"
import { dayStartClock } from "./dayStart"
import { clockSetting } from "./clock"
import { addDays, ampm, clockTime, fromMin, toMin } from "./time"

export { ampm, clockTime }

const WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
const WEEKDAY_LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
const MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
const MONTH_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

/** A local time on your clock: "2:30pm" or "14:30". */
export function clock(local: string): string {
  return clockTime(local.slice(11, 16))
}

/** "Thu". */
export function weekday(date: string): string {
  return WEEKDAY[new Date(toMin(date) * 60000).getUTCDay()]
}

/** "Thursday". */
export function weekdayLong(date: string): string {
  return WEEKDAY_LONG[new Date(toMin(date) * 60000).getUTCDay()]
}

/** A date's month and day in US order: "Nov 12", "November 12" (`long`), "Nov 12, 2027" (`year`). */
export function monthDay(date: string, { long = false, year = false }: { long?: boolean; year?: boolean } = {}): string {
  const text = `${(long ? MONTH_LONG : MONTH)[Number(date.slice(5, 7)) - 1]} ${Number(date.slice(8, 10))}`
  return year ? `${text}, ${date.slice(0, 4)}` : text
}

/** A day as Friday writes it, in US order (13 Dec, the user chose "Thursday, Nov 12"): "Thu, Nov 12", or
 * "Thursday, November 12" (`long`). */
export function dayLabel(date: string, { long = false }: { long?: boolean } = {}): string {
  return `${long ? weekdayLong(date) : weekday(date)}, ${monthDay(date, { long })}`
}

/** A day by its name in a sentence: "Sunday" within the coming week, "Sunday, January 10" any other. */
export function dayNamed(date: string, today: string): string {
  const days = (toMin(date) - toMin(today)) / 1440
  return days >= 0 && days < 7 ? weekdayLong(date) : dayLabel(date, { long: true })
}

/** "2pm" today, "Tue 2pm" within the week, "Fri, Nov 6, 5pm" further off; a bare date has no time ("Tue", "Fri, Nov 6").
 * For a due or an end; when something starts is `startWhen`. */
export function when(local: string, today: string): string {
  return atDayStart(local) ? `${startWhen(dueDay(local), today)}, end of day` : startWhen(local, today)
}

/** The day something due then is due on: its date, or the day before when it's due as your day starts, which is how a
 * repeat with no due of its own is kept ("problem set every friday" ends as Saturday starts). Every list by day and
 * every "due inside" goes by this, so none has it on the day after the one its row says (24 Dec, the audit: "due Fri,
 * end of day" under "Sat 24", and on the Friday itself under Tomorrow). The phone's Words.dueDay; the server marks its
 * own (calendar.py due_shown). */
export function dueDay(due: string): string {
  return atDayStart(due) ? addDays(due.slice(0, 10), -1) : due.slice(0, 10)
}

/** Whether a due is the end of the day before it: a planning day runs to your day start. */
const atDayStart = (due: string) => due.slice(11, 16) === dayStartClock()

/** A due with its day in full, for a tooltip: "Fri, Oct 30, 5pm", "Tue, Dec 30, end of day". */
export function fullDue(due: string): string {
  return `${dayLabel(dueDay(due))}, ${atDayStart(due) ? "end of day" : clockTime(due)}`
}

/** When something starts, in the same words: at your day start too, a flight Thursday at 4am is "Thu 4am" (23 Dec, the
 * audit: Search and the Now bar said "Wed, end of day"). The phone's Words.at. */
export function startWhen(local: string, today: string): string {
  const date = local.slice(0, 10)
  const time = local.length > 10 ? clock(local) : ""
  if (local.startsWith(today) && time) return time
  // a weekday alone only for the days ahead: a Monday gone and the Monday coming read alike (24 Nov, the late list)
  const days = (toMin(date) - toMin(today)) / 1440
  if (days >= 0 && days < 7) return time ? `${weekday(date)} ${time}` : weekday(date)
  return time ? `${dayLabel(date)}, ${time}` : dayLabel(date)
}

export function length(minutes: number, estimated = false): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  const text = h && m ? `${h}h${m}` : h ? `${h}h` : `${m}m`
  return estimated ? `~${text}` : text
}

/** "2h 30m", "45m": lengths the way v22 writes them. */
export function dur(minutes: number): string {
  const m = Math.round(minutes)
  const h = Math.floor(m / 60)
  const r = m % 60
  return h ? `${h}h${r ? ` ${r}m` : ""}` : `${r}m`
}

/** A day's timed sittings, in order: "2:45–2:48pm, 3:11–3:36pm", or "14:45–14:48, 15:11–15:36" on the 24-hour clock
 * (each from its start for as long as it ran; one
 * that picks up where the last ended, as a replan's cut leaves it, is the same sitting). */
export function sittings(rows: { source?: unknown; start?: unknown; minutes?: unknown }[], date: string): string {
  const spans = rows
    .filter((r) => r.source === "timer" && typeof r.start === "string" && r.start.startsWith(date))
    .map((r) => [toMin(r.start as string), toMin(r.start as string) + (Number(r.minutes) || 0)])
    .sort(([a], [b]) => a - b)
  const joined: number[][] = []
  for (const [from, to] of spans) {
    const last = joined[joined.length - 1]
    if (last && from <= last[1]) last[1] = Math.max(last[1], to)
    else joined.push([from, to])
  }
  return joined
    .map(([from, to]) => {
      return clockSpan(fromMin(from), fromMin(to))
    })
    .join(", ")
}

/** Two times as a span on your clock, the half said once when both share it: "2:45–3:30pm", "11am–1pm", "14:45–15:30"
 * (only the 12-hour clock has a half to drop: two 24-hour times ending alike, 14:45 and 15:45, keep both). */
export function clockSpan(start: string, end: string): string {
  const a = clockTime(start.slice(-5))
  const b = clockTime(end.slice(-5))
  if (clockSetting() === "24h") return `${a}–${b}`
  return a.slice(-2) === b.slice(-2) ? `${a.slice(0, -2)}–${b}` : `${a}–${b}`
}

/** How late the plan finishes something, roughly: "30m", "3h", "2 days". */
export function lateBy(hours: number): string {
  if (hours >= 24) return `${Math.round(hours / 24)} day${Math.round(hours / 24) === 1 ? "" : "s"}`
  return dur(Math.max(15, Math.round((hours * 60) / 15) * 15))
}

/** A typed length in minutes: "5", "5m", "45 min", "1h30", "1h 30m", "1.5h", "1:30"; null when it isn't one. */
/** A length typed in plain language, in whole minutes (personal's reader, lib/lengths.ts). */
export function parseLength(text: string): number | null {
  const minutes = readLength(text)
  return minutes === null ? null : Math.round(minutes)
}

/** "12:34" or "1:02:03", for a ticking timer. */
export function hms(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const two = (n: number) => String(n).padStart(2, "0")
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`
}

/** "0:42", for time left or elapsed. */
export function span(minutes: number): string {
  const m = Math.max(0, Math.round(minutes))
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`
}

const PALETTE = ["#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6", "#f97316", "#6366f1"]

/** An area's color: its own, or a steady pick from the palette by name. */
export function areaColor(area: string | null | undefined, colors: Record<string, string | null>): string {
  if (!area) return "#94a3b8"
  const own = colors[area]
  if (own) return own
  let hash = 0
  for (const ch of area) hash = (hash * 31 + ch.charCodeAt(0)) | 0
  return PALETTE[Math.abs(hash) % PALETTE.length]
}

/** Hours in a rule's length text: `2h`, `1.5h`, `1h30m` or `90m`. */
export function hours(text: string): number {
  const match = /^(?:(\d+(?:\.\d+)?)h)?(?:(\d+)m)?$/.exec(text.trim())
  return match ? Number(match[1] ?? 0) + Number(match[2] ?? 0) / 60 : 0
}

/** A due date as personal's to-do list showed it: the date while it's a day or more off, a
 * countdown within the day ("in 3h 12m"), and how long ago once it has passed ("2h 5m over"), in the now red. */
export function dueLabel(due: string, nowMinute: number, today: string): { text: string; tone: "plain" | "soon" | "over" } {
  const left = toMin(due) - nowMinute
  if (left < 0) return { text: `${spanText(-left)} over`, tone: "over" }
  if (left < 1440) return { text: `in ${spanText(left)}`, tone: "soon" }
  return { text: when(due, today), tone: "plain" }
}

function spanText(minutes: number): string {
  if (minutes < 60) return `${minutes}m`
  if (minutes < 1440) return minutes % 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes / 60}h`
  const days = Math.floor(minutes / 1440)
  return `${days}d${Math.floor((minutes % 1440) / 60) ? ` ${Math.floor((minutes % 1440) / 60)}h` : ""}`
}

/** A task with whose it is: "Prep: CS Final", "Contribution A Revision: Psych Final Portfolio" (4 Dec, the user:
 * "everything should have the associated project/exam name with it"); a name already saying it is left as it is.
 * `of` is the project or exam (the server's ItemOut.of, commands/owners.py, which names calendar blocks the same way). */
export function named(title: string, of?: string | null): string {
  const name = of?.trim()
  return !name || says(title, name) ? title : `${title}: ${name}`
}

/** Whether a title has the name as words of its own, in any capitals (24 Dec, the audit: "Email Sam", a step of "AI",
 * was shown without it, "ai" being in "email"). The server's commands/owners.py `says`. */
function says(title: string, name: string): boolean {
  const literal = name.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")
  return new RegExp(`(?<![\\p{L}\\p{N}])${literal}(?![\\p{L}\\p{N}])`, "iu").test(title)
}

/** A time zone as its place: "America/New_York" is "New York". */
export function placeOf(zone: string): string {
  return (zone.split("/").pop() ?? zone).replace(/_/g, " ")
}

/** " (New York time)" after a time kept from a zone other than Friday's now, "" otherwise (19 Dec, the user: "the
 * insights popups seem to be wrong": Friday had moved to Vienna, and a lunch in New York at 12:30 is shown at 12:30,
 * where it was eaten, saying so, while the calendar draws its moment where you are). */
export function zoneNote(zone?: string | null): string {
  return zone ? ` (${placeOf(zone)} time)` : ""
}

/** Whether it's morning: a day of Friday's begins at 4am. */
export const isMorning = (hour: number) => hour >= 4 && hour < 12

/** "Good morning", "Good afternoon" or "Good evening", by the time ("2026-12-25T14:05"): the brief can be opened at any
 * hour. Before 4am it's still the evening before. */
export function greeting(local: string): string {
  const hour = Number(local.slice(11, 13))
  return isMorning(hour) ? "Good morning" : hour >= 12 && hour < 17 ? "Good afternoon" : "Good evening"
}
