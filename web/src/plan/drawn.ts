// What's drawn of your work on a day, the same in the week's columns, the day's panel and the month (23 Dec, the audit:
// each had its own rule, so the panel and the month listed a deleted to-do's block as planned beside a week that had
// left it out). The past as it went: a block you timed over gives way to what you timed, and a deleted or skipped
// to-do's is gone; a meal you ate (Insights → Meals) stands in its routine's place (pastMeals.ts). A break day has a
// list, not times (breaks/BreakDay.tsx): only what you timed or ate on it is drawn.

import type { Block, Schemas } from "@/api/client"
import { useMeals } from "@/hooks/queries"
import { useClock } from "@/hooks/useClock"
import { eatenRoutines, type PastMeal, pastMeals } from "./pastMeals"

type Plan = Pick<Schemas["PlanOut"], "blocks" | "sessions">
type Breaks = { has: (date: string) => boolean }

export interface Drawn {
  blocks: Block[] // planned, done or missed
  sessions: Block[] // what you timed, when you did it
  meals: PastMeal[]
}

export function drawnOf(plan: Plan, meals: PastMeal[], breaks: Breaks): Drawn {
  const eaten = eatenRoutines(meals)
  return {
    blocks: plan.blocks.filter((b) => b.state !== "timed" && b.state !== "gone" && !eaten.has(b.item_id) && !breaks.has(b.start.slice(0, 10))),
    sessions: (plan.sessions ?? []).filter((s) => !eaten.has(s.item_id)),
    meals,
  }
}

const NOTHING: Plan = { blocks: [], sessions: [] }

export function useDrawn(plan: Plan | undefined, breaks: Breaks): Drawn {
  const now = useClock()
  const meals = useMeals().data
  const it = plan ?? NOTHING
  return drawnOf(it, pastMeals(meals, it, now), breaks)
}
