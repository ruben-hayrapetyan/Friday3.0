// What a tap in the Now bar changes, shown the moment you tap (27 Oct): Start, Pause, Done, Eating now, Done eating,
// Skip, the sleep taps and naps changed the bar only once the server had answered and the bar's query had come back, a
// quarter of a second or more, so a tap looked like it hadn't taken. Each is used as its command's `optimistic`
// (hooks/useCommand.ts), which puts things back if the command fails; the refresh after it brings the server's own.

import type { QueryClient } from "@tanstack/react-query"
import type { Schemas } from "@/api/client"
import { type Counting, nowMin, secondsOn } from "@/hooks/useClock"
import { dayStartMin } from "@/lib/dayStart"
import { fromMin, toMin } from "@/lib/time"
import { fridays, quarters, underWay } from "@/lib/whatsLeft"
import { asChosen } from "@/plan/choice"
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

/** Started: the timer at once; `alongside`, what was being timed goes on beside it (2 Nov); `replaces`, all but that
 * one goes on. */
export function timerStarted(client: QueryClient, input: { id?: number; alongside?: boolean; replaces?: number } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  // a meal's routine started is that meal eaten, as the server records it (25 Nov, the user: Start on Dinner timed it
  // and logged no meal): shown as eating at once, not as a timer that the server's answer then takes back
  const meal = mealRoutine(client, id)
  if (meal) return mealStarted(client, { kind: meal })
  const it = known(client, id)
  client.setQueryData<Status>(["status"], (s) => s && started(s, id, !!input?.alongside, it?.title ?? null, input?.replaces ?? null))
  // The bar's main row is the Now query's current: the started one, not what was planned, before the server answers
  // (22 Nov: Resume on "Math read 17.5" showed Math 1920 HW 11, planned then, for the seconds a busy Mac took).
  client.setQueryData<Now>(["now"], (n) => {
    if (!n) return n
    const nowAt = nowMin()
    // the block you're in, timed: from now, as its count is, not from when it was planned (23 Dec, the audit: "Timing
    // since 1pm" beside 0:00, until the server answered)
    if (n.current?.item_id === id) return { ...n, current: n.current_source === "timer" ? n.current : { ...n.current, start: fromMin(nowAt) }, current_source: "timer" }
    if (!it) return { ...n, current_source: "timer" }
    // until its own block ends when one is on now, else until what's left of it runs out, as the server says
    const own = it.blocks.find((b) => toMin(b.start) <= nowAt + 15 && toMin(b.end) > nowAt)
    const end = own ? own.end : fromMin(nowAt + Math.max(15, it.left ?? 60))
    const current = { key: `T${id}@${fromMin(nowAt)}`, item_id: id, title: it.title, area: it.area, preset: it.preset, start: fromMin(nowAt), end, fixed: false }
    return { ...n, current, current_source: "timer" }
  })
}

const MEALS = ["breakfast", "lunch", "dinner"] as const

// A routine that gets a meal ready, by how its name starts, and how surely one named for a meal is the meal, nearest
// first: commands/eating.py PREPARING and how_near.
const PREPARING = /^\s*(?:pack|prep|prepare|make|cook|buy)(?:p?ing|ed)?\b/i
const howNear = (title: string, meal: string) => (title.trim().toLowerCase() === meal ? 0 : PREPARING.test(title) ? 2 : 1)

/** The planning day a moment is of, as Friday files it: the small hours are the night's before. */
const planningDay = (at: string): string => fromMin(toMin(at) - dayStartMin()).slice(0, 10)

/** The meal an item is the routine for (Dinner's), when meals are tracked: as the server's `meal_of` reads it, the one
 * named nearest that day (24 Dec, the audit: Start on Pack lunch said "Eating lunch", with a Lunch that day too).
 * Today's, Friday says itself. */
