// What a tap in the Now bar changes, shown the moment you tap (27 Oct): Start, Pause, Done, Eating now, Done eating,
// Skip, the sleep taps and naps changed the bar only once the server had answered and the bar's query had come back, a
// quarter of a second or more, so a tap looked like it hadn't taken. Each is used as its command's `optimistic`
// (hooks/useCommand.ts), which puts things back if the command fails; the refresh after it brings the server's own.

import type { QueryClient } from "@tanstack/react-query"
import type { Schemas } from "@/api/client"
import { nowMin } from "@/hooks/useClock"
import { fromMin, toMin } from "@/lib/time"
import { pending } from "@/plan/pending"

type Plan = Schemas["PlanOut"]

type Status = Schemas["StatusOut"]
type Now = Schemas["NowOut"]
type Meals = Schemas["MealsOut"]
type Sleep = Schemas["SleepOut"]

type Timer = Schemas["TimerOut"]
type Item = Schemas["ItemOut"]

// Meals and Sleep are kept once per period (["meals", 2] in the Now bar, ["meals", 4] in Insights: hooks/queries.ts,
// 30 Nov). A tap changes what's going on now, the same in every period, so it changes each one; and what's on reads
// whichever is there. The exact key ["meals"] matched none of them after that change, so no tap showed at once.
function mealsNow(client: QueryClient): Meals | undefined {
  return client.getQueriesData<Meals>({ queryKey: ["meals"] }).find(([, d]) => d)?.[1]
}

function setMeals(client: QueryClient, change: (m: Meals) => Meals): void {
  client.setQueriesData<Meals>({ queryKey: ["meals"] }, (m) => m && change(m))
}

function setSleep(client: QueryClient, change: (s: Sleep) => Sleep): void {
  client.setQueriesData<Sleep>({ queryKey: ["sleep"] }, (s) => s && change(s))
}

/** Started: the timer at once; `alongside`, what was being timed goes on beside it (2 Nov). */
export function timerStarted(client: QueryClient, input: { id?: number; alongside?: boolean } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  // a meal's routine started is that meal eaten, as the server records it (25 Nov, the user: Start on Dinner timed it
  // and logged no meal): shown as eating at once, not as a timer that the server's answer then takes back
  const meal = mealRoutine(client, id)
  if (meal) return mealStarted(client, { kind: meal })
  const it = known(client, id)
  client.setQueryData<Status>(["status"], (s) => s && started(s, id, !!input?.alongside, it?.title ?? null))
  // The bar's main row is the Now query's current: the started one, not what was planned, before the server answers
  // (22 Nov: Resume on "Math read 17.5" showed Math 1920 HW 11, planned then, for the seconds a busy Mac took).
  client.setQueryData<Now>(["now"], (n) => {
    if (!n) return n
    if (n.current?.item_id === id || !it) return { ...n, current_source: "timer" }
    // until its own block ends when one is on now, else until what's left of it runs out, as the server says
    const nowAt = nowMin()
    const own = it.blocks.find((b) => toMin(b.start) <= nowAt + 15 && toMin(b.end) > nowAt)
    const end = own ? own.end : fromMin(nowAt + Math.max(15, it.left ?? 60))
    const current = { key: `T${id}@${fromMin(nowAt)}`, item_id: id, title: it.title, area: it.area, preset: it.preset, start: fromMin(nowAt), end, fixed: false }
    return { ...n, current, current_source: "timer" }
  })
}

const MEALS = ["breakfast", "lunch", "dinner"] as const

/** The meal an item is the routine for (Dinner's), when meals are tracked: as the server's `meal_of` reads it. */
export function mealRoutine(client: QueryClient, id: number): string | null {
  if (!mealsNow(client)?.on) return null
  const lists = client.getQueriesData<Schemas["ItemOut"][]>({ queryKey: ["items"] }).flatMap(([, d]) => (Array.isArray(d) ? d : []))
  const item = lists.find((i) => i.id === id)
  if (!item || item.preset !== "Routine" || item.series_id == null) return null
  return MEALS.find((m) => item.title.toLowerCase().includes(m)) ?? null
}

type Known = { title: string; area: string | null; preset: string | null; left: number | null; blocks: { start: string; end: string }[] }

