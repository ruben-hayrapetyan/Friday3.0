// What if: changes staged on the calendar instead of made. While it's on, and only on the Plan page, what you do there
// (add, move or delete an event, once or its whole repeat, move a block, add a to-do, shove, a rule) is kept here
// rather than sent, and the calendar shows the plan with them (`whatif`); Keep makes them all as one change
// (`whatif_keep`). Elsewhere everything saves as usual. An item a staged change makes has no id until it's made: a later change naming it uses a
// placeholder, -(1000 × that change's place + the item's place + 1), as the server resolves them (commands/whatif.py).
//
// Like a calendar app's tentative events, a change shows the moment you make it (`trialView`): a moved block moves, a
// new event appears dashed, a deleted one fades struck through; the planned week replaces that when its answer comes.
// Moves are said against your real plan ("moved from Tue 4pm") for as long as you're trying.

import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { useEffect, useState, useSyncExternalStore } from "react"
import { query, queryBody, type Schemas } from "@/api/client"
import { addDays } from "@/lib/time"
import { asChosen, asKept, type Choice } from "@/plan/choice"

export type Change = Schemas["WhatIfChange"]
type Plan = Schemas["PlanOut"]
type Fixed = Plan["fixed"][number]
type Block = Plan["blocks"][number]

const STAGED = new Set<string>(["add", "edit", "series_add", "series_edit", "series_delete", "shove", "rule_add", "pin", "unpin", "day_override", "skip", "drop", "repeat", "event_choice", "event_keep"])
// What you'll do in one event's time: one answer each, so a new one takes the last one's place.
const CHOICES = new Set(["event_choice", "event_keep"])
const ID_KEYS = new Set(["id", "item_id", "depends_on_id", "ids"])
// A whole repeat's `id` is the repeat's own number, never an item's.
const OF_A_REPEAT = new Set(["series_edit", "series_delete"])
// What can't be tried is held back while trying, never saved under "Nothing is saved" (23 Dec, the audit). What
// happened (done, a timer, a meal) isn't a try, and is saved. Each: what it is, and what to do after.
const A_BREAK = ["a break", "change your breaks"]
const HELD_BACK: Record<string, string[]> = {
  vacation_add: A_BREAK,
  vacation_edit: A_BREAK,
  vacation_delete: A_BREAK,
  event_optional: ["making an event optional", "choose whether work may take its time"],
  event_hold: ["giving an event’s time to a to-do", "pick the to-do"],
  event_category: ["another category", "change it"],
  event_calendar: ["moving an event to another calendar", "move it"],
  series_end: ["another end for a repeat", "change when it ends"],
  unshove: ["giving kept time back to work", "give it back"],
  pace: ["another pace", "change your pace"],
  late_accept: ["leaving work late", "leave it late"],
  other_way_pick: ["another way to plan the week", "pick it"],
}
const REPLACED = /a newer try replaced this one/i // commands/whatif.py REPLACED: stopped by another window's try
const PLACE = 1000
export const SPAN_DAYS = 21 // the trial is planned from yesterday this many days on, so moving around the weeks needs no new try
const SETTLE_MS = 350 // changes made within this of each other are planned once

interface State {
  on: boolean
  here: boolean // the Plan page is showing: only there is a change staged
  panel: boolean // the changes panel is open
  changes: Change[]
  groups: number[] // beside each change, the drag or edit it came with: those of one number go together (⌘Z)
  made: number[][] // the items each change made in the latest answer, as the trial calendar shows them
  answer: { changes: Change[]; out: Schemas["WhatIfOut"] } | null // the latest answer, and the changes it answered
  keeping: number // how many of the first changes are being kept now; 0, none
}

let state: State = { on: false, here: false, panel: true, changes: [], groups: [], made: [], answer: null, keeping: 0 }
let group = 0 // the last number given
const listeners = new Set<() => void>()

function set(next: Partial<State>) {
  state = { ...state, ...next }
  for (const listener of listeners) listener()
}

export const placeholder = (change: number, item = 0) => -(PLACE * change + item + 1)