export function mealRoutine(client: QueryClient, id: number): string | null {
  const meals = mealsNow(client)
  if (!meals?.on) return null
  const lists = client.getQueriesData<Schemas["ItemOut"][]>({ queryKey: ["items"] }).flatMap(([, d]) => (Array.isArray(d) ? d : []))
  const routines = lists.filter((i) => i.preset === "Routine" && i.series_id != null)
  const day = (i: Schemas["ItemOut"]) => (i.due ?? i.release)?.slice(0, 10)
  const item = routines.find((i) => i.id === id)
  if (!item) return null
  const said = day(item) === planningDay(fromMin(nowMin())) ? meals.routines : undefined
  if (said && Object.keys(said).length) return MEALS.find((m) => said[m] === id) ?? null
  const nearest = (m: string) =>
    routines.filter((i) => day(i) === day(item) && i.title.toLowerCase().includes(m)).sort((a, b) => howNear(a.title, m) - howNear(b.title, m) || a.id - b.id)[0]
  return MEALS.find((m) => nearest(m)?.id === id) ?? null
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

export function started(s: Status, id: number, alongside: boolean, title: string | null = null, replaces: number | null = null): Status {
  const timer: Timer & Counting = { item_id: id, title, started: fromMin(nowMin()), minutes: 0, elapsed_s: 0, at: Date.now() }
  const others = [...(s.alongside ?? []), ...(s.timer ? [s.timer] : [])].filter((t) => t.item_id !== id && t.item_id !== replaces)
  return { ...s, timer, alongside: alongside || replaces !== null ? others : [] }
}

/** Stopped: that one goes (`id`, else the timer), and the one started last of the rest is the timer, and what's on now
 * (23 Dec, the audit: with one still going, the bar said "Free until 4pm" until the server answered). */
export function timerStopped(client: QueryClient, input: { id?: number | null; done?: boolean } | null): void {
  const s = client.getQueryData<Status>(["status"])
  const wasTimer = !s?.timer || input?.id == null || input.id === s.timer.item_id
  client.setQueryData<Status>(["status"], (x) => x && stopped(x, input?.id ?? null))
  if (!wasTimer) return
  const goesOn = s && stopped(s, input?.id ?? null).timer
  if (goesOn?.item_id != null) client.setQueryData<Now>(["now"], (n) => n && { ...n, current: timed(client, goesOn), current_source: "timer" })
  else if (input?.done) client.setQueryData<Now>(["now"], (n) => n && { ...n, current: null })
}

/** What a timer is on, as the bar's current: from when it was started, until what's left of it runs out. */
function timed(client: QueryClient, t: Timer): NonNullable<Now["current"]> {
  const id = t.item_id as number
  const it = known(client, id)
  const start = t.started ?? fromMin(nowMin())
  const own = it?.blocks.find((b) => toMin(b.start) <= nowMin() + 15 && toMin(b.end) > nowMin())
  const end = own?.end ?? fromMin(nowMin() + Math.max(15, (it?.left ?? 60) - (t.minutes ?? 0)))
  return { key: `T${id}@${start}`, item_id: id, title: it?.title ?? t.title ?? "", area: it?.area ?? null, preset: it?.preset ?? null, start, end, fixed: false }
}

export function stopped(s: Status, id: number | null): Status {
  const rest = s.alongside ?? []
  if (id != null && s.timer?.item_id !== id) return { ...s, alongside: rest.filter((t) => t.item_id !== id) }
  return { ...s, timer: rest.length ? rest[rest.length - 1] : null, alongside: rest.slice(0, -1) }
}

/** Gone from the bar: a timer on it stops, and the one still going is what's on now (24 Dec, the audit: its row went on
 * counting, or the bar said "Free until 4pm" beside the other). */
function offTheBar(client: QueryClient, id: number | undefined): void {
  const s = client.getQueryData<Status>(["status"])
  if (id != null && s && [s.timer, ...(s.alongside ?? [])].some((t) => t?.item_id === id)) timerStopped(client, { id, done: true })
  client.setQueryData<Now>(["now"], (n) => (n?.current && n.current.item_id === id ? { ...n, current: null } : n))
}

export function markedDone(client: QueryClient, input: { id?: number } | null): void {
  offTheBar(client, input?.id)
  statusSet(client, input?.id, "done")
}

/** Opened again: its box unticked at once, as done ticks it (17 Dec, the user: every action shows at once). */
export function markedOpen(client: QueryClient, input: { id?: number } | null): void {
  statusSet(client, input?.id, "todo")
}

/** What an edit says, set at once on the item in every list and detail the page holds (17 Dec: a row's new name or due
 * waited for the list to be read again): the fields that are the item's as they are, and how long it takes, with what's
 * left of it (22 Dec: "Friday decides" waited, and looked as if it did nothing). */
const EDITED = ["title", "due", "notes", "certainty", "firmness", "long_term", "preset", "release", "area", "background", "buffer_before_min", "buffer_after_min", "expires"] as const

export function itemEdited(client: QueryClient, input: Record<string, unknown> | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  if (typeof input?.from_date === "string") laterEdited(client, id, input, input.from_date)
  const said = Object.fromEntries(EDITED.filter((k) => k in (input ?? {})).map((k) => [k, input?.[k]])) as Partial<Item>
  if (typeof said.expires === "boolean") said.pointless_late = said.expires // as you say, whatever its kind does
  const length = lengthSaid(client, id, input?.duration_min)
  if (!Object.keys(said).length && !length) return
  const set = (item: Item): Item => (item.id === id ? { ...item, ...said, ...(length && relengthened(item, length)) } : item)
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: set(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map(set) : list))
  // the ones you're going over in the Inbox (24 Dec, the audit: another kind picked there showed the old one a while)
  client.setQueryData<Schemas["ToReviewOut"]>(["to_review"], (r) => r && { ...r, items: r.items.map(set) })
  onProjects(client, id, set)
}

/** A repeating to-do changed "from this one on" (24 Dec): the later ones in the list too, but for their due, which moves
 * on each one's own day: Friday says when. */
function laterEdited(client: QueryClient, id: number, input: Record<string, unknown>, from: string): void {
  const lists = client.getQueriesData<Item[]>({ queryKey: ["items"] }).flatMap(([, list]) => (Array.isArray(list) ? list : []))
  const item = client.getQueryData<Schemas["ItemDetail"]>(["item", id])?.item ?? lists.find((i) => i.id === id)
  if (item?.series_id == null) return
  const { from_date: _from, due: _due, release: _release, ...given } = input
  const later = new Set(lists.filter((i) => i.id !== id && i.series_id === item.series_id && i.status === "todo" && (i.occurrence_date ?? "") >= from).map((i) => i.id))
  for (const its of later) itemEdited(client, { ...given, id: its })
}

