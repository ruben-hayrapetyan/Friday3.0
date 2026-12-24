// Friday's questions in the Inbox (C75): counted there, set aside by "Not now" until what they're based on changes.
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { type Ask, clashAsks, mealAsks, waiting } from "./asks"
import { messagesOf, rowOf, waitingCount } from "./messages"

const ask = (key: string, evidence: string, more: Partial<Ask> = {}): Ask => ({ key, evidence, icon: "timer", kicker: "What Friday learned", title: `Ask ${key}`, why: "Because.", ...more })
const EMPTY = { decisions: [], days: [], suggestions: [], copies: [], again: [], repeats: [] }

describe("Friday's questions as Inbox messages (black box)", () => {
  it("each is a message, counted with the rest", () => {
    const list = messagesOf({ ...EMPTY, asks: [ask("durations", "8"), ask("sleep-times", "x")] })
    expect(list.map((m) => m.key)).toEqual(["ask:durations:8", "ask:sleep-times:x"])
    expect(waitingCount(list)).toBe(2)
  })

  it("reads as a question in the list", () => {
    const [m] = messagesOf({ ...EMPTY, asks: [ask("durations", "8", { title: "Use the lengths Friday learned", why: "They're 12% off." })] })
    expect(rowOf(m, "2026-11-09")).toMatchObject({ title: "Use the lengths Friday learned", line: "They're 12% off.", meta: "Question" })
  })

  it("comes after what only you can decide and the day's gaps, before mail", () => {
    const late = { kind: "late", key: "late", title: "Late", detail: "" } as unknown as Schemas["Decision"]
    const mail = { id: 1, source: "Gmail", origin: "x", command: "add", input: { title: "x" } } as unknown as Schemas["SuggestionOut"]
    const kinds = messagesOf({ ...EMPTY, decisions: [late], suggestions: [mail], asks: [ask("energy", "3")] }).map((m) => m.kind)
    expect(kinds).toEqual(["decision", "ask", "suggestion"])
  })
})

describe("Not now (glass box: waiting)", () => {
  const asks = [ask("durations", "8"), ask("energy", "12")]
  it("leaves a question out while its evidence is the same", () => {
    expect(waiting(asks, { durations: "8" }).map((a) => a.key)).toEqual(["energy"])
  })
  it("asks again once Friday has more to go on", () => {
    expect(waiting([ask("durations", "11"), asks[1]], { durations: "8" }).map((a) => a.key)).toEqual(["durations", "energy"])
  })
})

// 23 Dec, the audit: up to three days to compare come at once, all under one key, and Not now on the first hid them all
describe("several days to compare", () => {
  const days = [ask("compare", "4"), ask("compare", "6"), ask("compare", "9")]
  const up = (later: Record<string, string>) => waiting(days, later).map((a) => a.evidence)
  it("are asked one at a time, each its own message", () => {
    expect(up({})).toEqual(["4"])
    expect(messagesOf({ ...EMPTY, asks: days }).map((m) => m.key)).toEqual(["ask:compare:4", "ask:compare:6", "ask:compare:9"])
  })
  it("set aside, the next is asked, and none already set aside comes back", () => {
    expect(up({ compare: "4" })).toEqual(["6"])
    expect(up({ compare: "6" })).toEqual(["9"])
    expect(up({ compare: "9" })).toEqual([])
    expect(up({ compare: "2" })).toEqual(["4"]) // one from an earlier day
  })
})

