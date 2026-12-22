// An event's alert (21 Dec, approved: UI/goals-4-2/notifications.html): minutes before it starts, none at all is
// null. An all-day one starts at its midnight, so its alert is a day and a time ("The day before at 9am").
import { clockTime } from "@/lib/time"

const DAY = 24 * 60

/** A new event's alert: 10 minutes before; an all-day one, the day before at 9am. */
export function firstAlert(allDay: boolean): number {
  return allDay ? 15 * 60 : 10
}

/** "10 minutes before", "1 hour 30 minutes before", "The day before at 9am", "None". */
export function sayAlert(minutes: number | null, allDay: boolean): string {
  if (minutes === null) return "None"
  if (allDay) {
    const days = Math.ceil(minutes / DAY)
    const at = days * DAY - minutes
    const time = clockTime(`${String(Math.floor(at / 60)).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`)
    const before = days === 0 ? "On the day" : days === 1 ? "The day before" : days === 7 ? "1 week before" : `${days} days before`
    return `${before} at ${time}`
  }
  if (minutes === 0) return "At its start"
  if (minutes % (7 * DAY) === 0) return `${count(minutes / (7 * DAY), "week")} before`
  if (minutes % DAY === 0) return `${count(minutes / DAY, "day")} before`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return `${[hours ? count(hours, "hour") : "", rest ? count(rest, "minute") : ""].filter(Boolean).join(" ")} before`
}

function count(n: number, unit: string): string {
  return `${n} ${unit}${n === 1 ? "" : "s"}`
}

export type AlertChoice = { value: string; label: string }

/** The row's quick choices, then Other…: values are minutes ("none" for none, "other" for the rest). */
export function alertQuick(allDay: boolean): AlertChoice[] {
  const quick = allDay
    ? [{ value: "none", label: "None" }, { value: "900", label: "Day before, 9am" }]
    : [{ value: "none", label: "None" }, { value: "0", label: "At start" }, { value: "10", label: "10 min before" }]
  return [...quick, { value: "other", label: "Other…" }]
}

const OTHER = [5, 15, 30, 60, 120, DAY, 2 * DAY, 7 * DAY]
const OTHER_ALL_DAY = [2 * DAY + 15 * 60 - DAY, 3 * DAY + 15 * 60 - DAY, 7 * DAY + 15 * 60 - DAY] // at 9am

/** Other…'s list: the usual ones, and the one it has if a calendar gave it another. */
export function otherAlerts(current: number | null, allDay: boolean): AlertChoice[] {
  const usual = allDay ? OTHER_ALL_DAY : OTHER
  const all = current === null || usual.includes(current) || isQuick(current, allDay) ? usual : [...usual, current].sort((a, b) => a - b)
  return all.map((m) => ({ value: String(m), label: sayAlert(m, allDay) }))
}

/** Whether it's one of the row's quick choices (else the row shows Other… and its list). */
export function isQuick(minutes: number | null, allDay: boolean): boolean {
  return alertQuick(allDay).some((c) => c.value === (minutes === null ? "none" : String(minutes)))
}