/** The same on the Projects page, where a step is its project's and prep its exam's (23 Dec, the audit: a step ticked
 * or given another length there showed nothing until the projects were read again). */
function onProjects(client: QueryClient, id: number, set: (item: Item) => Item): void {
  client.setQueryData<Schemas["ProjectOut"][]>(["projects"], (list) =>
    list?.map((p) => (p.item.id === id || p.children.some((c) => c.id === id) ? { ...p, item: set(p.item), children: p.children.map(set) } : p)),
  )
  client.setQueryData<Schemas["ExamOut"][]>(["exams"], (list) =>
    list?.map((e) => (e.item.id === id || e.prep.some((x) => x.item.id === id) ? { ...e, item: set(e.item), prep: e.prep.map((x) => ({ ...x, item: set(x.item) })) } : e)),
  )
}

type Length = Pick<Item, "length_by" | "estimate"> & { duration_min: number }

/** The length an edit gives: yours, or for null what Friday says, which the open details already hold (`guess`). None
 * when it says nothing of the length, or Friday's isn't here to show. */
function lengthSaid(client: QueryClient, id: number, given: unknown): Length | null {
  if (typeof given === "number") return { duration_min: given, length_by: "you", estimate: null }
  const guess = given === null ? client.getQueryData<Schemas["ItemDetail"]>(["item", id])?.guess : null
  return guess ? { duration_min: guess.minutes, length_by: "friday", estimate: guess.detail } : null
}

/** An item at its new length: what's done of it stays done. An event or a goal has no one length: as it was. Given back
 * to Friday, as much of what it says is done as you said (commands/items.py `stays_as_done`). */
function relengthened(item: Item, length: Length): Partial<Item> {
  if (!item.length_by) return {}
  const whole = length.duration_min
  const done = item.done_min ?? 0
  if (item.remaining_min == null) return length
  if (length.length_by === "you") {
    const left = Math.max(0, whole - done)
    return { ...length, remaining_min: left, share: item.share == null ? null : Math.min(1, done / whole), length_range: null, left_after: null }
  }
  const range = (length.estimate as { range?: number[] } | null)?.range ?? null
  if (item.share != null && !item.timed_min) {
    const so_far = Math.round(item.share * whole)
    return { ...length, done_min: so_far, remaining_min: whole - so_far, length_range: range, left_after: null }
  }
  const left = item.timed_min ? Math.max(15, quarters(whole - done)) : Math.max(0, whole - done)
  return { ...length, duration_min: done ? quarters(done + left) : whole, remaining_min: left, length_range: range, left_after: null }
}

/** An item's status in every list and detail the page holds, as the server will have it: its box ticked or not
 * before Friday answers (17 Dec: the To-do page's box waited for the list to be read again). */
function statusSet(client: QueryClient, id: number | undefined, status: "done" | "todo"): void {
  if (typeof id !== "number") return
  const set = (item: Item): Item => (item.id === id ? { ...item, status } : item)
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: set(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map(set) : list))
  onProjects(client, id, set)
}

/** How much is done, set by hand (the bar's click and keys, Start over): the bar moves at once, as the server will
 * count it (commands/progress.py: the share of its whole length, rounded to a minute). 6 Dec: it waited for the item to
 * be read again, and on a busy Mac Start over left the bar full for over ten seconds. */
export function progressSet(client: QueryClient, input: { id?: number; share?: number } | null): void {
  const id = input?.id
  const share = input?.share
  if (typeof id !== "number" || typeof share !== "number") return
  const left_if = client.getQueryData<Schemas["ItemDetail"]>(["item", id])?.left_if
  const ran = timedAfresh(client, id)
  const set = (item: Item): Item => {
    if (item.id !== id || item.remaining_min == null) return item
    if (fridays(item)) return saidOfFridays(item, share, left_if, ran)
    const total = item.done_min + item.remaining_min
    const done = Math.round(share * total)
    return { ...item, done_min: done, remaining_min: total - done, ...(item.share === undefined ? {} : { share: share || null }) }
  }
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: set(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map(set) : list))
}

/** A length of Friday's with `share` of it done, as you say now: how long it takes moves with that and the time so far,
 * and the open details hold what each share would leave (`left_if`: planner/progress.py). */
function saidOfFridays(item: Item, share: number, left_if: number[] | null | undefined, ran: number): Item {
  const guess = item.guess_min ?? item.duration_min ?? 0
  const left = left_if?.[Math.round(share * 20)] ?? quarters((1 - share) * guess)
  const timed = share ? (item.timed_min ?? 0) + ran : 0
  const said = Math.round(share * guess)
  const done = timed >= said / 3 ? timed : said // with less of it timed, most of what's done wasn't
  const whole = Math.max(15, quarters(done + left))
  const range = item.length_range ? { length_range: [Math.min(item.length_range[0], whole), Math.max(item.length_range[1], whole)] } : {}
  const after = item.left_after ? { left_after: Array.from({ length: 49 }, (_, n) => (left ? Math.max(15, left - n * 15) : 0)) } : {}
  return { ...item, ...range, ...after, share: share || null, timed_min: timed, done_min: done, remaining_min: left, duration_min: whole }
}