describe("meals' questions", () => {
  const run = { length: async () => ({}), time: async () => ({}), plan: async () => ({}) }
  const meals = {
    on: true,
    changes: [{ kind: "lunch", usual_min: 40, planned_min: 60, new_min: 45 }],
    times: [{ kind: "dinner", usual_start: "19:00", start: "18:00", end: "19:00", new_start: "18:45", new_end: "19:45" }],
    plans: [{ kind: "breakfast", plan: false, usual_start: null }],
    decided: [] as string[],
  } as unknown as Schemas["MealsOut"]

  it("asks each, in words, with the answer on its button", () => {
    const found = mealAsks(meals, run)
    expect(found.map((a) => a.key)).toEqual(["meal-length:lunch", "meal-time:dinner", "meal-plan:breakfast"])
    expect(found[0].title).toBe("Lunch takes you about 40m")
    expect(found[0].yes?.label).toBe("Plan 45m")
    expect(found[1].yes?.label).toBe("Plan 6:45pm–7:45pm")
    expect(found[2]).toMatchObject({ title: "You usually skip breakfast", why: "Friday still plans it. Stop planning it?" })
  })

  // 20 Nov, a user's screenshot: "Dinner takes you about 20m. Friday plans 30m. Plan 15m from now on?": the length was
  // rounded to the nearest quarter hour here, below what you take. It's the server's: up to the quarter that covers it
  it("offers the length Friday would plan, covering what you take", () => {
    const longer = { ...meals, changes: [{ kind: "dinner", usual_min: 50, planned_min: 30, new_min: 60 }] } as unknown as Schemas["MealsOut"]
    const [dinner] = mealAsks(longer, run)
    expect(dinner.title).toBe("Dinner takes you about 50m")
    expect(dinner.why).toBe("Friday plans 30m. Plan 1h from now on?")
    expect(dinner.yes?.label).toBe("Plan 1h")
  })

  // 24 Dec, the audit: a lunch with no set time read "It's planned 4am–4am"
  it("says any time of a meal planned with no set time", () => {
    const anyTime = { ...meals, times: [{ kind: "lunch", usual_start: "12:15", start: "04:00", end: "04:00", new_start: "11:30", new_end: "13:30" }] } as unknown as Schemas["MealsOut"]
    const lunch = mealAsks(anyTime, run).find((a) => a.key === "meal-time:lunch")
    expect(lunch?.why).toBe("It's planned any time. Plan it 11:30am–1:30pm instead?")
    expect(mealAsks(meals, run)[1].why).toBe("It's planned 6pm–7pm. Plan it 6:45pm–7:45pm instead?")
  })

  // 24 Dec, the user's answer: with a breakfast for weekdays and another for weekends, the question didn't say which
  it("says which of a meal's two routines it's about", () => {
    const two = {
      ...meals,
      changes: [{ ...meals.changes![0], days: "weekends" }],
      times: [{ ...meals.times![0], days: "weekdays" }],
      plans: [{ ...meals.plans![0], days: "weekdays" }],
    } as unknown as Schemas["MealsOut"]
    expect(mealAsks(two, run).map((a) => a.title)).toEqual([
      "Lunch on weekends takes you about 40m",
      "You usually have dinner on weekdays around 7pm",
      "You usually skip breakfast on weekdays",
    ])
    const one = { ...meals, changes: [{ ...meals.changes![0], days: null }] } as unknown as Schemas["MealsOut"]
    expect(mealAsks(one, run)[0].title).toBe("Lunch takes you about 40m")
  })

  it("leaves out a meal Friday decides itself", () => {
    expect(mealAsks({ ...meals, decided: ["lunch", "dinner"] } as Schemas["MealsOut"], run).map((a) => a.key)).toEqual(["meal-plan:breakfast"])
  })
})

// 15 Nov (the user: "if clashes are problematic, ask in inbox about them, else, add the because")
describe("two rules that clash (glass box: clashAsks)", () => {
  const clash = (more: Partial<Schemas["RuleClashOut"]>): Schemas["RuleClashOut"] => ({
    rule: "finish_early",
    other: "chunk_cost",
    days: ["2026-10-19"],
    sentence: "Finish work a day before it’s due",
    other_sentence: "Fewer, longer sessions",
    said: "",
    because: "Finishing Lab 9 2 days sooner splits it into 3 sittings instead of 1",
    when: "Mon",
    ask: true,
    ...more,
  })

  it("asks one your answer decides, with its because and each rule a choice", async () => {
    const sent: unknown[] = []
    const [a, ...rest] = clashAsks([clash({})], async (i) => sent.push(i))
    expect(rest).toEqual([])
    expect(a).toMatchObject({ kicker: "Your rules", title: "“Finish work a day before it’s due” clashes with “Fewer, longer sessions”" })
    expect(a.why).toBe("Mon: finishing Lab 9 2 days sooner splits it into 3 sittings instead of 1. Which should win? Friday remembers your answer.")
    expect([a.yes?.label, a.no?.label]).toEqual(["Finish work a day before it’s due", "Fewer, longer sessions"])
    await a.no?.run()
    expect(sent).toEqual([{ winner: "chunk_cost", loser: "finish_early" }])
  })

  it("never asks a mild one", () => {
    expect(clashAsks([clash({ ask: false })], async () => null)).toEqual([])
  })
})