/** What the page already has of an item: its detail, its blocks on the plan, a row of it in a list. */
export function known(client: QueryClient, id: number): Known | null {
  let found: Known | null = null
  const take = (x: Record<string, unknown>) => {
    if (typeof x.title !== "string") return
    found ??= { title: x.title, area: (x.area as string | null) ?? null, preset: (x.preset as string | null) ?? null, left: null, blocks: [] }
    const left = (x.remaining_min ?? x.duration_min) as number | null | undefined
    if (found.left === null && typeof left === "number") found.left = left
    if (x.item_id === id && typeof x.start === "string" && typeof x.end === "string") found.blocks.push({ start: x.start, end: x.end })
  }
  const detail = client.getQueryData<{ item?: Record<string, unknown> }>(["item", id])?.item
  if (detail) take(detail)
  const matches = (x: unknown): x is Record<string, unknown> =>
    !!x && typeof x === "object" && ((x as { item_id?: unknown }).item_id === id || ((x as { id?: unknown }).id === id && "status" in x))
  for (const [, data] of client.getQueriesData<unknown>({ predicate: (q) => ["plan", "items", "now", "calendar"].includes(String(q.queryKey[0])) })) {
    const lists = Array.isArray(data) ? [data] : data && typeof data === "object" ? Object.values(data as object).filter(Array.isArray) : []
    for (const list of lists) for (const x of list as unknown[]) if (matches(x)) take(x)
  }
  return found
}

export function started(s: Status, id: number, alongside: boolean, title: string | null = null): Status {
  const timer: Timer = { item_id: id, title, started: fromMin(nowMin()), minutes: 0, elapsed_s: 0 }
  const others = [...(s.alongside ?? []), ...(s.timer ? [s.timer] : [])].filter((t) => t.item_id !== id)
  return { ...s, timer, alongside: alongside ? others : [] }
}

/** Stopped: that one goes (`id`, else the timer), and the one started last of the rest is the timer. */
export function timerStopped(client: QueryClient, input: { id?: number | null; done?: boolean } | null): void {
  const s = client.getQueryData<Status>(["status"])
  const wasTimer = !s?.timer || input?.id == null || input.id === s.timer.item_id
  client.setQueryData<Status>(["status"], (x) => x && stopped(x, input?.id ?? null))
  if (input?.done && wasTimer) client.setQueryData<Now>(["now"], (n) => n && { ...n, current: null })
}

export function stopped(s: Status, id: number | null): Status {
  const rest = s.alongside ?? []
  if (id != null && s.timer?.item_id !== id) return { ...s, alongside: rest.filter((t) => t.item_id !== id) }
  return { ...s, timer: rest.length ? rest[rest.length - 1] : null, alongside: rest.slice(0, -1) }
}

export function markedDone(client: QueryClient, input: { id?: number } | null): void {
  client.setQueryData<Now>(["now"], (n) => n && (n.current?.item_id === input?.id ? { ...n, current: null } : n))
  statusSet(client, input?.id, "done")
}

/** Opened again: its box unticked at once, as done ticks it (17 Dec, the user: every action shows at once). */
export function markedOpen(client: QueryClient, input: { id?: number } | null): void {
  statusSet(client, input?.id, "todo")
}

/** What an edit says, set at once on the item in every list and detail the page holds (17 Dec: a row's new name or due
 * waited for the list to be read again): the fields that are the item's as they are; how long it takes is the
 * server's to work out (what's left of it), so that one waits. */
const EDITED = ["title", "due", "notes", "certainty", "firmness", "long_term", "preset", "release"] as const

export function itemEdited(client: QueryClient, input: Record<string, unknown> | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  const said = Object.fromEntries(EDITED.filter((k) => k in (input ?? {})).map((k) => [k, input?.[k]])) as Partial<Item>
  if (!Object.keys(said).length) return
  const set = (item: Item): Item => (item.id === id ? { ...item, ...said } : item)
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: set(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map(set) : list))
}

/** An item's status in every list and detail the page holds, as the server will have it: its box ticked or not
 * before Friday answers (17 Dec: the To-do page's box waited for the list to be read again). */
function statusSet(client: QueryClient, id: number | undefined, status: "done" | "todo"): void {
  if (typeof id !== "number") return
  const set = (item: Item): Item => (item.id === id ? { ...item, status } : item)
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: set(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map(set) : list))
}

