// The calendar while its days are read (24 Dec, the user's answer: it was an empty box, then everything at once): the
// dates and hours at once, in the calendar they'll be in, with quiet shapes breathing where things will be. Words only
// when it takes over a second. Still, for someone who asked for less motion (friday.css .fr-soon).

import { useEffect, useMemo, useState } from "react"
import type { Schemas } from "@/api/client"
import { useSettings } from "@/hooks/queries"
import { dayStartMin, minutesOf } from "@/lib/dayStart"
import type { Axis } from "@/lib/time"
import { aboveDock } from "@/now/dockRoom"
import { PX } from "./Pieces"

type Night = { bedtime: string; wake: string; margin_min?: number }

const SLOWLY_MS = 1000
let last: Axis | null = null

/** The hours a calendar just drawn, kept for the next one read: turning to another week, they stay where they are. */
export function drew(axis: Axis): void {
  last = axis
}

/** The hours before any have been drawn: from when you get up to when you go to bed, as the calendar's are. */
function usual(sleep: Record<string, Night> | undefined): Axis {
  const nights = Object.values(sleep ?? {})
  if (!nights.length) return { startMin: 8 * 60, endMin: 1440 }
  const bed = (n: Night) => {
    const at = minutesOf(n.bedtime)
    return at < dayStartMin() || at < minutesOf(n.wake) ? 1440 : at + (n.margin_min ?? 0) // after midnight, or that evening
  }
  return { startMin: Math.min(...nights.map((n) => minutesOf(n.wake))), endMin: Math.min(1440, Math.max(...nights.map(bed))) }
}

/** Days still on their way, as the calendar takes them: its hours, and nothing on them. */
export function useBlankDays(): { calendar: Schemas["CalendarOut"]; plan: Schemas["PlanOut"] } {
  const sleep = (useSettings().data as { sleep?: Record<string, Night> } | undefined)?.sleep
  return useMemo(() => {
    const axis = last ?? usual(sleep)
    return {
      calendar: { now: "", today: "", axis_start_min: axis.startMin, axis_end_min: axis.endMin, days: [], dues: [] },
      plan: { plan_id: null, blocks: [], fixed: [], sessions: [], day_hours: {} } as unknown as Schemas["PlanOut"],
    }
  }, [sleep])
}

const SHAPES = [
  [66, 75],
  [215, 52],
  [350, 96],
]

/** Where things will be, on one day of the hours: three, a little apart from the next day's. */
export function SoonInHours({ column }: { column: number }) {
  return SHAPES.map(([top, height], k) => (
    <span key={k} aria-hidden className="fr-soon" style={{ position: "absolute", left: 5, right: 5, top: (top + ((column * 37 + k * 11) % 40)) * PX, height: (height - ((column * 13) % 18)) * PX, animationDelay: `${column * 90}ms` }} />
  ))
}

/** The same in a day's square of the month: lines, as its things are. */
export function SoonInDay({ column }: { column: number }) {
  return [82, 64].map((width, k) => <span key={k} aria-hidden className="fr-soon" style={{ height: 18, width: `${width - ((column * 13) % 22)}%`, animationDelay: `${column * 90}ms` }} />)
}

/** "Reading your week…", over the foot of the calendar's box, once it has taken a second. */
export function Reading({ what }: { what: "day" | "days" | "week" | "month" }) {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOWLY_MS)
    return () => clearTimeout(timer)
  }, [])
  return (
    <div role="status" className="fr-reading">
      {slow && <span className="fr-float" style={{ marginBottom: aboveDock(14) }}>Reading your {what}…</span>}
    </div>
  )
}