/** A placeholder's change and the item's place in it. */
const placed = (id: number): [number, number] => [Math.floor((-id - 1) / PLACE), (-id - 1) % PLACE]

/** An input with each item it names put as `as` says. */
function naming(value: unknown, as: (id: number) => number, key = ""): unknown {
  if (Array.isArray(value)) return value.map((v) => naming(v, as, key))
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, naming(v, as, k)]))
  return ID_KEYS.has(key) && typeof value === "number" ? as(value) : value
}

function renamed(c: Change, as: (id: number) => number): Change {
  return OF_A_REPEAT.has(c.command) ? c : { ...c, input: naming(c.input, as) as Record<string, never> }
}

/** A change as it's kept here: an item another change made by its placeholder, and never taken off its calendar for
 * real while trying (`from_calendar`). */
function asStaged(command: string, input: Record<string, unknown>): Change {
  const { from_calendar: _, ...rest } = input
  return renamed({ command: command as Change["command"], input: rest as Record<string, never> }, (id) => {
    const change = id < 0 ? -1 : state.made.findIndex((ids) => ids.includes(id))
    return change < 0 ? id : placeholder(change, state.made[change].indexOf(id))
  })
}

/** Whether it names an item one of the changes `gone` made. */
function names(c: Change, gone: Set<number>): boolean {
  let found = false
  renamed(c, (id) => {
    if (id < 0 && gone.has(placed(id)[0])) found = true
    return id
  })
  return found
}

/** The place of the last choice tried for an event's time; -1, none. */
function choiceAt(id: number): number {
  const its = (asStaged("event_choice", { id }).input as { id?: number }).id // one a tried change made, by its placeholder
  return state.changes.map((c) => CHOICES.has(c.command) && (c.input as { id?: number }).id === its).lastIndexOf(true)
}