/** How much is done, set by hand (the bar's click and keys, Start over): the bar moves at once, as the server will
 * count it (commands/progress.py: the share of its whole length, rounded to a minute). 6 Dec: it waited for the item to
 * be read again, and on a busy Mac Start over left the bar full for over ten seconds. */
export function progressSet(client: QueryClient, input: { id?: number; share?: number } | null): void {
  const id = input?.id
  const share = input?.share
  if (typeof id !== "number" || typeof share !== "number") return
  const set = (item: Item): Item => {
    if (item.id !== id || item.remaining_min == null) return item
    const total = item.done_min + item.remaining_min
    const done = Math.round(share * total)
    return { ...item, done_min: done, remaining_min: total - done }
  }
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: set(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map(set) : list))
}

export function mealStarted(client: QueryClient, input: { kind?: string } | null): void {
  const kind = input?.kind ?? "snack"
  const start = fromMin(nowMin())
  const eating = { id: -1, kind, date: start.slice(0, 10), start, end: null, minutes: null, skipped: false }
  setMeals(client, (m) => ({ ...m, eating, next: null }))
}

export function mealEnded(client: QueryClient): void {
  setMeals(client, (m) => ({ ...m, eating: null, next: null }))
}

export function mealSkipped(client: QueryClient): void {
  setMeals(client, (m) => ({ ...m, next: null }))
}

/** A sleep tap made: the row goes until the server says which tap fits next. */
export function sleepMarked(client: QueryClient): void {
  setSleep(client, (s) => ({ ...s, next: null }))
}

/** Taking a nap: the bar says so at once, and offers no other sleep tap while you nap. */
export function napStarted(client: QueryClient): void {
  const start = fromMin(nowMin())
  setSleep(client, (s) => ({ ...s, next: null, napping: { id: -1, date: start.slice(0, 10), start, end: null, minutes: null } }))
}

export function napEnded(client: QueryClient): void {
  setSleep(client, (s) => ({ ...s, napping: null }))
}

/** A time skipped (one of a repeat's): off the calendar at once, its block and its event's time, until the plan that
 * has it comes (18 Dec, the audit for "every action instant": the card's Skip waited for the plan). */
export function skippedOne(_client: QueryClient, input: { id?: number } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  pending.add((plan) => ({ ...plan, blocks: plan.blocks.filter((b) => b.item_id !== id), fixed: plan.fixed.filter((f) => f.id !== id) }))
}

/** Friday decides again: its pins let go at once, as the plan will have them (18 Dec: the card's Unpin waited). */
export function unpinned(_client: QueryClient, input: { id?: number } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  pending.add((plan) => ({ ...plan, blocks: plan.blocks.map((b) => (b.item_id === id ? { ...b, pinned: null } : b)) }))
}

/** A past block settled: "I did it" counts it done, "didn't" shows it missed (Friday plans it again), as the plan
 * will draw it, with the pieces of the same span (18 Dec: the card's answer waited for the plan). */
export function settled(_client: QueryClient, input: { block_key?: string; status?: string; until?: string | null } | null): void {
  const key = input?.block_key
  if (!key) return
  const state = input?.status === "not_done" ? "missed" : "done"
  pending.add((plan) => {
    const block = plan.blocks.find((b) => b.key === key)
    if (!block) return plan
    const until = input?.until ?? block.end
    const part = (b: Plan["blocks"][number]) => b.key === key || (b.item_id === block.item_id && b.start > block.start && b.start < until)
    return { ...plan, blocks: plan.blocks.map((b) => (part(b) ? { ...b, state } : b)) }
  })
}

/** What you'll do in an event's time: skipped, it's crossed out; worked through, dashed; going, as it was (18 Dec:
 * the card said so at once, the calendar once the plan came). */
export function eventChosen(_client: QueryClient, input: { id?: number; choice?: string } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  const said = input?.choice === "skip" ? "skipped" : input?.choice === "through" ? "through" : null
  const choosable = new Set(["skipped", "through", "free"])
  pending.add((plan) => ({
    ...plan,
    fixed: plan.fixed.map((f) => (f.id === id && (said || !f.left_out || choosable.has(f.left_out)) ? { ...f, left_out: said } : f)),
  }))
}

