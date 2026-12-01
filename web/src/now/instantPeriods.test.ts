// A tap in the Now bar shows at once whatever period Meals and Sleep are kept for (1 Dec). On 30 Nov the meals and
// sleep queries became one per period (["meals", 2] in the Now bar, ["meals", 4] in Insights), while the taps went
// on changing ["meals"] and ["sleep"], which matched none of them: Eating now, Done eating, Skip, the sleep taps and
// naps showed only when the server answered, and Start on Dinner timed it rather than logging the meal.
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { mealsKey, sleepKey } from "@/hooks/queries"
import { mealEnded, mealRoutine, mealSkipped, mealStarted, napEnded, napStarted, sleepMarked, timerStarted } from "./instant"

type Meals = Schemas["MealsOut"]
type Sleep = Schemas["SleepOut"]

const meals = (over: Partial<Meals> = {}): Meals =>
  ({ on: true, eating: null, next: "lunch", again: null, days: [], learned: [], changes: [], min_days: 4, ...over }) as unknown as Meals
const sleep = (over: Partial<Sleep> = {}): Sleep => ({ on: true, next: "up", napping: null, nights: [], ...over }) as unknown as Sleep

function cached(periods: number[]): QueryClient {
  const c = new QueryClient()
  for (const w of periods) {
    c.setQueryData(mealsKey(w), meals())
    c.setQueryData(sleepKey(w), sleep())
  }
  c.setQueryData(["status"], { timer: null, alongside: [] })
  c.setQueryData(["items", { status: "todo" }], [{ id: 7, title: "Dinner", preset: "Routine", series_id: 3 }])
  return c
}

const mealsAt = (c: QueryClient, w: number) => c.getQueryData<Meals>(mealsKey(w))
const sleepAt = (c: QueryClient, w: number) => c.getQueryData<Sleep>(sleepKey(w))

describe("each tap, on the Now bar's own period", () => {
  it("Eating now shows eating that meal", () => {
    const c = cached([2])
    mealStarted(c, { kind: "lunch" })
    expect(mealsAt(c, 2)?.eating?.kind).toBe("lunch")
    expect(mealsAt(c, 2)?.next).toBeNull()
  })
  it("Done eating ends it", () => {
    const c = cached([2])
    mealStarted(c, { kind: "lunch" })
    mealEnded(c)
    expect(mealsAt(c, 2)?.eating).toBeNull()
  })
  it("Skip takes the question away", () => {
    const c = cached([2])
    mealSkipped(c)
    expect(mealsAt(c, 2)?.next).toBeNull()
  })
  it("a sleep tap takes the row away", () => {
    const c = cached([2])
    sleepMarked(c)
    expect(sleepAt(c, 2)?.next).toBeNull()
  })
  it("a nap shows at once, and ends", () => {
    const c = cached([2])
    napStarted(c)
    expect(sleepAt(c, 2)?.napping).not.toBeNull()
    expect(sleepAt(c, 2)?.next).toBeNull()
    napEnded(c)
    expect(sleepAt(c, 2)?.napping).toBeNull()
  })
  it("Start on Dinner is dinner eaten, not a timer", () => {
    const c = cached([2])
    expect(mealRoutine(c, 7)).toBe("dinner")
    timerStarted(c, { id: 7 })
    expect(mealsAt(c, 2)?.eating?.kind).toBe("dinner")
    expect((c.getQueryData(["status"]) as { timer: unknown }).timer).toBeNull()
  })
})

describe("every period kept says the same", () => {
  it("a tap changes the Now bar's and Insights' periods alike", () => {
    const c = cached([2, 4, 12])
    mealStarted(c, { kind: "dinner" })
    napStarted(c)
    for (const w of [2, 4, 12]) {
      expect(mealsAt(c, w)?.eating?.kind).toBe("dinner")
      expect(sleepAt(c, w)?.napping).not.toBeNull()
    }
  })
  it("with only Insights' period kept, Dinner is still known as a meal", () => {
    const c = cached([4])
    expect(mealRoutine(c, 7)).toBe("dinner")
  })
  it("nothing kept yet: nothing is made up, and a meal's routine is just timed", () => {
    const c = cached([])
    mealStarted(c, { kind: "lunch" })
    napStarted(c)
    expect(mealsAt(c, 2)).toBeUndefined()
    expect(sleepAt(c, 2)).toBeUndefined()
    expect(mealRoutine(c, 7)).toBeNull()
  })
  it("meals off in every period: Dinner is timed like anything else", () => {
    const c = cached([2, 4])
    c.setQueriesData<Meals>({ queryKey: ["meals"] }, (m) => m && { ...m, on: false })
    expect(mealRoutine(c, 7)).toBeNull()
  })
})

// Random taps over random periods kept: every period ends as a simple model of the taps says (seeded, so a failure
// repeats).
describe("random taps", () => {
  function rng(seed: number) {
    let s = seed >>> 0
    return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32)
  }
  it("200 sequences agree with the model", () => {
    for (let seed = 1; seed <= 200; seed++) {
      const r = rng(seed)
      const periods = [2, 4, 12].filter(() => r() < 0.6)
      const c = cached(periods)
      const model = { eating: null as string | null, next: "lunch" as string | null, napping: false, sleepNext: "up" as string | null }
      for (let n = 0; n < 12; n++) {
        const tap = Math.floor(r() * 6)
        if (tap === 0) {
          const kind = ["breakfast", "lunch", "dinner"][Math.floor(r() * 3)]
          mealStarted(c, { kind })
          model.eating = kind
          model.next = null
        } else if (tap === 1) {
          mealEnded(c)
          model.eating = null
          model.next = null
        } else if (tap === 2) {
          mealSkipped(c)
          model.next = null
        } else if (tap === 3) {
          sleepMarked(c)
          model.sleepNext = null
        } else if (tap === 4) {
          napStarted(c)
          model.napping = true
          model.sleepNext = null
        } else {
          napEnded(c)
          model.napping = false
        }
      }
      for (const w of periods) {
        const m = mealsAt(c, w)
        const s = sleepAt(c, w)
        expect({ seed, w, eating: m?.eating?.kind ?? null, next: m?.next ?? null, napping: !!s?.napping, sleepNext: s?.next ?? null }).toEqual({
          seed, w, eating: model.eating, next: model.next, napping: model.napping, sleepNext: model.sleepNext,
        })
      }
    }
  })
})

// The way it came back: anything reading or changing the cache by the bare key. Only a prefix query
// (getQueriesData / setQueriesData / invalidate) may use ["meals"] or ["sleep"] alone.
describe("no bare meals or sleep key", () => {
  function files(dir: string): string[] {
    return readdirSync(dir).flatMap((f) => {
      const p = join(dir, f)
      if (statSync(p).isDirectory()) return files(p)
      return /\.(ts|tsx)$/.test(f) && !/\.test\.(ts|tsx)$/.test(f) ? [p] : []
    })
  }
  it("no source reads or sets one exactly", () => {
    const bare = /(getQueryData|setQueryData|getQueryState|removeQueries|fetchQuery|ensureQueryData)\s*(<[^>]*>)?\(\s*\[\s*"(meals|sleep)"\s*\]/
    const found = files(join(__dirname, "..")).filter((f) => bare.test(readFileSync(f, "utf8")))
    expect(found).toEqual([])
  })
})