export const whatIf = {
  get: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => void listeners.delete(listener)
  },
  start: () => {
    set({ on: true, panel: true, changes: [], groups: [], made: [], answer: null })
    // the plan without your changes, made now, so the first change tried plans once, not twice (20 Nov: 22 s on a
    // user's week); nothing is shown from it, and a failure only means the first try makes it itself
    query("whatif_ready").catch(() => undefined)
  },
  stop: () => set({ on: false, changes: [], groups: [], made: [], answer: null }),
  here: (here: boolean) => set({ here }),
  showPanel: (panel: boolean) => set({ panel }),
  /** Whether this command is staged rather than sent. */
  stages: (name: string) => state.on && state.here && STAGED.has(name),
  /** Why this command isn't sent while trying, when it can't be tried; null, send it. */
  holdsBack: (name: string): string | null => {
    const held = state.on && state.here ? HELD_BACK[name] : undefined
    return held ? `What if can’t try ${held[0]}. Keep or discard what you’re trying, then ${held[1]}.` : null
  },
  /** Try a change; the change as it's kept here. */
  stage(command: string, input: Record<string, unknown>): Change {
    const change = asStaged(command, input)
    const at = CHOICES.has(command) ? choiceAt(input.id as number) : -1
    if (at >= state.keeping && at >= 0) set({ changes: state.changes.map((c, i) => (i === at ? change : c)) })
    else set({ changes: [...state.changes, change], groups: [...state.groups, ++group] })
    return change
  },
  /** What's tried for an event's time: a choice, null for left to Friday, undefined for nothing tried. */
  triedChoice(id: number): Choice | null | undefined {
    const c = state.changes[choiceAt(id)]
    if (!c) return undefined
    const input = c.input as { choice?: Choice; going?: boolean }
    return c.command === "event_choice" ? input.choice : input.going === false ? null : "going"
  },
  /** The length tried for an item, when one is (24 Dec, the audit: its card went back to the real one while it was
   * still being tried). */
  triedLength(id: number): number | undefined {
    if (!state.on || !state.here) return undefined
    const its = (asStaged("edit", { id }).input as { id?: number }).id
    const edits = state.changes.filter((c) => c.command === "edit").map((c) => c.input as { id?: number; duration_min?: number | null })
    return [...edits].reverse().find((e) => e.id === its && e.duration_min != null)?.duration_min ?? undefined
  },
  /** An event's choice put back to what it really is: nothing left to try of it. Whether that could be done: not once
   * it's on its way to being kept. */
  untryChoice(id: number): boolean {
    const at = choiceAt(id)
    if (at < 0 || at < state.keeping) return false
    whatIf.remove(at)
    return true
  },
  /** A change put another way: a tried event's drawer saved again, which stays the one change it was. */
  replace(at: number, input: Record<string, unknown>) {
    if (at < state.keeping) return // on its way
    set({ changes: state.changes.map((c, i) => (i === at ? asStaged(c.command, input) : c)) })
  },
  /** Taken out, with every later change to what it made (23 Dec, the audit: its move went to the next change's item
   * instead); the placeholders of those left point as many places earlier. */
  remove(at: number) {
    if (at < state.keeping || at >= state.changes.length) return
    const gone = new Set([at])
    for (const [i, c] of state.changes.entries()) if (i > at && names(c, gone)) gone.add(i)
    const earlier = (id: number) => (id < 0 ? id + PLACE * [...gone].filter((g) => g < placed(id)[0]).length : id)
    set({
      changes: state.changes.filter((_, i) => !gone.has(i)).map((c) => renamed(c, earlier)),
      groups: state.groups.filter((_, i) => !gone.has(i)),
      made: state.made.filter((_, i) => !gone.has(i)),
    })
  },
  /** The changes tried from this place on were one drag or edit, so ⌘Z takes them back together (24 Dec, the audit: a
   * block stretched is its new length and its new place, and only the place went). */
  together(from: number) {
    const one = state.groups[from]
    if (one !== undefined) set({ groups: state.groups.map((g, i) => (i > from ? one : g)) })
  },
  /** ⌘Z while trying: the last change taken back, with those made together with it, never one of your real ones. */
  undoLast(): boolean {
    const last = state.groups.at(-1)
    if (last === undefined) return false
    for (let at = state.changes.length - 1; at >= state.keeping && state.groups[at] === last; at--) whatIf.remove(at)
    return true
  },
  /** Changes tried together taken back together (Ask's Undo), the last first; how many were still there. One put another
   * way since is a change of your own by then, and stays. */
  takeBack(changes: Change[]): number {
    const before = state.changes.length
    for (const change of [...changes].reverse()) {
      const at = state.changes.map((c) => JSON.stringify(c)).lastIndexOf(JSON.stringify(change))
      if (at >= 0) whatIf.remove(at)
    }
    return before - state.changes.length
  },
  /** Make the changes real, by `send`, which answers with the items each one made, or null when refused. One at a time
   * (23 Dec, the audit: Keep pressed twice made everything twice); a change tried while they're on their way is still
   * being tried after, naming what was kept by the number it has now. */
  async keep(send: (changes: Change[]) => Promise<number[][] | null>): Promise<void> {
    if (state.keeping || !state.changes.length) return
    const sent = state.changes
    set({ keeping: sent.length })
    try {
      const made = await send(sent)
      if (!made || leading(sent, state.changes) < sent.length) return // refused, or What if was left meanwhile
      const real = (id: number) => {
        if (id >= 0) return id
        const [change, item] = placed(id)
        return change < sent.length ? (made[change]?.[item] ?? 0) : id + PLACE * sent.length
      }
      const rest = state.changes.slice(sent.length).map((c) => renamed(c, real))
      if (rest.length) set({ changes: rest, groups: state.groups.slice(sent.length), made: [], answer: null })
      else whatIf.stop()
    } finally {
      set({ keeping: 0 })
    }
  },
  /** The change that made this item (a tried event), if one did. */
  madeBy(id: number | null | undefined): number | null {
    if (id == null) return null
    if (id < 0) return placed(id)[0] < state.changes.length ? placed(id)[0] : null
    const at = state.made.findIndex((ids) => ids.includes(id))
    return at >= 0 ? at : null
  },
  /** The change this event is, all of it, to put another way or take out: an `add` that made only this, or one named by
   * its own place (the panel's pencil, or drawn before its answer). One time of a repeat a change made is not: what's
   * done to it is a change of its own, and the drawer asks which times (24 Dec, the audit: moving one Wednesday moved
   * or lost all the others). */
  ownOf(id: number | null | undefined): number | null {
    const at = whatIf.madeBy(id)
    if (at === null || state.changes[at].command !== "add") return null
    return id === placeholder(at) || (state.made[at]?.length ?? 0) <= 1 ? at : null
  },
  /** The last change that moved or changed this item of yours, in the latest answer: whose repeat it's a time of, when
   * that repeat is only being tried (an event of yours made to repeat). */
  touchedBy(id: number | null | undefined): number | null {
    if (id == null || !state.answer) return null
    const still = leading(state.answer.changes, state.changes)
    const at = state.answer.out.changes.slice(0, still).map((c) => !!c.changed?.includes(id)).lastIndexOf(true)
    return at >= 0 ? at : null
  },
  learned(changes: Change[], out: Schemas["WhatIfOut"]) {
    if (!state.on) return
    const current = leading(changes, state.changes) === changes.length // one to changes since taken out, moved on or kept says nothing of these
    set({ ...(current ? { made: out.changes.map((c) => c.created ?? []) } : {}), answer: { changes, out } })
  },
}