/** What's being timed of an item recorded, its timer going on from now, as the server does before its bar moves
 * (`count_so_far`): the minutes it had run, else 0. */
function timedAfresh(client: QueryClient, id: number): number {
  const status = client.getQueryData<Status>(["status"])
  const its = [status?.timer, ...(status?.alongside ?? [])].find((t) => t?.item_id === id) as (Timer & Partial<Counting>) | undefined
  if (!status || !its) return 0
  const ran = Math.floor(secondsOn({ ...its, at: its.at ?? Date.now() }) / 60)
  if (!ran) return 0
  const afresh = <T extends Timer | null | undefined>(t: T): T => (t?.item_id === id ? { ...t, started: fromMin(nowMin()), minutes: 0, elapsed_s: 0, at: Date.now() } : t)
  client.setQueryData<Status>(["status"], { ...status, timer: afresh(status.timer), alongside: status.alongside?.map(afresh) })
  return ran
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
  pending.add((plan) => ({ ...plan, fixed: plan.fixed.map((f) => (f.id === id ? asChosen(f, input?.choice) : f)) }))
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
  const date = planningDay(start) // 24 Dec, the audit: a snack at 1am showed under the day after, until Friday answered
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
  const nap: Nap = { id: -Date.now(), date: planningDay(start), start, end, minutes: span(start, end) }
  setSleep(client, (s) => ({ ...s, naps: [nap, ...(s.naps ?? [])].sort((a, b) => b.start.localeCompare(a.start)) }))
}

/** A night's sleep as Friday counts it: bed to up, when both are there and it's under 16 hours (learn/sleep.py). */
function slept(n: Night): number | null {
  const minutes = span(n.bed, n.up)
  return minutes !== null && minutes > 0 && minutes < 16 * 60 ? minutes : null
}

function setTap(client: QueryClient, id: number | undefined, at: string | null): void {
  const fields = [["done", "done_id"], ["bed", "bed_id"], ["up", "up_id"], ["ready", "ready_id"]] as const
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

// The calendar card's other changes (18 Dec, the audit for "every action instant": each waited for the plan).
type Block = Plan["blocks"][number]
type Fixed = Plan["fixed"][number]

export function sittingEdited(_client: QueryClient, input: { id?: number; start?: string; end?: string; new_start?: string; new_end?: string } | null): void {
  const { id, start, end, new_start, new_end } = input ?? {}
  if (typeof id !== "number" || !new_start || !new_end) return
  const it = (b: Block) => b.item_id === id && b.start === start && b.end === end
  pending.add((plan) => ({ ...plan, sessions: (plan.sessions ?? []).map((b) => (it(b) ? { ...b, key: `S${id}@${new_start}`, start: new_start, end: new_end } : b)) }))
}

export function sittingRemoved(_client: QueryClient, input: { id?: number; start?: string; end?: string } | null): void {
  const { id, start, end } = input ?? {}
  pending.add((plan) => ({ ...plan, sessions: (plan.sessions ?? []).filter((b) => !(b.item_id === id && b.start === start && b.end === end)) }))
}

/** Time you took back given back to work: gone from the calendar; work may be planned there again. */
export function unshoved(_client: QueryClient, input: { id?: number | null } | null): void {
  const id = input?.id
  pending.add((plan) => {
    const shoves = plan.fixed.filter((f) => f.event_kind === "shove")
    const gone = id ?? shoves.sort((a, b) => (b.start ?? "").localeCompare(a.start ?? ""))[0]?.id // the latest, when not said
    return { ...plan, fixed: plan.fixed.filter((f) => f.id !== gone) }
  })
}

/** An event's category, for every event with its title (commands/categories.py); "" none; null Friday decides again. */
export function eventCategorized(_client: QueryClient, input: { id?: number; category?: string | null } | null): void {
  const id = input?.id
  const category = input?.category
  if (typeof id !== "number" || category === undefined || category === null) return // Friday's to decide: it says
  pending.add((plan) => {
    const title = plan.fixed.find((f) => f.id === id)?.title
    if (title === undefined) return plan
    return { ...plan, fixed: plan.fixed.map((f) => (f.title === title ? { ...f, category: category || null, category_by: "you" } : f)) }
  })
}

/** When one time of a repeat starts, as the plan or the lists hold it now. */
function startOf(client: QueryClient, id: number): string | null {
  for (const [, data] of client.getQueriesData<unknown>({ predicate: (q) => ["plan", "items"].includes(String(q.queryKey[0])) })) {
    const list = Array.isArray(data) ? (data as Item[]) : ((data as Plan | undefined)?.fixed ?? [])
    const it = list.find((i) => i.id === id)
    if (it) return it.start ?? it.due ?? null
  }
  return null
}

/** A repeat's times that go, off the calendar and the lists: its events, its to-dos and their blocks. `goes` is told
 * when each starts (an event's start, a to-do's due) and, for the calendar, the plan it's drawn on. */
function seriesGoes(client: QueryClient, seriesId: number, goes: (when: string, id: number, plan?: Plan) => boolean): void {
  const when = (i: Item) => i.start ?? i.due ?? i.release ?? ""
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.filter((i) => !(i.series_id === seriesId && goes(when(i), i.id))) : list))
  pending.add((plan) => {
    const gone = new Set(plan.fixed.filter((f) => f.series_id === seriesId && goes(f.start ?? "", f.id, plan)).map((f) => f.id))
    return { ...plan, fixed: plan.fixed.filter((f) => !gone.has(f.id)), blocks: plan.blocks.filter((b) => !gone.has(b.item_id)) }
  })
}

