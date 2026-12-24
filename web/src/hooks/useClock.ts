// The Now bar and now line tick on the client (DESIGN §18.2). The clock follows the server's local time, which
// the calendar query reports, so a browser in another zone (or a test server's clock) still agrees with the plan.

import { useEffect, useMemo, useState } from "react"
import { isOffline } from "@/api/offline"
import { fromMin, toMin } from "@/lib/time"

let offsetMin = 0
const ticks = new Set<() => void>() // the clocks on the page

function browserMin(): number {
  const d = new Date()
  return Math.floor(d.getTime() / 60000) - d.getTimezoneOffset()
}

export function followServer(serverNow: string): void {
  // an answer kept from before says when it was kept (23 Dec, the audit: the now line went back two hours)
  if (isOffline()) return
  const offset = toMin(serverNow) - browserMin()
  if (offset === offsetMin) return
  offsetMin = offset
  for (const tick of ticks) tick() // at once (24 Dec: another zone's day stayed up to 15 seconds)
}

export function nowMin(): number {
  return browserMin() + offsetMin
}

export function useClock(): number {
  const [now, setNow] = useState(nowMin)
  useEffect(() => {
    const tick = () => setNow(nowMin())
    ticks.add(tick)
    const timer = setInterval(tick, 15_000)
    return () => (ticks.delete(tick), clearInterval(timer))
  }, [])
  return now
}

/** The calendar's date now, turning at midnight (15 Nov: "Split at midnight"): today's column, the now line, the
 * agenda's Today and the mini month's mark follow it. Planning still counts by your planning day (`useShell().today`),
 * which runs on to your day start. */
export function useDate(): string {
  return fromMin(useClock()).slice(0, 10)
}

/** Which sitting a timer is on: another one, or the same one started at another time, counts afresh. */
export const sittingOf = (t: { item_id?: number | null; started?: string | null } | null | undefined): string | null => (t ? `${t.item_id}|${t.started}` : null)

/** A running timer: `elapsed_s` is how long it had run `at`, when the page read or set it (hooks/queries.ts useStatus,
 * now/instant.ts). */
export type Counting = { item_id?: number | null; started?: string | null; elapsed_s?: number | null; at?: number }

/** Its seconds now. */
export const secondsOn = (t: Counting & { at: number }): number => (t.elapsed_s ?? 0) + (Date.now() - t.at) / 1000

/** Seconds on a running timer, ticking once a second, from when they were read: every place says the same, whenever it
 * came on screen (24 Dec, the audit: each counted from when it was opened, so a block's card said 0:15 beside the Now
 * bar's 0:40, and starting another alongside set the first back). Without that moment, from when it was first seen;
 * another sitting counts afresh (23 Dec, the audit: B, started the second A was, counted from A's beginning). */
export function useElapsed(timer: Counting | null | undefined): number {
  const [, tick] = useState(0)
  const seen = useMemo(() => Date.now(), [timer?.elapsed_s, sittingOf(timer)]) // eslint-disable-line react-hooks/exhaustive-deps
  const on = timer != null
  useEffect(() => {
    if (!on) return
    const id = setInterval(() => tick((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [on])
  return timer ? secondsOn({ ...timer, at: timer.at ?? seen }) : 0
}