export function useWhatIf(): State {
  return useSyncExternalStore(whatIf.subscribe, whatIf.get)
}

/** What the calendar shows of a tried change: made by one (dashed), changed by one (outlined), or deleted (faded). */
export interface Tried {
  made: Set<number>
  changed: Set<number>
  gone: Set<number>
  goneBy: Map<number, number> // item → the place of the change that deleted it, to bring it back
  moved: Map<string, string> // a to-do's first block still ahead, by its key → where that was in your plan
  pending: boolean // changes staged since the last answer: drawn as tried, the week around them not planned yet
}
export type TrialPlan = Plan & { tried?: Tried }

export function useSettled<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(timer)
  }, [value, ms])
  return settled
}

/** The staged changes tried: the calendar with them and what they cost. Planned again only when they change. */
export function useTrial(today: string) {
  const w = useWhatIf()
  const changes = useSettled(w.changes, SETTLE_MS)
  const start = `${addDays(today, -1)}T00:00`
  const end = `${addDays(today, SPAN_DAYS)}T00:00`
  const q = useQuery({
    queryKey: ["whatif", changes, start, end],
    // drawn as the calendar draws (plan/shown.ts); let go once the changes are others, so going back to these asks again
    // (23 Dec, the audit: taking back a change just tried left "a newer try replaced this one" and nothing on its way)
    queryFn: ({ signal }) => queryBody("whatif", { changes, start, end, with_hidden: true }, signal),
    enabled: w.on && changes.length > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    // stopped by another window's try: asked again by itself, each time a while later so one of the two gets done
    retry: (failed, error) => failed < 4 && REPLACED.test(error.message),
    retryDelay: (failed) => 2000 * 2 ** failed,
  })
  useEffect(() => {
    if (q.data && !q.isPlaceholderData) whatIf.learned(changes, q.data)
  }, [q.data, q.isPlaceholderData, changes])
  // The latest answer stands for the changes it answered that are still as they were, in order.
  const answered = w.answer ? leading(w.answer.changes, w.changes) : 0
  const planning = w.changes.length > 0 && answered < w.changes.length && !q.isError
  return { out: w.answer?.out, answered, planning, error: q.error, refetch: q.refetch, start, end }
}

/** How many of the first changes are the same in both. */
export function leading(a: Change[], b: Change[]): number {
  let n = 0
  while (n < a.length && n < b.length && JSON.stringify(a[n]) === JSON.stringify(b[n])) n += 1
  return n
}

