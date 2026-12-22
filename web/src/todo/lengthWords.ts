// Whose length a to-do has, and where Friday's came from, under it in the details (22 Dec, the user: "the 'friday
// decides' button doesn't actually do anything", "even when it is predicting, its usually not correct"). The words
// only: how long Friday says it takes is the server's to work out (estimate/durations.py).

import type { Item, Schemas } from "@/api/client"
import { dur } from "@/lib/format"

const QUARTER = 15 // a length is whole quarter hours, rounded up

type Guess = Schemas["GuessOut"]
type Lengthy = Pick<Item, "duration_min" | "length_by" | "preset" | "estimate">

/** The line's sentences, the first said stronger; none for what has no one length (an event, a goal). */
export function lengthWords(item: Lengthy, guess: Guess | null | undefined): string[] {
  if (!item.length_by) return []
  if (item.length_by === "you") {
    if (!guess) return ["Your length."]
    return ["Your length.", guess.minutes === item.duration_min ? "Friday would say the same." : `Friday would say ${dur(guess.minutes)}.`]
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
