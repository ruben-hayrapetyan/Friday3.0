// The last actions to show at once (20 Dec, goal 3: "every action shows at once", the user: nothing new until it's
// done): the Learning card's Approve, Reject and Use, the comparison question's answer, a rule let win over another,
// and a step let go on without the late one it waited for. What each changes on screen before Friday answers.
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { comparisonAnswered, learnAnswered, learnModuleSet, ruleWon, stepAnyTime } from "./instant"

type Learning = Schemas["LearningOut"]
type Rule = Schemas["RuleOut"]
type Clash = Schemas["RuleClashOut"]
type Status = Schemas["StatusOut"]

const learning = (over: Record<string, unknown> = {}) =>
  ({ mode: "suggest", suggested: { version: 3 }, durations: { in_use: false, better: true, error: 0.2, error_before: 0.4 }, durations_wanted: false, energy: { in_use: false, worst: [{ day: "Tue", time: "3pm" }] }, ...over }) as unknown as Learning

function client(seed: [unknown[], unknown][]): QueryClient {
  const c = new QueryClient()
  for (const [key, data] of seed) c.setQueryData(key, data)
  return c
}

describe("the Learning card", () => {
  it("Approve and Reject take the suggestion off at once", () => {
    for (const answer of [learnAnswered]) {
      const c = client([[["learning"], learning()]])
      answer(c, { version: 3 })
      expect(c.getQueryData<Learning>(["learning"])?.suggested).toBeNull()
    }
  })
  it("an answer to another version leaves this one", () => {
    const c = client([[["learning"], learning()]])
    learnAnswered(c, { version: 2 })
    expect(c.getQueryData<Learning>(["learning"])?.suggested).toEqual({ version: 3 })
  })
  it("Use: learned lengths or the slips' hours in use at once, and the switch with them", () => {
    const c = client([[["learning"], learning()]])
    learnModuleSet(c, { module: "durations", use: true })
    const l = c.getQueryData<Learning>(["learning"]) as unknown as { durations: { in_use: boolean }; durations_wanted: boolean; energy: { in_use: boolean } }
    expect([l.durations.in_use, l.durations_wanted, l.energy.in_use]).toEqual([true, true, false])
    learnModuleSet(c, { module: "energy", use: true })
    expect((c.getQueryData<Learning>(["learning"]) as unknown as { energy: { in_use: boolean } }).energy.in_use).toBe(true)
  })
  it("the switch before any lengths are learned: wanted at once", () => {
    const c = client([[["learning"], learning({ durations: null })]])
    learnModuleSet(c, { module: "durations", use: true })
    expect((c.getQueryData<Learning>(["learning"]) as unknown as { durations_wanted: boolean }).durations_wanted).toBe(true)
  })
})

describe("the comparison question", () => {
  it("an answer takes it off, the next one up", () => {
    const c = client([[["questions"], { comparisons: [{ id: 7 }, { id: 8 }], proposal: null }]])
    comparisonAnswered(c, { id: 7, answer: "a" })
    expect(c.getQueryData<{ comparisons: { id: number }[] }>(["questions"])?.comparisons.map((q) => q.id)).toEqual([8])
  })
})

describe("a rule let win over another", () => {
  const rules = () =>
    [
      { name: "gym", sentence: "Gym", wins_over: ["sun"], gives_way_to: [] },
      { name: "sun", sentence: "Keep Sun free", wins_over: [], gives_way_to: ["gym"] },
      { name: "other", sentence: "Other", wins_over: [], gives_way_to: [] },
    ] as unknown as Rule[]
  it("swaps on both rules at once", () => {
    const c = client([[["rules"], rules()]])
    ruleWon(c, { winner: "sun", loser: "gym" })
    const by = new Map((c.getQueryData<Rule[]>(["rules"]) ?? []).map((r) => [r.name, r]))
    expect([by.get("sun")?.wins_over, by.get("sun")?.gives_way_to]).toEqual([["gym"], []])
    expect([by.get("gym")?.wins_over, by.get("gym")?.gives_way_to]).toEqual([[], ["sun"]])
    expect(by.get("other")).toEqual(rules()[2])
  })
  it("its question leaves, either way round", () => {
    const clashes = [{ rule: "gym", other: "sun", ask: true }, { rule: "other", other: null }] as unknown as Clash[]
    const c = client([[["rules"], rules()], [["rule_clashes"], clashes]])
    ruleWon(c, { winner: "gym", loser: "sun" })
    expect(c.getQueryData<Clash[]>(["rule_clashes"])?.map((x) => x.rule)).toEqual(["other"])
  })
})

describe("a step let go on without the late one", () => {
  it("leaves the late card's waiting list at once", () => {
    const status = { decisions: [{ key: "late", kind: "late", title: "", detail: "", items: [{ item_id: 1, title: "Essay", waiting: [{ id: 5, title: "Step 2", why: "after" }, { id: 6, title: "Step 3", why: "after" }] }] }] } as unknown as Status
    const c = client([[["status"], status]])
    stepAnyTime(c, { id: 5, any_time: true })
    const waiting = (c.getQueryData<Status>(["status"])?.decisions?.[0].items?.[0] as unknown as { waiting: { id: number }[] }).waiting
    expect(waiting.map((w) => w.id)).toEqual([6])
  })
  it("back to waiting for it (any_time false) changes nothing until Friday says", () => {
    const status = { decisions: [{ key: "late", kind: "late", title: "", detail: "", items: [{ item_id: 1, title: "Essay", waiting: [{ id: 5, title: "Step 2", why: "after" }] }] }] } as unknown as Status
    const c = client([[["status"], status]])
    stepAnyTime(c, { id: 5, any_time: false })
    expect(c.getQueryData(["status"])).toEqual(status)
  })
})
