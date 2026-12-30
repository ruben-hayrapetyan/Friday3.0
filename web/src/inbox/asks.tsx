// Friday's questions to you, in the Inbox (9 Nov: "the weight changing questions that now pop up in
// insights should instead go to inbox. in fact anything that needs the user's attention (like questions friday asks
// to the user) should go into inbox instead of insights"). Each is a message: what Friday learned and wants to use (a
// new weighing of your rules, a rule, keeping a rule hard, learned lengths, the hours work slips, one kind before
// another), which of two days you'd rather have, which of two clashing rules should win, your meals' times and
// lengths, and your real bedtimes. "Not now" sets
// one aside with what it was based on, and it's asked again once Friday has more to go on (`ask_later`). Insights
// still shows what was learned, with a link here.

import { useQuery } from "@tanstack/react-query"
import { type ReactNode, useMemo, useRef } from "react"
import { query, type Schemas } from "@/api/client"
import { useMeals, useSleep } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { dur } from "@/lib/format"
import { clockSetting } from "@/lib/clock"
import { clockTime } from "@/lib/time"
import { daysSaid } from "@/settings/SleepTracking"
import type { Change } from "@/insights/shapes"
import { Weights } from "@/insights/Weights"

type Ran = Promise<unknown>

export interface Ask {
  key: string // the question, the same each time it's asked
  evidence: string // what it's based on: "Not now" holds while this stays the same
  icon: string
  kicker: string // what kind of question, above its title
  title: string
  why: string
  body?: ReactNode
  yes?: { label: string; run: () => Ran } // none: the body answers it (the two days)
  no?: { label: string; run: () => Ran } // none: "Not now", asked again with more evidence
  learned?: boolean // one of what Insights' "What Friday learned" counted
  answers?: { key: string; label: string; text?: string | null; run: () => Ran }[] // in place of yes, no and Not now
}