/** From one of its times on: that time too (Delete, "from this one on"), or only those after it ("Make this the last
 * one"). Where that time starts is the plan's when it has it, else the lists'. */
function seriesFrom(client: QueryClient, seriesId: number, fromId: number, itToo: boolean): void {
  const listed = startOf(client, fromId)
  seriesGoes(client, seriesId, (when, id, plan) => {
    if (id === fromId) return itToo
    const from = plan?.fixed.find((f: Fixed) => f.id === fromId)?.start ?? listed
    return !!from && !!when && when > from
  })
}

export function seriesDeleted(client: QueryClient, input: { id?: number; from_id?: number | null } | null): void {
  const { id, from_id } = input ?? {}
  if (typeof id !== "number") return
  if (from_id == null) seriesGoes(client, id, () => true) // the whole repeat
  else seriesFrom(client, id, from_id, true)
}

export function seriesEnded(client: QueryClient, input: { id?: number; last?: string | null; last_id?: number | null } | null): void {
  const { id, last, last_id } = input ?? {}
  if (typeof id !== "number") return
  if (last) seriesGoes(client, id, (when) => !!when && when.slice(0, 10) > last) // its times that day kept
  else if (last_id != null) seriesFrom(client, id, last_id, false)
  // after so many times, or never: Friday counts them, and says
}

// Settings lists (18 Dec, the audit for "every action instant": each waited for its list to be read again).
type Area = Schemas["AreaOut"]
type Listed = Schemas["GoogleCalendarOut"]
type Paces = Schemas["PacesOut"]
type Rule = Schemas["RuleOut"]
type Settings = Record<string, unknown> & { presets?: Record<string, unknown>; kind_order?: string[] }

export function areaAdded(client: QueryClient, input: { name?: string; color?: string | null } | null): void {
  const name = input?.name?.trim()
  if (!name) return
  client.setQueryData<Area[]>(["areas"], (all) => all && [...all, { id: -Date.now(), name, color: input?.color ?? null, archived: false }])
}

export function areaEdited(client: QueryClient, input: { id?: number; name?: string | null; color?: string | null; archived?: boolean | null } | null): void {
  const { id, ...said } = input ?? {}
  const given = Object.fromEntries(Object.entries(said).filter(([, v]) => v !== undefined && v !== null))
  client.setQueryData<Area[]>(["areas"], (all) => all?.map((a) => (a.id === id ? { ...a, ...given } : a)))
}

export function calendarSet(client: QueryClient, input: { id?: string; mac?: boolean; on?: boolean | null; kind?: string | null; trusted?: boolean | null } | null): void {
  const { id, mac, on, kind, trusted } = input ?? {}
  const given = Object.fromEntries(Object.entries({ on, kind, trusted }).filter(([, v]) => v !== undefined && v !== null))
  client.setQueryData<Listed[]>([mac ? "mac_calendars" : "google_calendars"], (all) => all?.map((c) => (c.id === id ? { ...c, ...given } : c)))
}

export function paceSaved(client: QueryClient, input: { name?: string; capacity?: number | null; rest?: number | null; spread?: number | null; growth?: number | null } | null): void {
  const { name, ...dials } = input ?? {}
  if (!name) return
  const given = Object.fromEntries(Object.entries(dials).filter(([, v]) => typeof v === "number")) as Record<string, number>
  client.setQueryData<Paces>(["paces"], (p) => p && { ...p, paces: { ...p.paces, [name]: { ...(p.paces[name] ?? {}), ...given } } })
}

export function paceDeleted(client: QueryClient, input: { name?: string } | null): void {
  client.setQueryData<Paces>(["paces"], (p) => p && { ...p, paces: Object.fromEntries(Object.entries(p.paces).filter(([n]) => n !== input?.name)) })
}

export function ruleSet(client: QueryClient, input: { name?: string; strength?: string | null; enabled?: boolean | null } | null): void {
  const { name, strength, enabled } = input ?? {}
  const given = Object.fromEntries(Object.entries({ strength, enabled }).filter(([, v]) => v !== undefined && v !== null))
  client.setQueryData<Rule[]>(["rules"], (all) => all?.map((r) => (r.name === name ? { ...r, ...given } : r)))
}

