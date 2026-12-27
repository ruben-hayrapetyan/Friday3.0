// What's left of a to-do as the page counts it between answers, the sitting under way in it. Yours counts down from what
// you typed.
//
// A length of Friday's is never counted down to nothing (24 Dec, change 7): past the guess the page said "none left"
// while the plan had more of it ahead. The server says what will be left as the time goes (`left_after`,
// planner/progress.py), and it's read here, for every place that says it.

const QUARTER = 15
export const quarters = (minutes: number) => Math.floor(minutes / QUARTER + 0.5) * QUARTER

type Counted = {
  done_min: number
  remaining_min?: number | null
  duration_min?: number | null
  timed_min?: number
  share?: number | null
  length_range?: number[] | null
  left_after?: number[] | null
}
type Whose = { length_by?: string | null; amount?: string; status?: string; background?: boolean }

/** Whether how long it takes is Friday's to say, so what's done moves it (planner/progress.py `fridays`). */
export const fridays = (item: Whose): boolean => item.length_by === "friday" && (item.amount ?? "fixed") === "fixed" && (item.status ?? "todo") === "todo" && !item.background

/** What will be left after `running` minutes of this sitting, to the minute, as the server said; before it has, as many
 * fewer as it ran, down to a quarter hour. */
function leftAfter(item: Counted, running: number): number {
  const said = item.left_after
  if (!said?.length) return Math.max(QUARTER, (item.remaining_min ?? 0) - running)
  const at = Math.min(running / QUARTER, said.length - 1)
  const from = said[Math.floor(at)]
  return from + (said[Math.ceil(at)] - from) * (at - Math.floor(at))
}

/** The item with `running` minutes more done, and as much less left as that makes. */
export function underWay<T extends Counted & Whose>(item: T, running: number): T {
  if (!running) return item
  const done_min = item.done_min + running
  const timed = item.timed_min === undefined ? {} : { timed_min: item.timed_min + running }
  if (item.remaining_min == null) return { ...item, ...timed, done_min }
  if (!fridays(item)) {
    const remaining_min = Math.max(0, item.remaining_min - running)
    return { ...item, ...timed, done_min, remaining_min, ...(item.share == null ? {} : { share: Math.min(1, done_min / Math.max(1, done_min + remaining_min)) }) }
  }
  if (item.share != null && item.share >= 1) return { ...item, ...timed, done_min } // all of it, you said
  const left = leftAfter(item, running)
  const remaining_min = quarters(left)
  const duration_min = quarters(done_min + remaining_min)
  const first = item.left_after?.[0] ?? item.remaining_min
  return {
    ...item,
    ...timed,
    done_min,
    remaining_min,
    duration_min,
    ...(item.length_range ? { length_range: [Math.min(item.length_range[0], duration_min), Math.max(item.length_range[1], duration_min)] } : {}),
    // half done with 2 hours left, and an hour left now: three quarters
    ...(item.share == null || !first ? {} : { share: Math.min(1, Math.max(item.share, 1 - ((1 - item.share) * left) / first)) }),
  }
}
