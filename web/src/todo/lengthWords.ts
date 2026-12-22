// Whose length a to-do has, and where Friday's came from, under it in the details (22 Dec, the user: "the 'friday
// decides' button doesn't actually do anything", "even when it is predicting, its usually not correct"). The words
// only: how long Friday says it takes is the server's to work out (estimate/durations.py).

import type { Item, Schemas } from "@/api/client"
import { dur } from "@/lib/format"

type Guess = Schemas["GuessOut"]
type Lengthy = Pick<Item, "duration_min" | "length_by" | "preset" | "estimate">

/** The line's sentences, the first said stronger; none for what has no one length (an event, a goal). */
export function lengthWords(item: Lengthy, guess: Guess | null | undefined): string[] {
  if (!item.length_by) return []
  if (item.length_by === "you") {
    if (!guess) return ["Your length."]
    return ["Your length.", guess.minutes === item.duration_min ? "Friday would say the same." : `Friday would say ${dur(guess.minutes)}.`]
  }
  const why = readFrom(item.estimate, item.preset)
  const said = why ? [why.startsWith("from") ? "Friday’s guess," : "Friday’s guess:", why] : ["Friday’s guess."]
  return guess && guess.minutes !== item.duration_min ? [...said, `It would say ${dur(guess.minutes)} now.`] : said
}

/** What Friday's length was read from; null for one made before 22 Dec, which kept other numbers. */
function readFrom(from: Item["estimate"], preset: string | null | undefined): string | null {
  const { method, like, range_min } = (from ?? {}) as { method?: string; like?: number; range_min?: [number, number] }
  if (method === "similar" && like && range_min) {
    const [least, most] = range_min
    if (like === 1) return `from one like it: ${dur(most)}.`
    return `from ${like >= 5 ? `your last ${like}` : like} like it: ${least === most ? `${dur(most)} each` : `${dur(least)} to ${dur(most)}`}.`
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