/** A new kind, a copy of one you have (commands/kinds.py): in the lists at once. */
export function kindAdded(client: QueryClient, input: { name?: string; like?: string } | null): void {
  const name = input?.name?.trim()
  const like = input?.like
  if (!name || !like) return
  client.setQueryData<Settings>(["settings"], (s) => (s?.presets && like in s.presets ? { ...s, presets: { ...s.presets, [name]: s.presets[like] } } : s))
}

/** A kind deleted: gone from the lists, and what used it shows under the kind it moves to. */
export function kindRemoved(client: QueryClient, input: { name?: string; move_to?: string } | null): void {
  const { name, move_to } = input ?? {}
  if (!name || !move_to) return
  client.setQueryData<Settings>(["settings"], (s) =>
    s?.presets ? { ...s, presets: Object.fromEntries(Object.entries(s.presets).filter(([k]) => k !== name)), ...(s.kind_order ? { kind_order: s.kind_order.filter((k) => k !== name) } : {}) } : s,
  )
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map((i) => (i.preset === name ? { ...i, preset: move_to } : i)) : list))
}

// Breaks (18 Dec, the audit for "every action instant": a new one showed on the calendar, and a deleted one left it,
// only once the calendar was read again).
type Calendar = Schemas["CalendarOut"]
type Vacations = Schemas["VacationsOut"]
const dayNumber = (date: string) => Date.UTC(+date.slice(0, 4), +date.slice(5, 7) - 1, +date.slice(8, 10)) / 86_400_000

export function vacationAdded(client: QueryClient, input: { name?: string | null; start?: string; end?: string; mode?: "off" | "light"; work_min?: number | null } | null): void {
  const { start, end } = input ?? {}
  if (!start || !end || end < start) return
  const defaults = (client.getQueryData<Settings>(["settings"])?.breaks ?? {}) as { work_min?: number; keep_sleep?: boolean }
  const id = -Date.now()
  const name = input?.name?.trim() || "Break" // commands/vacations.py DEFAULT_NAME
  const mode = input?.mode ?? "light"
  const work_min = input?.work_min ?? defaults.work_min ?? 0
  const days = dayNumber(end) - dayNumber(start) + 1
  const on = (date: string) => ({ id, name, mode, day_n: dayNumber(date) - dayNumber(start) + 1, days, work_min, keep_sleep: !!defaults.keep_sleep, things: 0 })
  client.setQueriesData<Calendar>({ queryKey: ["calendar"] }, (c) => c && { ...c, days: c.days.map((d) => (d.date >= start && d.date <= end ? { ...d, vacation: on(d.date) } : d)) })
  client.setQueryData<Vacations>(["vacations"], (v) => v && { ...v, vacations: [...v.vacations, { id, name, start, end, days, mode, work_min } as Vacations["vacations"][number]] })
}

export function vacationDeleted(client: QueryClient, input: { id?: number } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  client.setQueriesData<Calendar>({ queryKey: ["calendar"] }, (c) => c && { ...c, days: c.days.map((d) => (d.vacation?.id === id ? { ...d, vacation: null } : d)) })
  client.setQueryData<Vacations>(["vacations"], (v) => v && { ...v, vacations: v.vacations.filter((x) => x.id !== id) })
}

// Settings → Repeating (18 Dec, the audit for "every action instant": its switches waited for the list to be read).
type SeriesRow = Schemas["SeriesRow"]

function setRow(client: QueryClient, id: number | undefined, change: Partial<SeriesRow>): void {
  client.setQueryData<SeriesRow[]>(["series_list"], (rows) => rows?.map((r) => (r.id === id ? { ...r, ...change } : r)))
}

/** Stopped: switched off, no next time, and its times from today on go (series.py series_stop: its undone ones). */
export function seriesStopped(client: QueryClient, input: { id?: number } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  setRow(client, id, { active: false, next: null, next_id: null })
  const today = fromMin(nowMin()).slice(0, 10)
  seriesGoes(client, id, (when) => !!when && when.slice(0, 10) >= today)
}

/** Started again: on; its times come back as Friday plans them. */
export function seriesResumed(client: QueryClient, input: { id?: number } | null): void {
  setRow(client, input?.id, { active: true })
}

export function seriesSpaced(client: QueryClient, input: { id?: number; days?: number | null } | null): void {
  setRow(client, input?.id, { min_gap_days: input?.days ?? null })
}

/** Its title, tag or notes from a day on (all its times when not said): the list and those times. When and how often
 * it repeats are Friday's to work out, and it says. */
export function seriesEdited(client: QueryClient, input: { id?: number; from_date?: string | null; title?: string | null; area?: string | null; notes?: string | null } | null): void {
  const { id, from_date } = input ?? {}
  if (typeof id !== "number") return
  const given = Object.fromEntries(Object.entries({ title: input?.title, area: input?.area, notes: input?.notes }).filter(([, v]) => v !== undefined && v !== null))
  if (!Object.keys(given).length) return
  const { notes: _notes, ...listed } = given
  setRow(client, id, listed)
  const from = (when: string | null | undefined) => !from_date || (!!when && when.slice(0, 10) >= from_date)
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map((i) => (i.series_id === id && from(i.start ?? i.due) ? { ...i, ...given } : i)) : list))
  pending.add((plan) => ({
    ...plan,
    fixed: plan.fixed.map((f) => (f.series_id === id && from(f.start) ? { ...f, ...given } : f)),
    blocks: plan.blocks.map((b) => {
      const its = plan.fixed.some((f) => f.id === b.item_id && f.series_id === id) && from(b.start)
      return its && given.title ? { ...b, title: given.title as string } : b
    }),
  }))
}

