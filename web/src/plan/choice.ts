// What you'll do in an event's time: go, work through it, or skip it. As the calendar draws it once you've said, before
// Friday has planned on it: for real (now/instant.ts), or only tried in What if (whatif/store.ts).

import type { Schemas } from "@/api/client"
import { wholeDay } from "@/lib/holds"

type Fixed = Schemas["PlanOut"]["fixed"][number]
export type Choice = "going" | "through" | "skip"

/** What an event is said to be when it doesn't take your time, and offers the three choices still: those you skipped or
 * work through, and those marked free in their calendar (16 Nov, a client's note: free events had none). */
export const CHOOSABLE = new Set(["skipped", "through", "free"])

/** Whether its card asks what you'll do in its time: not of one hidden or filtered, nor of a whole-day one (a birthday),
 * unless it keeps its day from work (24 Dec, the audit: "Work keeps off its time", which it doesn't), or did till you
 * skipped it (24 Dec, the user's answer: skipped, its card had no way back). */
export const asks = (e: Pick<Fixed, "left_out" | "start" | "end" | "blocks_time">): boolean =>
  (!e.left_out || CHOOSABLE.has(e.left_out)) && (!wholeDay(e) || !!e.blocks_time || e.left_out === "skipped")

/** Skipped, it's crossed out; worked through, dashed; going, as it was. An optional event (gym) is kept or let go by
 * the same choice, and no longer asks "Skip?" (23 Dec, the audit). */
export function asChosen(f: Fixed, choice: unknown): Fixed {
  const said = choice === "skip" ? "skipped" : choice === "through" ? "through" : null
  if (!said && f.left_out && !CHOOSABLE.has(f.left_out)) return f
  const optional = f.optional ? { going: !said, gives_way_to: null } : {}
  if (!wholeDay(f)) return { ...f, left_out: said, ...optional }
  // a whole day keeps its day from work or not, and is crossed out when skipped (commands/fields.py event_facts)
  return asks(f) ? { ...f, blocks_time: !said, left_out: choice === "skip" ? "skipped" : null, ...optional } : f
}

/** An optional event you say you're going to, or leave to Friday again. */
export const asKept = (f: Fixed, going: boolean): Fixed => (f.optional ? { ...f, going, gives_way_to: null } : f)
