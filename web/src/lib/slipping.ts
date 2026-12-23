// Work the plan puts after its due, or has no room for, that isn't called late: its due is soft, or it waits behind
// such work. Said one way on the Plan page and in What gives.

import type { Schemas } from "@/api/client"
import { lateBy, when } from "@/lib/format"

type Slipping = Schemas["LateItem"]

export function slippingSaid(items: Slipping[]): string {
  if (items.length === 1) return `${items[0].title} ${items[0].planned === false ? "isn't planned before it's due" : "is planned after it's due"}`
  const unplanned = items.filter((i) => i.planned === false).length
  return `${items.length} to-dos past their due${unplanned ? `, ${unplanned} not planned` : ""}`
}

/** One of them, under its title: when it's due, and how it stands. */
export const slippingLine = (i: Slipping, today: string): string =>
  `${i.due ? `due ${when(i.due, today)} · ` : ""}${i.planned === false ? "not planned" : `planned about ${lateBy(i.hours)} late`}${i.waits_for ? ` · waits for ${i.waits_for}` : ""}`