const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`
// A kind inside a sentence: "Assignment" as "an assignment" and "assignments", "Exam prep" as "exam prep"; one you
// named in capitals keeps them.
const kindWord = (kind: string) => (/^[A-Z][a-z]/.test(kind) ? lowerFirst(kind) : kind)
const oneOf = (kind: string) => (/prep$/i.test(kind) ? kindWord(kind) : `${/^[aeiou]/i.test(kind) ? "an" : "a"} ${kindWord(kind)}`)
const severalOf = (kind: string) => (/(s|prep)$/i.test(kind) ? kindWord(kind) : `${kindWord(kind)}s`)
const named = (kind: string) => kind[0].toUpperCase() + kind.slice(1)
type Meal = "breakfast" | "lunch" | "dinner"

/** The questions waiting, those you set aside left out until what they're based on changes: none until that's been
 * read (24 Dec: on a fresh load, one set aside was back in the list for a moment). */
export function useAsks(): Ask[] {
  const all = useAllAsks()
  const { data, isFetched } = useLater()
  const later = data?.later
  return useMemo(() => (isFetched ? waiting(all, later ?? {}) : []), [all, later, isFetched]) // the same list until something changes: the Inbox keys on it
}

/** What's still to ask: one set aside comes back when its evidence changes. Of the days to compare, one at a time, in
 * order: those up to the one last set aside were asked. */
export function waiting(asks: Ask[], later: Record<string, string>): Ask[] {
  const compared = asks.filter((a) => a.key === "compare")
  const next = compared.find((a) => Number(a.evidence) > Number(later.compare ?? 0))
  return asks.filter((a) => (a.key === "compare" ? a === next : later[a.key] !== a.evidence))
}

const useLearning = () => useQuery({ queryKey: ["learning"], queryFn: () => query("learning") })
const useQuestions = () => useQuery({ queryKey: ["questions"], queryFn: () => query("questions") })
const useRules = () => useQuery({ queryKey: ["rules"], queryFn: () => query("rules") })
const useClashes = () => useQuery({ queryKey: ["rule_clashes"], queryFn: () => query("rule_clashes") })
const useApart = () => useQuery({ queryKey: ["apart"], queryFn: () => query("apart") })
const useLater = () => useQuery({ queryKey: ["asks_later"], queryFn: () => query("asks_later") })

/** Everything the questions come from. */
export const useAsksReads = () => [useLearning(), useQuestions(), useRules(), useClashes(), useMeals(), useSleep(), useApart(), useLater()]

function useAllAsks(): Ask[] {
  const learning = useLearning().data
  const questions = useQuestions().data
  const rules = useRules().data
  const clashes = useClashes().data
  const meals = useMeals().data
  const sleep = useSleep().data
  const apart = useApart().data
  const say = useCommand("apart_say", { label: (o) => o.result.message ?? "Saved" })
  const apply = useCommand("learn_apply", { label: (o) => o.result.message ?? "Approved" })
  const reject = useCommand("learn_reject", { label: (o) => o.result.message ?? "Kept as it was" })
  const answer = useCommand("proposal_answer", { label: (o) => o.result.message ?? "Thanks" })
  const use = useCommand("learn_module", { label: (o) => o.result.message ?? "Saved" })
  const order = useCommand("learn_order", { label: (o) => o.result.message ?? "Saved" })
  const mealLength = useCommand("meal_use_length", { label: (o) => o.result.message ?? "Saved" })
  const mealTime = useCommand("meal_use_time", { label: (o) => o.result.message ?? "Saved" })
  const mealPlan = useCommand("meal_plan", { label: (o) => o.result.message ?? "Saved" })
  const setting = useCommand("settings_set", { label: () => "Your bedtimes and wake times are updated" })
  const win = useCommand("rule_win", { label: (o) => o.result.message ?? "Saved" })
  // The commands are new functions each render (their labels are): the questions hold the latest through a ref, so
  // the list stays the same object until what's asked changes (else the Inbox, keyed on it, renders forever).
  const latest = useRef({ apply, reject, answer, use, order, mealLength, mealTime, mealPlan, setting, win, say })
  latest.current = { apply, reject, answer, use, order, mealLength, mealTime, mealPlan, setting, win, say }
  const clock = clockSetting()
  return useMemo(() => {
  const { apply, reject, answer, use, order, mealLength, mealTime, mealPlan, setting } = {
    apply: (i: Parameters<typeof latest.current.apply>[0]) => latest.current.apply(i),
    reject: (i: Parameters<typeof latest.current.reject>[0]) => latest.current.reject(i),
    answer: (i: Parameters<typeof latest.current.answer>[0]) => latest.current.answer(i),
    use: (i: Parameters<typeof latest.current.use>[0]) => latest.current.use(i),
    order: (i: Parameters<typeof latest.current.order>[0]) => latest.current.order(i),
    mealLength: (i: Parameters<typeof latest.current.mealLength>[0]) => latest.current.mealLength(i),
    mealTime: (i: Parameters<typeof latest.current.mealTime>[0]) => latest.current.mealTime(i),
    mealPlan: (i: Parameters<typeof latest.current.mealPlan>[0]) => latest.current.mealPlan(i),
    setting: (i: Parameters<typeof latest.current.setting>[0]) => latest.current.setting(i),
  }
  const win = (i: Parameters<typeof latest.current.win>[0]) => latest.current.win(i)
  const out: Ask[] = []
  // A rule in its own words (the Rules page's sentence); one no longer there, by its name tidied.
  const said = (rule: string) => rules?.find((r) => r.name === rule)?.sentence ?? rule.replace(/^you:/, "").replaceAll(/[-_]/g, " ")
  const learnedKicker = "What Friday learned"

  const suggested = learning?.suggested as { version: number; changes: Change[] } | null | undefined
  if (suggested) {
    const { drags = 0, comparisons = 0 } = learning ?? {}
    const from = [drags ? many(drags, "block") + " you moved" : "", comparisons ? many(comparisons, "day") + " you compared" : ""].filter(Boolean).join(" and ")
    out.push({
      key: "weights",
      evidence: String(suggested.version),
      icon: "sliders-horizontal",
      kicker: learnedKicker,
      title: "Weigh your rules the way you plan",
      why: from ? `From ${from}. Approving changes how much each rule counts when Friday plans.` : "From how you've planned.",
      body: <Weights changes={suggested.changes ?? []} said={said} />,
      yes: { label: "Approve", run: () => apply({ version: suggested.version }) },
      no: { label: "Keep them as they are", run: () => reject({ version: suggested.version }) },
      learned: true,
    })
  }
  if (questions?.proposal) {
    const p = questions.proposal
    out.push({
      key: `rule:${p.name}`,
      evidence: p.name,
      icon: "list-plus",
      kicker: learnedKicker,
      title: p.sentence.replace(" Add that as a rule?", ""),
      why: "You keep moving work away from this. Add it as a rule?",
      yes: { label: "Add the rule", run: () => answer({ kind: "rule", name: p.name, yes: true }) },
      no: { label: "No", run: () => answer({ kind: "rule", name: p.name, yes: false }) },
      learned: true,
    })
  }
  if (questions?.wall) {
    const w = questions.wall as { rule: string; last: string } // when you last worked past it: Not now holds until you do again
    out.push({
      key: `wall:${w.rule}`,
      evidence: w.last,
      icon: "wall",
      kicker: learnedKicker,
      title: said(w.rule),
      why: "You worked past it. Keep it hard, or let it bend?",
      yes: { label: "Keep it hard", run: () => answer({ kind: "wall", name: w.rule, yes: true }) },
      no: { label: "Let it bend", run: () => answer({ kind: "wall", name: w.rule, yes: false }) },
      learned: true,
    })
  }
  const energy = learning?.energy as { in_use: boolean; declined?: boolean; worst: { day: string; time: string }[] } | null | undefined
  if (energy?.worst.length && !energy.in_use && !energy.declined) {
    const hours = energy.worst.slice(0, 3).map((w) => `${w.day} ${clockTime(w.time)}`)
    out.push({
      key: "energy",
      evidence: [...hours].sort().join(", "), // the hours it names (24 Dec, the audit: a day more watched asked again, every night)
      icon: "battery-low",
      kicker: learnedKicker,
      title: "Plan less deep work when it tends to slip",
      why: `Planned work often slips around ${hours.join(", ")}.`,
      yes: { label: "Plan less then", run: () => use({ module: "energy", use: true }) },
      no: { label: "No", run: () => use({ module: "energy", use: false }) },
      learned: true,
    })
  }
  const first = learning?.order
  if (first) {
    out.push({
      key: `order:${first.first}>${first.then}`,
      evidence: `${first.chose}/${first.of}`,
      icon: "sort-ascending",
      kicker: learnedKicker,
      title: `Plan ${severalOf(first.first)} before ${severalOf(first.then)}`,
      why: `You started ${oneOf(first.first)} instead of the ${kindWord(first.then)} planned then ${first.chose} of ${first.of} times.`,
      yes: { label: "Plan them first", run: () => order({ first: first.first, then: first.then, use: true }) },
      no: { label: "No", run: () => order({ first: first.first, then: first.then, use: false }) },
      learned: true,
    })
  }
  // each its own question, the first still to ask up (23 Dec, the audit: Not now on one hid the others too)
  for (const day of questions?.comparisons ?? []) {
    out.push({
      key: "compare",
      evidence: String(day.id),
      icon: "columns",
      kicker: "Which day you'd rather have",
      title: "Which version of the day looks better?",
      why: "Two ways to plan the same work. One quick pick helps Friday learn what you prefer.",
    })
  }
  if (apart) out.push(...apartAsks(apart.asked, (i) => latest.current.say(i)))
  if (clashes) out.push(...clashAsks(clashes, win))
  if (meals) out.push(...mealAsks(meals, { length: mealLength, time: mealTime, plan: mealPlan }))
  if (sleep?.suggested && sleep.changes?.length) {
    out.push({
      key: "sleep-times",
      evidence: sleep.changes.map((c) => `${c.field}${c.days.join("")}${c.learned}`).join(","),
      icon: "moon",
      kicker: "Your sleep",
      title: "Your real times differ from your schedule",
      why: sleep.changes.map((c) => `${daysSaid(c.days, c.field)}: ${c.field === "bedtime" ? "to bed" : "up"} around ${clockTime(c.learned)}, not ${clockTime(c.now)}`).join("; ") + ".",
      body: sleep.against?.length ? (
        <span style={{ fontSize: 12, color: "var(--fr-warn)", textWrap: "pretty" }}>{sleep.against.map((a) => `${a}.`).join(" ")} Taking these times leaves a question here: your bedtime or the rule.</span>
      ) : undefined,
      yes: { label: "Use these times", run: () => setting({ key: "sleep", value: sleep.suggested }) },
    })
  }
  return out
  }, [learning, questions, rules, clashes, meals, sleep, apart, clock]) // a change of clock writes its times again
}

/** Changed on two of your devices while they were apart (change 1, as drawn): who said what, and what stands until you
 * say. A press on what stands says it too, so there's no Not now. */
export function apartAsks(asked: Schemas["ApartQuestion"][], say: (i: { key: string; said: string }) => Ran): Ask[] {
  return asked.map(({ key, evidence, title, why, choices }) => ({
    key: `apart:${key}`,
    evidence,
    icon: "devices",
    kicker: "Your devices",
    title,
    why,
    answers: choices.map(({ said, label, text }) => ({ key: said, label, text, run: () => say({ key, said }) })),
  }))
}

/** Two rules that clash where your answer decides it (15 Nov: "if clashes are problematic, ask in inbox about them,
 * else, add the because"), found overnight: why, from the plans, and which should win, each rule a button. A mild
 * clash isn't asked: the rule's Why? on the Rules page says its because. */
export function clashAsks(clashes: Schemas["RuleClashOut"][], win: (i: { winner: string; loser: string }) => Ran): Ask[] {
  return clashes
    .filter((c) => c.ask && c.other)
    .map((c) => ({
      key: `clash:${[c.rule, c.other].sort().join("|")}`,
      evidence: c.because ?? "",
      icon: "scales",
      kicker: "Your rules",
      title: `“${c.sentence}” clashes with “${c.other_sentence}”`,
      why: `${c.when ? `${c.when}: ${lowerFirst(c.because ?? "")}` : c.because}. Which should win? Friday remembers your answer.`,
      yes: { label: c.sentence ?? c.rule, run: () => win({ winner: c.rule, loser: c.other as string }) },
      no: { label: c.other_sentence ?? (c.other as string), run: () => win({ winner: c.other as string, loser: c.rule }) },
    }))
}

const lowerFirst = (said: string) => said.charAt(0).toLowerCase() + said.slice(1)

type MealRun = { length: (i: { kind: Meal }) => Ran; time: (i: { kind: Meal }) => Ran; plan: (i: { kind: Meal; plan: boolean }) => Ran }

/** When a meal's routine is planned: "6pm–7pm", or "any time" for one with the whole day, which starts and ends at the
 * same time (24 Dec, the audit: "It's planned 4am–4am"). */
export function plannedAt(t: { start: string; end: string }): string {
  return t.start === t.end ? "any time" : `${clockTime(t.start)}–${clockTime(t.end)}`
}

/** Which of a meal's two routines an offer is about, " on weekdays"; nothing for its only one (24 Dec, the user's
 * answer: with a breakfast for weekdays and another for weekends, the question didn't say which). */
export const onItsDays = (offer: { kind: string; days?: string | null }) => (offer.days ? ` on ${offer.days}` : "")

/** A meal's learned length, time, or whether to plan it, each a question; none for a meal Friday decides itself. */
export function mealAsks(meals: Schemas["MealsOut"], run: MealRun): Ask[] {
  const decided = new Set(meals.decided ?? [])
  const out: Ask[] = []
  for (const c of meals.changes ?? []) {
    if (decided.has(c.kind)) continue
    // the server's: what you take, up to the quarter hour that covers it (20 Nov: rounded to the nearest here, "takes
    // you about 20m ... Plan 15m from now on?")
    const minutes = c.new_min
    out.push({ key: `meal-length:${c.kind}`, evidence: String(c.usual_min), icon: "fork-knife", kicker: "Your meals", title: `${named(c.kind)}${onItsDays(c)} takes you about ${dur(c.usual_min)}`, why: `Friday plans ${dur(c.planned_min)}. Plan ${dur(minutes)} from now on?`, yes: { label: `Plan ${dur(minutes)}`, run: () => run.length({ kind: c.kind as Meal }) } })
  }
  for (const t of meals.times ?? []) {
    if (decided.has(t.kind)) continue
    out.push({ key: `meal-time:${t.kind}`, evidence: t.usual_start, icon: "fork-knife", kicker: "Your meals", title: `You usually have ${t.kind}${onItsDays(t)} around ${clockTime(t.usual_start)}`, why: `It's planned ${plannedAt(t)}. Plan it ${clockTime(t.new_start)}–${clockTime(t.new_end)} instead?`, yes: { label: `Plan ${clockTime(t.new_start)}–${clockTime(t.new_end)}`, run: () => run.time({ kind: t.kind as Meal }) } })
  }
  for (const p of meals.plans ?? []) {
    if (decided.has(p.kind)) continue
    out.push({
      key: `meal-plan:${p.kind}`,
      evidence: `${p.plan}${p.usual_start ?? ""}`,
      icon: "fork-knife",
      kicker: "Your meals",
      title: p.plan ? `You have ${p.kind} most days, around ${clockTime(p.usual_start ?? "08:00")}` : `You usually skip ${p.kind}${onItsDays(p)}`,
      why: p.plan ? "Friday doesn't plan it. Plan it from now on?" : "Friday still plans it. Stop planning it?",
      yes: { label: p.plan ? `Plan ${p.kind}` : "Stop planning it", run: () => run.plan({ kind: p.kind as Meal, plan: p.plan }) },
    })
  }
  return out
}
