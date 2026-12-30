// When one of your devices was last heard from, in words (drawn 26 Dec): so the phone you lost can be told from the one in
// your hand. By Friday's clock here, as every time is.
import type { YourDevice } from "@/api/client"
import { nowMin } from "@/hooks/useClock"
import { clock, monthDay, weekdayLong } from "@/lib/format"
import { fromMin } from "@/lib/time"

const HOUR = 3600
const LISTENS = 90 // seconds: one that's open asks again at least that often

export function lastHeard({ ago_s }: YourDevice): string {
  if (ago_s === null) return "Not yet"
  if (ago_s < LISTENS) return "Just now"
  if (ago_s < HOUR) return `${Math.floor(ago_s / 60)} minutes ago`
  const now = nowMin()
  const at = fromMin(now - Math.round(ago_s / 60))
  const days = daysBetween(at, fromMin(now))
  if (days > 6) return monthDay(at.slice(0, 10), { long: true })
  return `${days ? weekdayLong(at.slice(0, 10)) : "Today"}, ${clock(at)}`
}

/** Its row's words: none until Friday has asked, once it opens. */
export function standing(device: YourDevice, reached: boolean | null): string {
  if (reached === null) return ""
  if (!reached) return "Waiting for the internet"
  if (device.ago_s === null) return "Not heard from yet"
  const heard = lastHeard(device).replace(/^(Just|Today)/, (word) => word.toLowerCase())
  return device.in_step && device.ago_s < HOUR ? `In step, ${heard}` : `Last heard from ${heard}`
}

const daysBetween = (a: string, b: string) => Math.round((Date.parse(b.slice(0, 10)) - Date.parse(a.slice(0, 10))) / 86_400_000)