/** The part of a plan in [start, end). */
export function within(plan: Plan, start: string, end: string): Plan {
  const overlaps = (x: { start?: string | null; end?: string | null }) => !!x.start && !!x.end && x.start < end && x.end > start
  return {
    ...plan,
    blocks: plan.blocks.filter(overlaps),
    fixed: plan.fixed.filter(overlaps),
    sessions: (plan.sessions ?? []).filter(overlaps),
    day_hours: Object.fromEntries(Object.entries(plan.day_hours).filter(([d]) => d >= start.slice(0, 10) && d < end.slice(0, 10))),
  }
}

const firsts = (blocks: Block[]) => {
  const out = new Map<number, Block>()
  for (const b of [...blocks].sort((a, c) => a.start.localeCompare(c.start))) if (!out.has(b.item_id)) out.set(b.item_id, b)
  return out
}

/** The trial's part of the calendar: planned from yesterday three weeks on. Outside it, your real days stay as they
 * are (23 Dec, the audit: January was drawn empty), but for the events the changes made or moved, which the answer has
 * however far off they are (24 Dec, the audit: "dentist nov 20 2pm" was on no day; a repeat moved from Tuesdays went
 * back to them after three weeks). */
function joined(real: Plan, trial: Plan, range: Range | undefined, touched: number[]): Plan {
  if (!range) return trial
  const outside = (x: { start?: string | null; end?: string | null }) => !inside(x, range)
  const has = new Set([...trial.fixed.map((f) => f.id), ...touched])
  const days = Object.entries(real.day_hours).filter(([d]) => d < range.start.slice(0, 10) || d >= range.end.slice(0, 10))
  return {
    ...trial,
    blocks: [...trial.blocks, ...real.blocks.filter(outside)],
    fixed: [...trial.fixed, ...real.fixed.filter((f) => outside(f) && !has.has(f.id))],
    sessions: [...(trial.sessions ?? []), ...(real.sessions ?? []).filter(outside)],
    day_hours: { ...Object.fromEntries(days), ...trial.day_hours },
  }
}

type Range = { start: string; end: string }
const inside = (x: { start?: string | null; end?: string | null }, r: Range) => !!x.start && !!x.end && x.start < r.end && x.end > r.start

/** The calendar while trying: the latest answer (or your plan, before the first), with the changes made since drawn
 * at once, deleted events kept faded, and each block that moved said against your plan. `range` is what the answer
 * planned, and `was` your real plan of those same days (null while it's read), so "moved from" compares like with like
 * whatever week is on screen (23 Dec, the audit: next week's page said every daily task had moved). */
