// Whose length a to-do has, and where Friday's came from, under it in the details (22 Dec, the user: "the 'friday
// decides' button doesn't actually do anything", "even when it is predicting, its usually not correct"). The words
// only: how long Friday says it takes is the server's to work out (estimate/durations.py).

import type { Item, Schemas } from "@/api/client"
import { dur } from "@/lib/format"
import { fridays } from "@/lib/whatsLeft"

const QUARTER = 15 // a length is whole quarter hours, rounded up

type Guess = Schemas["GuessOut"]
type Lengthy = Pick<Item, "duration_min" | "length_by" | "preset" | "estimate"> & Partial<Pick<Item, "guess_min" | "length_range" | "done_min" | "timed_min" | "share">>
type Detail = {
  method?: string
  like?: number
  range?: [number, number]
  range_min?: [number, number]
  kind_min?: number
  size?: Record<string, number>
  over?: number
  timed?: number
}

/** The line's sentences, the first said stronger; none for what has no one length (an event, a goal). */
export function lengthWords(item: Lengthy, guess: Guess | null | undefined): string[] {
  if (!item.length_by) return []
  if (item.length_by === "you") {
    if (!guess) return ["Your length."]
    const range = (guess.detail as Detail).range
    if (range) return ["Your length.", `Friday would say ${between(range, guess.minutes)}.`]
    return ["Your length.", guess.minutes === item.duration_min ? "Friday would say the same." : `Friday would say ${dur(guess.minutes)}.`]
  }
  if (item.length_range && item.duration_min != null) {
    const said = `${between(item.length_range as [number, number], item.duration_min)}:`
    const now = guess && guess.minutes !== (item.guess_min ?? item.duration_min) ? [`It would say ${dur(guess.minutes)} now.`] : []
    return [said.charAt(0).toUpperCase() + said.slice(1), `${reason(item.estimate as Detail, item.preset, item.duration_min, item.length_range)}.`, ...soFar(item), ...now]
  }
  const why = readFrom(item.estimate, item.preset, item.duration_min)
  const said = why ? [why.startsWith("from") ? "Friday’s guess," : "Friday’s guess:", why] : ["Friday’s guess."]
  return guess && guess.minutes !== item.duration_min ? [...said, `It would say ${dur(guess.minutes)} now.`] : said
}

/** What Friday's length was read from; null for one made before 22 Dec, which kept other numbers. A length away from
 * what those like it took says what else is in it (the review: "1h 30m", "from one like it: 30m"). */
function readFrom(from: Item["estimate"], preset: string | null | undefined, minutes: number | null | undefined): string | null {
  const { method, like, range_min, kind_min } = (from ?? {}) as { method?: string; like?: number; range_min?: [number, number]; kind_min?: number }
  if (method === "similar" && like && range_min) {
    const [least, most] = range_min
    const those = `from ${like === 1 ? "one" : like >= 5 ? `the ${like} most` : like} like it`
    const took = like === 1 ? dur(most) : least === most ? `${dur(most)} each` : `${dur(least)} to ${dur(most)}`
    if (minutes == null || (minutes >= least && minutes < most + QUARTER)) return `${those}: ${took}.`
    return `${those} (${took}) and ${preset ? `${aKind(preset)}’s` : "the"} usual ${kind_min ? dur(kind_min) : "length"}.`
  }
  const tail = "If you know better, pick a length."
  if (method === "kind" && preset) return `nothing like it yet, so what ${aKind(preset)} usually takes you. ${tail}`
  if (method === "usual") return `nothing like it yet, so ${preset ? `${aKind(preset)}’s` : "the"} usual length. ${tail}`
  return null
}

/** "an Assignment", "a Reading"; Exam prep is not one thing. */
function aKind(preset: string): string {
  if (/ prep$/i.test(preset)) return preset
  return `${/^[aeiou]/i.test(preset) ? "an" : "a"} ${preset}`
}

// ---- how sure it is, and why (24 Dec, change 7), from what the server says it knew (estimate/durations.py `Guess`) ----

/** "3h to 5h 15m, most likely 4h"; the one length when there's no telling them apart. */
const between = ([low, high]: number[], minutes: number): string => (low === high ? dur(minutes) : `${dur(low)} to ${dur(high)}, most likely ${dur(minutes)}`)