// The last few (18 Dec, the audit for "every action instant").

/** Can work take an event's time: its pane says so at once. */
export function eventOptional(client: QueryClient, input: { title?: string; mode?: string } | null): void {
  const { title, mode } = input ?? {}
  if (!title || !mode) return
  client.setQueryData<{ mode: string }>(["event_mode", title], (m) => m && { ...m, mode })
}

/** A pace from today: the one in effect now, its dials a saved pace's or yours, named as core/pace.py pace_label
 * names it (the saved one they equal, else Custom). One from a later day isn't now's. */
export function paceSet(client: QueryClient, input: { name?: string | null; start?: string | null; capacity?: number | null; rest?: number | null; spread?: number | null; growth?: number | null } | null): void {
  const today = fromMin(nowMin()).slice(0, 10)
  if (input?.start && input.start > today) return
  client.setQueryData<Paces>(["paces"], (p) => {
    if (!p) return p
    const given = Object.fromEntries(Object.entries({ capacity: input?.capacity, rest: input?.rest, spread: input?.spread, growth: input?.growth }).filter(([, v]) => typeof v === "number")) as Record<string, number>
    const base = input?.name ? p.paces[input.name] : p.now_dials
    if (!base) return p
    const dials = { ...base, ...given }
    const same = (a: Record<string, number>) => Object.keys({ ...a, ...dials }).every((k) => a[k] === dials[k])
    const label = Object.entries(p.paces).find(([, saved]) => same(saved))?.[0] ?? "Custom"
    return { ...p, now_label: label, now_dials: dials }
  })
}

/** Past work logged on a to-do: counted on it, and a sitting on the calendar where you did it. Something that
 * happened (a title, no to-do) is Friday's to make. */
export function workLogged(client: QueryClient, input: { id?: number | null; start?: string; end?: string } | null): void {
  const { id, start, end } = input ?? {}
  const minutes = span(start, end)
  if (typeof id !== "number" || !start || !end || !minutes) return
  const it = known(client, id)
  const add = (i: Item): Item => underWay({ ...i, done_min: i.done_min ?? 0, ...(i.left_after ? { left_after: null } : {}) }, minutes)
  client.setQueriesData<{ item: Item | null }>({ queryKey: ["item", id] }, (d) => (d?.item ? { ...d, item: add(d.item) } : d))
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.map((i) => (i.id === id ? add(i) : i)) : list))
  const sitting = { key: `S${id}@${start}`, item_id: id, title: it?.title ?? "", area: it?.area ?? null, preset: it?.preset ?? null, start, end } as Block
  pending.add((plan) => ({ ...plan, sessions: [...(plan.sessions ?? []), sitting] }))
}

/** A category merged into another: gone from the list, and its events are the other's. */
export function categoryMerged(client: QueryClient, input: { name?: string; into?: string } | null): void {
  const { name, into } = input ?? {}
  if (!name || !into) return
  client.setQueryData<Settings>(["settings"], (s) => {
    const kept = s?.categories as { categories?: { name: string }[] } | undefined
    return s && kept?.categories ? { ...s, categories: { ...kept, categories: kept.categories.filter((c) => c.name !== name) } } : s
  })
  pending.add((plan) => ({ ...plan, fixed: plan.fixed.map((f) => (f.category === name ? { ...f, category: into } : f)) }))
}

// Delete and Pin, from wherever they're sent (18 Dec, found classifying every command: from a block's card, a to-do's
// detail, a project's step and the Inbox, Delete waited; Pin here and the selection's pin waited too).
type Project = Schemas["ProjectOut"]

/** Deleted: off the lists, its project's steps, the calendar and the Now bar; timed, its timer stops (the one beside
 * it goes on as the main one, as `stopped`). */
export function deleted(client: QueryClient, input: { id?: number } | null): void {
  const id = input?.id
  if (typeof id !== "number") return
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? list.filter((i) => i.id !== id) : list))
  client.setQueryData<Project[]>(["projects"], (list) => list?.map((p) => ({ ...p, children: p.children.filter((c) => c.id !== id) })))
  offTheBar(client, id)
  pending.add((plan) => ({ ...plan, blocks: plan.blocks.filter((b) => b.item_id !== id), fixed: plan.fixed.filter((f) => f.id !== id) }))
}

/** Pinned: the block it names (by where it was) moves there and holds; without one named, the item's block at that
 * time is held there. Anywhere else, Friday places it, and the plan shows it. */
export function pinned(_client: QueryClient, input: { id?: number; start?: string; end?: string; kind?: string; from_start?: string | null } | null): void {
  const { id, start, end, kind, from_start } = input ?? {}
  if (typeof id !== "number" || !start || !end || !kind) return
  pending.add((plan) => {
    const at = from_start ?? start
    const it = plan.blocks.find((b) => b.item_id === id && b.start === at)
    if (!it) return plan
    return { ...plan, blocks: plan.blocks.map((b) => (b === it ? { ...b, key: `T${id}@${start}`, start, end, pinned: kind as Block["pinned"] } : b)) }
  })
}

