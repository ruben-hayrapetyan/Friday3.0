// Insights → Learned: how far each learner has got.
import { screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { friday, openFriday } from "@/test/friday"
import { stub } from "@/test/stub"

type Meals = Schemas["MealsOut"]

/** The Meals row's words with the server's answer said otherwise. */
async function mealsRow(change: object): Promise<string> {
  const now = await friday.q<Meals>("meals", { weeks: "2" })
  const meals = stub("meals", () => ({ ...now, on: true, min_days: 4, ...change }))
  try {
    await openFriday("/insights?tab=trends")
    await screen.findByText("So far")
    return (await screen.findByText("Meals", { selector: ".fr-row span" })).closest(".fr-row")!.textContent as string
  } finally {
    meals.restore()
  }
}
const known = (kind: string, usual_start: string | null, more = {}) => ({ kind, group: "weekdays", days: 5, usual_start, usual_min: usual_start ? 30 : null, start_spread_min: null, skip_share: 0, ...more })

// 24 Dec, the audit: "5 of 4 days of the same meal recorded", a full meter and nothing learned: a break's lunches were
// counted, and breakfasts only ever skipped were learned but never said
describe("how far Friday is from learning your meals", () => {
  const listed = ["19", "20", "21", "22", "23"].map((d) => ({ date: `2026-10-${d}`, meals: [{ id: 1, kind: "lunch" }] }))
  it("is the days the server counts, not all those listed (a break's)", async () => {
    expect(await mealsRow({ days: listed, learned: [], known: [], known_days: 0 })).toBe("Meals0 of 4 days of the same meal recordedOpen")
  })
  it("is what's learned from the eight weeks, whatever the last two hold", async () => {
    expect(await mealsRow({ days: [], learned: [], known: [known("lunch", "12:30")], known_days: 5 })).toBe("MealsLunch about 12:30pm, 30mOpen")
  })
  it("a meal you only skip is learned: said so", async () => {
    expect(await mealsRow({ days: [], learned: [], known: [known("breakfast", null, { skip_share: 1 }), known("dinner", "18:00", { group: "weekends" })], known_days: 5 })).toBe("MealsBreakfast usually skipped · Dinner about 6pm, 30m at weekendsOpen")
  })
})