/** Why, as true as the numbers: what it started from, and what of yours moved it. */
function reason(from: Detail | null | undefined, preset: string | null | undefined, minutes: number, [low, high]: number[]): string {
  const { method, like = 0, range_min, kind_min, size, over, timed } = from ?? {}
  if (size) {
    const parts = Object.entries(size).map(([unit, n]) => `${n.toLocaleString("en-US")} ${n === 1 ? unit.replace(/s$/, "") : unit}`)
    const much = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0]
    const those = like === 1 ? "the one like it" : like >= 5 ? `the ${like} most like it` : `the ${like} like it`
    if (like && over) return `${much}, and ${those} you timed took ${sayRatio(over)}`
    if (like) return `${much}, and what ${those} took you`
    if (timed) return `${much}, and how long the ${timed === 1 ? "one to-do" : `${timed} to-dos`} you’ve timed took`
    return `${much}, at most people’s pace`
  }
  const usual = preset ? `${aKind(preset)}’s usual` : "the usual"
  if (method === "similar" && like && range_min) {
    const [least, most] = range_min
    const took = like === 1 ? dur(most) : least === most ? `${dur(most)} each` : `${dur(least)} to ${dur(most)}`
    const away = kind_min && (minutes < least || minutes >= most + QUARTER) ? `, and ${usual} is ${dur(kind_min)}` : ""
    return `${like === 1 ? "one" : like >= 5 ? `the ${like} most` : like} like it took you ${took}${away}`
  }
  if (method === "kind" && preset) return `nothing like it yet, so what ${aKind(preset)} usually takes you`
  return `nothing like it yet, so ${usual} length${high >= 3 * low ? ", and not sure" : ""}`
}

/** Under way, the time so far and what you said is done are in the range. */
function soFar({ done_min, timed_min, share }: Lengthy): string[] {
  if (!done_min) return []
  const said = share == null ? null : `${share === 0.5 ? "half" : `${Math.round(share * 100)}%`} done`
  if (timed_min) return [`That counts the ${dur(timed_min)} timed so far${said ? `, and ${said}` : ""}.`]
  return said ? [`That counts ${said}.`] : []
}

/** How a length went against the usual one: 1.33, "a third longer than usual". */
export function sayRatio(ratio: number): string {
  if (ratio >= 0.93 && ratio < 1.08) return "about as long as usual"
  if (ratio > 1) {
    if (ratio < 1.18) return "a little longer than usual"
    if (ratio < 1.29) return "a quarter longer than usual"
    if (ratio < 1.42) return "a third longer than usual"
    if (ratio < 1.59) return "half as long again as usual"
    if (ratio < 1.84) return "two thirds longer than usual"
    return ratio < 2.25 ? "twice as long as usual" : `${Math.round(ratio * 10) / 10} times as long as usual`
  }
  if (ratio > 0.8) return "a little less than usual"
  if (ratio > 0.71) return "a quarter less than usual"
  if (ratio > 0.59) return "a third less than usual"
  return ratio > 0.4 ? "half as long as usual" : "a fraction of the usual"
}

/** What the track draws: the range Friday gives it, and the length as its mark. None where it gives no range. */
export function lengthRange(item: Pick<Item, "duration_min" | "length_by" | "length_range">, guess: Guess | null | undefined): { low: number; mark: number; high: number } | null {
  const range = item.length_by === "friday" ? item.length_range : item.length_by === "you" ? (guess?.detail as Detail | undefined)?.range : null
  return range && item.duration_min != null ? { low: range[0], mark: item.duration_min, high: range[1] } : null
}

/** The add box's length: yours, or what Friday would give it and how sure ("~3h: 2h to 4h"), as you type. */
export function lengthChip(yours: number | null | undefined, guess: Guess | null | undefined): string {
  if (yours) return `${dur(yours)}, yours`
  if (!guess) return "Length: Friday guesses"
  const [low, high] = (guess.detail as Detail).range ?? [0, 0]
  return `~${dur(guess.minutes)}${low < high ? `: ${dur(low)} to ${dur(high)}` : ""}`
}

type Under = Pick<Item, "status" | "amount" | "done_min" | "remaining_min" | "estimate"> & Partial<Pick<Item, "length_by" | "timed_min" | "share" | "background">>

/** How far along it is: over its bar, what you said is done and what's timed; under it, what that leaves. None where
 * there's only an amount to count down, as before: a length of yours with nothing said, or nothing done yet. */
export function howFar(item: Under): { done: string; timed: string | null; left: string } | null {
  const its = fridays(item)
  const { share = null, timed_min = 0, remaining_min } = item
  if (item.status !== "todo" || remaining_min == null || !item.done_min) return null
  if (share == null && !(its && timed_min)) return null
  const half = share != null && Math.round(share * 20) === 10
  const said = share == null ? "you haven’t said" : half ? "half" : share >= 1 ? "all of it" : `${Math.round(share * 100)}%`
  const left = `${its ? "about " : ""}${dur(remaining_min)} left`
  const from = share == null && ["similar", "kind"].includes((item.estimate as Detail | null)?.method ?? "") ? ", from how long these take you" : ""
  return {
    done: `Done so far: ${said}`,
    timed: timed_min ? `${dur(timed_min)} timed` : null,
    left: !remaining_min ? "None left." : half ? `You’re halfway: ${left}.` : `${left.charAt(0).toUpperCase()}${left.slice(1)}${from}.`,
  }
}