/** What the box knows of a line before Friday answers: its title and due as Friday's own reading of it gives them. */
export type AddHint = { title?: string | null; due?: string | null }

/** A to-do added: in the lists at once, until Friday has read it (18 Dec, the audit for "every action instant": it
 * showed only once Friday answered, seconds with Claude reading it; the phone shows it at once). Its id is below 0,
 * as the phone's (Phone.isSending): the list draws it as being added, not to be opened until it's real
 * (todo/TodoPage SendingRow). An event, a step or a project shows on its own page. */
export function addedStandIn(client: QueryClient, input: Record<string, unknown> | null, hint: AddHint = {}): void {
  const said = (k: string) => (typeof input?.[k] === "string" ? (input[k] as string) : null)
  const title = said("title") ?? hint.title ?? said("text")?.trim() ?? ""
  if (!title || input?.when === "fixed" || input?.parent_id != null || said("preset") === "Project") return
  const due = said("due") ?? hint.due ?? null
  const minutes = typeof input?.duration_min === "number" ? input.duration_min : null
  const standIn = {
    id: -Date.now(), title, status: "todo", when: due ? "window" : "anytime", amount: said("amount") ?? "fixed", preset: said("preset"), area: said("area") || null, due,
    duration_min: minutes, done_min: 0, remaining_min: minutes, long_term: input?.long_term === true, tags: [], series_id: null,
    parent_id: null, notes: "",
  } as unknown as Item
  client.setQueriesData<Item[]>({ queryKey: ["items"] }, (list) => (Array.isArray(list) ? [...list, standIn] : list))
}

// The last actions to show at once (20 Dec, goal 3, the user: "i dont want anything new until you do all of the
// goals"): the Learning card, the comparison question, a rule let win, a step let go on without the late one.
type Learning = Schemas["LearningOut"]
type Questions = Schemas["QuestionsOut"]
type RuleRow = Schemas["RuleOut"]
type Clash = Schemas["RuleClashOut"]

/** Approved or rejected: the suggestion leaves the card at once (learning.py learn_apply, learn_reject). */
export function learnAnswered(client: QueryClient, input: { version?: number } | null): void {
  client.setQueryData<Learning>(["learning"], (l) => (l && (l.suggested as { version?: number } | null)?.version === input?.version ? { ...l, suggested: null } : l))
}

/** Lengths from what you timed, or the hours work slips in, used or not: the offer and Insights' switch at once. */
export function learnModuleSet(client: QueryClient, input: { module?: string; use?: boolean } | null): void {
  const { module, use } = input ?? {}
  if (typeof use !== "boolean") return
  client.setQueryData<Learning>(["learning"], (l) => {
    if (!l) return l
    const part = (x: unknown) => (x && typeof x === "object" ? { ...(x as object), in_use: use } : x)
    if (module === "durations") return { ...l, durations_wanted: use, durations: part(l.durations) } as Learning
    if (module === "energy") return { ...l, energy: l.energy && { ...l.energy, in_use: use, declined: !use } } as Learning
    return l
  })
}

/** Answered (A, B or skip): the question leaves, the next one up. */
export function comparisonAnswered(client: QueryClient, input: { id?: number; answer?: string } | null): void {
  client.setQueryData<Questions>(["questions"], (q) => q && { ...q, comparisons: q.comparisons.filter((c) => c.id !== input?.id) })
}

/** One rule let win over another: both rows say so at once, and the question about them leaves. */
export function ruleWon(client: QueryClient, input: { winner?: string; loser?: string } | null): void {
  const { winner, loser } = input ?? {}
  if (!winner || !loser) return
  const without = (names: string[] | undefined, name: string) => (names ?? []).filter((n) => n !== name)
  client.setQueryData<RuleRow[]>(["rules"], (all) =>
    all?.map((r) =>
      r.name === winner ? { ...r, wins_over: [...without(r.wins_over, loser), loser], gives_way_to: without(r.gives_way_to, loser) }
      : r.name === loser ? { ...r, gives_way_to: [...without(r.gives_way_to, winner), winner], wins_over: without(r.wins_over, winner) }
      : r,
    ),
  )
  const pair = (c: Clash) => (c.rule === winner && c.other === loser) || (c.rule === loser && c.other === winner)
  client.setQueryData<Clash[]>(["rule_clashes"], (all) => all?.filter((c) => !pair(c)))
}

/** What waited for work with no room goes on without it: off its card in the Inbox at once, but for long-term work,
 * which your setting holds back. */
export function goesOnWithout(client: QueryClient, input: { id?: number } | null): void {
  type Late = Schemas["LateItem"]
  const on = (i: Late): Late => (i.item_id === input?.id ? { ...i, waiting: (i.waiting ?? []).filter((w) => w.why === "short_term") } : i)
  client.setQueryData<Status>(["status"], (s) => s && { ...s, decisions: s.decisions?.map((d) => ({ ...d, items: d.items?.map(on) })) })
}
