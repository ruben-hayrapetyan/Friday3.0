// The sitting under way, counted wherever a to-do's done and left are said (24 Dec, the audit: with 40 minutes on the
// timer the Now bar said "1h left", and its details beside it "1h 40m left · 20m done"). To show only: what's saved, and
// what a change starts from, is without it.

import { useStatus } from "@/hooks/queries"
import { useElapsed } from "@/hooks/useClock"

export { underWay } from "@/lib/whatsLeft"

/** Whole minutes of this item's sitting so far, its timer on top or alongside another, ticking; 0 when it isn't timed. */
export function useRunningMin(itemId: number | null | undefined): number {
  const status = useStatus().data
  const timer = itemId == null ? undefined : [status?.timer, ...(status?.alongside ?? [])].find((t) => t?.item_id === itemId)
  const seconds = useElapsed(timer)
  return timer ? Math.floor(seconds / 60) : 0
}
