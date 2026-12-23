// Time you worked on a task without the timer (3 Nov: `log` had no button): which day, from when to when.

import { spanOn } from "@/lib/ampm"
import { dayLabel } from "@/lib/format"
import { addDays } from "@/lib/time"

/** Today and the six days before it, newest first, said the way you'd say them. */
export function recentDays(today: string): { value: string; label: string }[] {
  return Array.from({ length: 7 }, (_, n) => {
    const day = addDays(today, -n)
    return { value: day, label: n === 0 ? "Today" : n === 1 ? "Yesterday" : dayLabel(day) }
  })
}

/** The hour before `now` ("HH:MM"), on the quarter hour: a guess at a sitting just ended, to put right. */
export function lastHour(now: string): { from: string; to: string } {
  const [h, m] = now.split(":").map(Number)
  const end = Math.floor((h * 60 + m) / 15) * 15
  const start = (end - 60 + 1440) % 1440
  const hhmm = (t: number) => `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`
  return { from: hhmm(start), to: hhmm(end) }
}

/** The span worked on `day` from `from` to `to` ("HH:MM"). A start before your day start (minutes after midnight) is in
 * the night at that day's end, on the next date, as Friday counts days (23 Dec, the audit: at 1:35am, "Today, 12:30am to
 * 1:30am" was logged 24 hours early); unless that's still to come at `now`, when it's the night just gone. */
export function workedSpan(day: string, from: string, to: string, now: string, dayStart: number): { start: string; end: string } {
  const [h, m] = from.split(":").map(Number)
  const night = h * 60 + m < dayStart ? spanOn(addDays(day, 1), from, to) : null
  return night && night.start <= now ? night : spanOn(day, from, to)
}