export function trialView(real: Plan, answer: Schemas["WhatIfOut"] | undefined, changes: Change[], answered: number, { range, was }: { range?: Range; was?: Plan | null } = {}): TrialPlan {
  const done = answer && answered > 0 ? answer : undefined
  const base: Plan = done ? joined(real, done.plan, range, done.changes.flatMap((c) => c.changed ?? [])) : real
  const made = new Set<number>()
  const changed = new Set<number>()
  const goneBy = new Map<number, number>()
  const leave = (id: number, change: number) => void (goneBy.has(id) || goneBy.set(id, change))
  for (const [i, c] of (answer?.changes ?? []).entries()) {
    if (i >= answered) break
    for (const id of c.created ?? []) made.add(id)
    for (const id of c.changed ?? []) changed.add(id)
  }
  // What the answer made for changes since put another way or taken out isn't there any more (an event moved in its
  // drawer was drawn twice: where the answer had it, and where you put it).
  const stale = new Set((answer?.changes ?? []).slice(answered).flatMap((c) => c.created ?? []))
  let fixed: Fixed[] = base.fixed.filter((f) => !stale.has(f.id))
  let blocks: Block[] = base.blocks.filter((b) => !stale.has(b.item_id))
  const planned = new Set(done?.plan.fixed.map((f) => f.id))
  /** An item a tried change made, as the calendar draws it now: the answer's, or where it was drawn before one. */
  const shownAs = (id: number) => {
    if (id >= 0) return id
    const [change, item] = placed(id)
    return (change < answered ? answer?.changes[change]?.created?.[item] : undefined) ?? id
  }
  const known = (id: number) => fixed.find((f) => f.id === id) ?? real.fixed.find((f) => f.id === id) ?? was?.fixed.find((f) => f.id === id)
  for (const [i, c] of changes.entries()) {
    const input = c.input as Record<string, unknown>
    const id = typeof input.id === "number" ? (OF_A_REPEAT.has(c.command) ? input.id : shownAs(input.id)) : null
    if ((c.command === "drop" || c.command === "skip") && id !== null) leave(id, i)
    if (CHOICES.has(c.command) && id !== null) {
      changed.add(id)
      const chosen = (f: Fixed) => (c.command === "event_choice" ? asChosen(f, input.choice) : asKept(f, input.going !== false))
      if (i >= answered) fixed = fixed.map((f) => (f.id === id ? chosen(f) : f))
    }
    if (c.command === "series_delete") {
      const from = typeof input.from_id === "number" ? (known(input.from_id)?.start ?? "9999") : null // from that time on, or every one still to do
      for (const f of [...real.fixed, ...(was?.fixed ?? [])]) if (f.series_id === id && (from === null ? f.status === "todo" : !!f.start && f.start >= from)) leave(f.id, i)
    }
    const at = typeof input.start === "string" && typeof input.end === "string" ? { start: input.start, end: input.end } : null
    // Drawn as you made it when it isn't planned yet, or is further off than the answer goes.
    const drawn = i >= answered || (!!range && !!at && !inside(at, range))
    if (c.command === "add" && input.when === "fixed" && at && drawn) {
      const shown = shownAs(placeholder(i))
      made.add(shown)
      if (!fixed.some((f) => f.id === shown)) fixed.push({ ...EMPTY_EVENT, id: shown, title: String(input.title ?? "New event"), ...at, color: (input.color as string | null) ?? null } as unknown as Fixed)
    } else if (c.command === "edit" && id !== null) {
      changed.add(id)
      const now = pick(input, ["title", "start", "end", "color"])
      if (i >= answered || !planned.has(id)) fixed = fixed.map((f) => (f.id === id ? { ...f, ...now } : f))
      const from = drawn && at && !fixed.some((f) => f.id === id) ? known(id) : undefined // moved here from a day not on this page
      if (from) fixed = [...fixed, { ...from, ...now }]
    } else if (c.command === "pin" && id !== null && at) {
      changed.add(id)
      const from = input.from_start
      const theirs = (b: Block) => b.item_id === id && (from === undefined || b.start === from) && (i >= answered || (!!range && !inside(b, range)))
      // one answered and moved into the days it planned is drawn there by the answer
      blocks = blocks.filter((b) => drawn || !theirs(b)).map((b) => (theirs(b) ? { ...b, ...at } : b))
    }
  }
  // A deleted event the answer no longer has stays where it was, faded, so you see what went.
  const shown = new Set(fixed.map((f) => f.id))
  fixed = [...fixed, ...real.fixed.filter((f) => goneBy.has(f.id) && !shown.has(f.id))]
  // Moved: its first block still ahead is somewhere else than in your real plan of the same days.
  const ahead = (bs: Block[]) => firsts(bs.filter((b) => !b.state && (!done || !range || inside(b, range))))
  const before = ahead((done ? (was === undefined ? real : was) : real)?.blocks ?? [])
  const moved = new Map<string, string>()
  for (const [item, now] of ahead(blocks)) {
    const from = before.get(item)?.start
    if (from && from !== now.start) moved.set(now.key, from)
  }
  return { ...base, fixed, blocks, tried: { made, changed, gone: new Set(goneBy.keys()), goneBy, moved, pending: answered < changes.length } }
}

const pick = (input: Record<string, unknown>, keys: string[]) => Object.fromEntries(keys.filter((k) => input[k] !== undefined).map((k) => [k, input[k]]))

const EMPTY_EVENT = {
  preset: "Event",
  area: null,
  tags: [],
  parent_id: null,
  when: "fixed",
  release: null,
  due: null,
  amount: "fixed",
  duration_min: null,
  firmness: "soft",
  status: "todo",
  event_kind: "other",
  blocks_time: true,
  notes: "",
}
