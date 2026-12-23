// What you'll do in an event's time: go, work through it, or skip it. As the calendar draws it once you've said, before
// Friday has planned on it: for real (now/instant.ts), or only tried in What if (whatif/store.ts).

import type { Schemas } from "@/api/client"

type Fixed = Schemas["PlanOut"]["fixed"][number]
export type Choice = "going" | "through" | "skip"

/** What an event is said to be when it doesn't take your time, and offers the three choices still: those you skipped or
 * work through, and those marked free in their calendar (16 Nov, a client's note: free events had none). */
export const CHOOSABLE = new Set(["skipped", "through", "free"])

/** Skipped, it's crossed out; worked through, dashed; going, as it was. An optional event (gym) is kept or let go by
 * the same choice, and no longer asks "Skip?" (23 Dec, the audit). */
export function asChosen(f: Fixed, choice: unknown): Fixed {
  const said = choice === "skip" ? "skipped" : choice === "through" ? "through" : null
  if (!said && f.left_out && !CHOOSABLE.has(f.left_out)) return f
  return { ...f, left_out: said, ...(f.optional ? { going: !said, gives_way_to: null } : {}) }
}

/** An optional event you say you're going to, or leave to Friday again. */
export const asKept = (f: Fixed, going: boolean): Fixed => (f.optional ? { ...f, going, gives_way_to: null } : f)