// Meals & sleep put right after the fact (18 Dec, the audit for "every action instant": each waited for Friday to
// read the period again). Every period kept (["meals", 2], ["meals", 4]) changes alike; a refusal puts them back.
type Day = NonNullable<Meals["days"]>[number]
type Meal = NonNullable<Day["meals"]>[number]
type Nap = NonNullable<Sleep["naps"]>[number]
type Night = NonNullable<Sleep["nights"]>[number]
const span = (start?: string | null, end?: string | null) => (start && end ? Math.max(0, toMin(end) - toMin(start)) : null)

function setMealsDays(client: QueryClient, change: (days: Day[]) => Day[]): void {
  setMeals(client, (m) => ({ ...m, days: change(m.days ?? []) }))
}

export function mealEdited(client: QueryClient, input: { id?: number; start?: string | null; end?: string | null } | null): void {
  const id = input?.id
  const set = (x: Meal): Meal => {
    const start = input?.start ?? x.start
    const end = input?.end ?? x.end
    return { ...x, start, end, minutes: span(start, end) ?? x.minutes }
  }
  setMealsDays(client, (days) => days.map((d) => ({ ...d, meals: (d.meals ?? []).map((x) => (x.id === id ? set(x) : x)) })))
}

export function mealRemoved(client: QueryClient, input: { id?: number } | null): void {
  setMealsDays(client, (days) => days.map((d) => ({ ...d, meals: (d.meals ?? []).filter((x) => x.id !== input?.id) })))
}

export function mealLogged(client: QueryClient, input: { kind?: string; start?: string; end?: string } | null): void {
  const { kind, start, end } = input ?? {}
  if (!kind || !start || !end) return
  const date = start.slice(0, 10)
  const meal = { id: -Date.now(), kind, date, start, end, minutes: span(start, end), skipped: false, nth: 1 } as Meal
  setMealsDays(client, (days) => {
    const had = days.some((d) => d.date === date)
    const all = had ? days.map((d) => (d.date === date ? { ...d, meals: [...(d.meals ?? []), meal].sort((a, b) => (a.start ?? "").localeCompare(b.start ?? "")) } : d)) : [...days, { date, meals: [meal] }]
    return all.sort((a, b) => b.date.localeCompare(a.date)) // newest first, as Friday sends them
  })
}

export function napEdited(client: QueryClient, input: { id?: number; start?: string | null; end?: string | null } | null): void {
  const set = (x: Nap): Nap => {
    const start = input?.start ?? x.start
    const end = input?.end ?? x.end
    return { ...x, start, end, minutes: span(start, end) ?? x.minutes }
  }
  setSleep(client, (s) => ({ ...s, naps: (s.naps ?? []).map((x) => (x.id === input?.id ? set(x) : x)) }))
}

export function napRemoved(client: QueryClient, input: { id?: number } | null): void {
  setSleep(client, (s) => ({ ...s, naps: (s.naps ?? []).filter((x) => x.id !== input?.id) }))
}

export function napLogged(client: QueryClient, input: { start?: string; end?: string } | null): void {
  const { start, end } = input ?? {}
  if (!start || !end) return
  const nap: Nap = { id: -Date.now(), date: start.slice(0, 10), start, end, minutes: span(start, end) }
  setSleep(client, (s) => ({ ...s, naps: [nap, ...(s.naps ?? [])].sort((a, b) => b.start.localeCompare(a.start)) }))
}

/** A night's sleep as Friday counts it: bed to up, when both are there and it's under 16 hours (learn/sleep.py). */
function slept(n: Night): number | null {
  const minutes = span(n.bed, n.up)
  return minutes !== null && minutes > 0 && minutes < 16 * 60 ? minutes : null
}

function setTap(client: QueryClient, id: number | undefined, at: string | null): void {
  const fields = [["bed", "bed_id"], ["up", "up_id"], ["ready", "ready_id"]] as const
  const set = (n: Night): Night => {
    const field = fields.find(([, key]) => n[key] === id)
    if (!field) return n
    const next = { ...n, [field[0]]: at, ...(at === null ? { [field[1]]: null } : {}) }
    return { ...next, slept_min: slept(next) }
  }
  setSleep(client, (s) => ({ ...s, nights: (s.nights ?? []).map(set) }))
}

export function sleepTapMoved(client: QueryClient, input: { id?: number; at?: string } | null): void {
  if (input?.at) setTap(client, input.id, input.at)
}

export function sleepTapRemoved(client: QueryClient, input: { id?: number } | null): void {
  setTap(client, input?.id, null)
}
