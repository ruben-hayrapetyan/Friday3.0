// What a tried change (What if) made of a thing on the calendar, and what a press on it does: the same in the hours, on
// the whole-day bars and in the month (24 Dec, the audit: a deleted holiday, or any event deleted in the month, looked
// as before, and its card offered Delete again).

import type { Item } from "@/api/client"
import { draftOf } from "@/shell/EventPane"
import { useShell } from "@/shell/ShellContext"
import { type TrialPlan, whatIf } from "@/whatif/store"
import { asBlock, type TriedLook } from "./Pieces"

export function useTried(plan: TrialPlan | undefined) {
  const { select, setEvent } = useShell()
  const tried = plan?.tried
  const lookOf = (id: number): TriedLook | undefined =>
    !tried ? undefined : tried.gone.has(id) ? "gone" : tried.made.has(id) ? "made" : tried.changed.has(id) ? "changed" : undefined
  const bringBack = (id: number) => {
    const at = tried?.goneBy.get(id)
    if (at !== undefined) whatIf.remove(at)
  }
  /** An event pressed: one deleted comes back, one being tried opens in the drawer to change it, any other its card, as
   * time kept free has. */
  const openEvent = (f: Item & { start: string; end: string }) => {
    if (lookOf(f.id) === "gone") return bringBack(f.id)
    if (tried && whatIf.madeBy(f.id) !== null && f.event_kind !== "shove") return (select(null), setEvent(draftOf(f)))
    select(asBlock(f))
  }
  return { tried, lookOf, bringBack, openEvent }
}
