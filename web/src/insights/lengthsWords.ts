// What Insights says of lengths read from what you timed: in use from the first one, until you switch it off (22 Dec;
// five were needed before, and a yes in the Inbox). Only what's timed on a break doesn't count (23 Nov, "Count every
// day"), and it says so (22 Nov: a tester with 14 timed was told Friday needed a few more).

export interface LengthsSoFar {
  have?: number
  need?: number
  aside?: number
}

/** The server's: whether they're used, and how many were timed; none with nothing timed. */
export type LengthsLearned = { in_use: boolean; n: number } | null | undefined

const things = (n: number) => `${n} finished ${n === 1 ? "thing" : "things"}`
const aside = (n: number) => (n ? ` ${n} timed on a break ${n === 1 ? "doesn't" : "don't"} count.` : "")

/** Insights' "So far" row. */
export function soFarWords(learned: LengthsLearned, { aside: off = 0 }: LengthsSoFar): string {
  if (!learned) return `Nothing timed yet. Use Start on a task to time it.${aside(off)}`
  return learned.in_use ? `In use from ${things(learned.n)} you timed` : `Off: ${things(learned.n)} timed, not used`
}

/** Under the switch: what a new length comes from. */
export function switchWords(on: boolean, learned: LengthsLearned): string {
  if (!on) return "Off: each kind’s usual length."
  if (!learned) return "Each kind’s usual length until you've timed something."
  return `From the ${things(learned.n)} you timed, those most like it first.`
}

/** Of what you finished, how many have a time of their own to set against the estimate. */
export function timedWords(timed: number, done: number): string {
  if (done === 1) return `The one finished thing was ${timed ? "timed" : "checked off without a time"}.`
  if (timed >= done) return `All ${things(done)} were timed.`
  if (!timed) return `None of the ${things(done)} were timed; they were checked off without a time.`
  return `${timed} of ${things(done)} were timed; the ${done - timed === 1 ? "other was" : "rest were"} checked off without a time.`
}
