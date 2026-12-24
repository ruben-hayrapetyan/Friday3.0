// What a finished drag does (DESIGN §18.4): a block or a to-do row dropped on the calendar is pinned there
// (preferred, or locked with Shift); a block dropped on the to-do pane is unpinned; a selection opens its menu.
// Resizing a block pins it with its new length. Dropped on a whole day (a month cell, the mini month, a day's
// header) it is due that day instead, at the time it had or 23:59 (as personal's Deadlines.swift).
// A block picked with others (plan/picks.ts) takes them along: all move by as much, all are due that day (the events
// among them go there), or all go back to Friday. An event dragged gives it a new time, or a new day when let go on
// one; its edge, a new start or end; either is saved as typing its time saves it.

import { type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useCallback } from "react"
import type { Block, Item } from "@/api/client"
import type { Drag } from "@/components/calendar/useDrag"
import { type Toast, useToast } from "@/components/Toasts"
import { clock, weekday } from "@/lib/format"
import { fromMin, toMin } from "@/lib/time"
import { placedByHand } from "@/plan/glide"
import { pending } from "@/plan/pending"
import { inARow, itemsOf, type Pick, picks, shifted } from "@/plan/picks"
import { whatIf } from "@/whatif/store"
import { asOne, runCommand, takeBack, undoAll } from "./useCommand"
import { undoes } from "./useKeys"

export interface Selection {
  start: string
  end: string
  x: number
  y: number
}

/** Show a pinned block where it was dropped until a plan has the pin (plan/pending.ts). */
export function moveBlock(_client: QueryClient, key: string, start: string, end: string, kind: Block["pinned"]): void {
  const item = /^T(\d+)@/.exec(key)
  if (item) placedByHand(Number(item[1])) // it's where you let go: it doesn't slide there (plan/glide.ts)
  pending.add((plan) => ({
    ...plan,
    // The key names the start, so the moved block gets a new one and stays selectable by it.
    blocks: plan.blocks.map((b) => (b.key === key ? { ...b, key: `T${b.item_id}@${start}`, start, end, pinned: kind } : b)),
  }))
}

/** Show an event you added or retimed in the drawer where you put it until the server's plan arrives: a new one
 * appeared only when the calendar refreshed, after the drawer had closed (27 Oct). */
export function placeEvent(_client: QueryClient, given: object | null, paint: Paint = {}): void {
  const input = (given ?? {}) as Record<string, unknown>
  const { id, start, end } = input
  if (id === undefined && (typeof start !== "string" || typeof end !== "string" || input.when !== "fixed")) return
  const fields = Object.fromEntries(["title", "start", "end", "color", "notes", "location", "blocks_time"].filter((k) => input[k] !== undefined).map((k) => [k, input[k]]))
  // A new event wears its category's paint or its calendar's from the moment it's made, not gray until the plan has
  // it (28 Oct: "it added in as gray").
  const made = { ...NEW_EVENT, id: -Date.now(), ...paint, ...fields } as unknown as Item
  pending.add((plan) => {
    if (typeof id === "number") return { ...plan, fixed: plan.fixed.map((f) => (f.id === id ? { ...f, ...fields } : f)) }
    // Until the plan has the event itself: then it's there twice for a moment, so the stand-in steps aside.
    if (plan.fixed.some((f) => f.title === made.title && f.start === made.start && f.end === made.end)) return plan
    return { ...plan, fixed: [...plan.fixed, made] }
  })
}

/** An event's new time, saved as the drawer saves it (this time only, for a repeat; back to its calendar if it saves
 * there), shown at once where you put it. */
export function retimeEvent(client: QueryClient, toast: (t: Toast) => void, id: number, title: string, span: { start: string; end: string }) {
  return runCommand(client, toast, "edit", { id, start: span.start, end: span.end }, {
    optimistic: (c) => placeEvent(c, { id, ...span }),
    label: () => `${title}: ${clock(span.start)}–${clock(span.end)}`,
  })
}

/** The time a dragged event, or its dragged edge, gives it (29 Oct: "drag events as well to different places if they
 * moved"): where it was let go on the calendar; on a whole day (a month cell, a day's header), that day at the same
 * time. Null when let go off the calendar, on the to-do list, or where it was. */
export function eventDrop(drag: Drag): { start: string; end: string } | null {
  if (!drag.event || !drag.moved || !["move", "resize", "resize-top"].includes(drag.kind)) return null
  if (drag.over === "day" && drag.day && drag.kind === "move") {
    const start = toMin(`${drag.day}T${fromMin(drag.start).slice(11, 16)}`)
    return start === drag.start ? null : { start: fromMin(start), end: fromMin(start + drag.end - drag.start) }
  }
  if (drag.over !== "calendar" || !drag.at) return null
  if (drag.at.start === drag.start && drag.at.end === drag.end) return null
  return { start: fromMin(drag.at.start), end: fromMin(drag.at.end) }
}

/** What a new event will wear, known before the server answers. */
export interface Paint {
  category_color?: string | null
  calendar_color?: string | null
}

const NEW_EVENT = { preset: "Event", area: null, tags: [], when: "fixed", status: "todo", event_kind: "other", blocks_time: true, notes: "" }

/** The due a task gets when dropped on a day: that day at the time it was due, or 23:59. */
export function dueOn(day: string, was: string | null | undefined): string {
  return `${day}T${was && was.length >= 16 ? was.slice(11, 16) : "23:59"}`
}

function knownDue(client: QueryClient, id: number): string | null | undefined {
  for (const [, items] of client.getQueriesData<Item[]>({ queryKey: ["items"] })) {
    const found = Array.isArray(items) ? items.find((i) => i.id === id) : undefined
    if (found) return found.due
  }
  return undefined
}

type Placed = { key: string; itemId: number; start: string; end: string }

/** A block given another time: dragged, stretched by an edge, or its time typed over (plan/Grid.tsx). It's pinned
 * there, and a new length changes a fixed-length item's length by as much. Drawn at once and one change, with one Undo
 * (23 Dec, the audit: the length was saved first, as a change of its own, so the block fell back until Friday had
 * answered and ⌘Z took back only the pin). Whether it went through. */
export async function retimeBlock(client: QueryClient, toast: (t: Toast) => void, block: Placed, span: { start: string; end: string }, kind: "preferred" | "locked"): Promise<boolean> {
  const { key, itemId: id } = block
  const { start, end } = span
  const by = toMin(end) - toMin(start) - (toMin(block.end) - toMin(block.start))
  const item = client.getQueryData<Item[]>(["items"])?.find((i) => i.id === id)
  const length = by && item?.amount === "fixed" && item.duration_min != null ? Math.max(15, item.duration_min + by) : null
  const pin = { id, start, end, kind, from_start: block.start, from_end: block.end }
  if (length === null) return !!(await runCommand(client, toast, "pin", pin, { optimistic: (c) => moveBlock(c, key, start, end, kind) }))
  const drawn = pending.collect(() => moveBlock(client, key, start, end, kind))
  const ids = await asOne(async () => {
    const longer = await runCommand(client, toast, "edit", { id, duration_min: length }, { part: true })
    const pinned = longer && (await runCommand(client, toast, "pin", pin, { part: true }))
    const sent = [longer, pinned].flatMap((out) => out?.command_id ?? [])
    if (pinned) return pending.settle(drawn, (pinned as { generation?: number | null }).generation ?? 0), sent
    pending.drop(drawn) // refused, and it said why: back where it was, at its old length
    if (sent.length) await takeBack(client, sent)
    return []
  })
  if (ids.length) toast({ message: "Pinned", action: { label: "Undo", run: () => undoAll(client, toast, ids) } })
  return ids.length > 0
}

/** "3", or "2 of 3" when only some went through (23 Dec, the audit: "Moved 3 later" beside the one refused). */
const counted = (n: number, of: number) => (n === of ? `${n}` : `${n} of ${of}`)

// Moves are sent one after another, in the order they were made (27 Oct: two quick presses of ↓ sent their pins at
// once; the second, answered first, was then replaced by the first's, and the block stayed a quarter hour short).
let moving: Promise<unknown> = Promise.resolve()

/** `run` once every move made before it has been answered. */
export function inOrder<T>(run: () => Promise<T>): Promise<T> {
  const next = moving.then(run, run)
  moving = next.catch(() => undefined)
  return next
}

/** Every picked block and event moved `by` minutes together: a block pinned where it lands, as dragging it pins it
 * (locked if it was, or with Shift), an event retimed as typing its time does. All of them move on the calendar at
 * once; the changes are then made one by one, in an order where no new pin replaces a block not moved yet, and come
 * back as one change with one Undo. The picks follow, so they can be moved again. */
export async function moveGroup(client: QueryClient, toast: (t: Toast) => void, list: Pick[], by: number, locked = false): Promise<void> {
  if (!by || !list.length) return
  const moved = shifted(list, by).map((p) => ({ ...p, pinned: p.event ? undefined : locked || p.pinned === "locked" ? ("locked" as const) : ("preferred" as const) }))
  picks.set(moved.map(({ from: _, ...p }) => p))
  const drawn = moved.map((p) =>
    pending.collect(() => (p.event ? placeEvent(client, { id: p.itemId, start: p.start, end: p.end }) : moveBlock(client, p.from.key, p.start, p.end, p.pinned ?? "preferred"))),
  )
  const ids = await asOne(() => inOrder(() => sendMoves(client, toast, moved, drawn)))
  if (ids.length) toast({ message: `Moved ${counted(ids.length, list.length)} ${by < 0 ? "earlier" : "later"}. ${undoes(client)}`, action: { label: "Undo", run: () => undoAll(client, toast, ids) } })
}

async function sendMoves(client: QueryClient, toast: (t: Toast) => void, moved: (Pick & { from: Pick })[], drawn: number[][]): Promise<number[]> {
  const ids: number[] = []
  for (const [n, p] of moved.entries()) {
    const out = p.event
      ? await runCommand(client, toast, "edit", { id: p.itemId, start: p.start, end: p.end }, { part: true })
      : await runCommand(client, toast, "pin", { id: p.itemId, start: p.start, end: p.end, kind: p.pinned ?? "preferred", from_start: p.from.start, from_end: p.from.end }, { part: true })
    if (!out) {
      drawn.slice(n).forEach((d) => pending.drop(d)) // that one failed and said why: the rest stay where they are
      const stayed = new Map(moved.slice(n).map((m) => [m.key, m.from]))
      picks.set(picks.get().map((q) => stayed.get(q.key) ?? q)) // and their picks with them
      break
    }
    pending.settle(drawn[n], (out as { generation?: number | null }).generation ?? 0)
    if (out.command_id != null) ids.push(out.command_id)
  }
  return ids
}

/** The event a task was just pinned over, if one keeps work off that time and isn't already for a task: the time the
 * event holds may be the task's ("A4dd" is when you write "CS A4 Design Doc", 27 Oct), so Friday asks. */
export function eventUnder(client: QueryClient, start: string, end: string): Item | null {
  for (const [, plan] of client.getQueriesData<{ fixed?: Item[] }>({ queryKey: ["plan"] })) {
    // not a calendar you hid: it isn't named outside the calendar (plan/shown.ts)
    const found = plan?.fixed?.find((f) => f.start && f.end && f.start < end && f.end > start && !f.left_out && !f.holds && f.event_kind !== "shove" && !f.gives_way_to && !f.hidden_calendar)
    if (found) return found
  }
  return null
}

/** Pinned over an event: ask whether the event's time is for the task, and say so with a yes. */
function askHolds(client: QueryClient, toast: (t: Toast) => void, itemId: number, title: string, start: string, end: string): void {
  if (whatIf.holdsBack("event_hold")) return // while trying, its Yes could only be refused (24 Dec, the audit)
  const event = eventUnder(client, start, end)
  if (!event) return
  toast({
    message: `${title} is over ${event.title}. Is ${event.title} time for it?`,
    action: { label: "Yes", run: () => void runCommand(client, toast, "event_hold", { id: event.id, task_id: itemId }, { label: (o) => o.result.message }) },
  })
}

/** The picked blocks' tasks each due on `day`, or each left to Friday again (their pins taken off). The picked events
 * go to that day at their own time, as one alone does (24 Dec, the audit: they stayed, without a word). */
async function groupTo(client: QueryClient, toast: (t: Toast) => void, list: Pick[], day: string | null): Promise<void> {
  const tasks = itemsOf(day ? list : list.filter((p) => p.pinned), true)
  const events = day ? onDay(list, day) : []
  const drawn = events.map((p) => pending.collect(() => placeEvent(client, { id: p.itemId, start: p.start, end: p.end })))
  const at = new Map(events.map(({ from: _, ...p }) => [p.key, p]))
  if (events.length) picks.set(picks.get().map((q) => at.get(q.key) ?? q))
  let went: number[] = []
  const ids = await asOne(async () => {
    const each = await sendEach(tasks, (id) =>
      day
        ? runCommand(client, toast, "edit", { id, due: dueOn(day, knownDue(client, id)) }, { part: true })
        : runCommand(client, toast, "unpin", { id }, { part: true }),
    )
    went = await inOrder(() =>
      sendEach(events, async (p, n) => {
        const out = await runCommand(client, toast, "edit", { id: p.itemId, start: p.start, end: p.end }, { part: true })
        if (out) return pending.settle(drawn[n], (out as { generation?: number | null }).generation ?? 0), out
        pending.drop(drawn[n]) // refused, and it said why: back where it was, its pick with it
        picks.set(picks.get().map((q) => (q.key === p.key ? p.from : q)))
        return undefined
      }),
    )
    return [...each, ...went]
  })
  const due = counted(ids.length - went.length, tasks.length)
  const moved = counted(went.length, events.length)
  const to = day ? `${weekday(day)} ${Number(day.slice(8, 10))}` : ""
  const said = !day ? `Friday decides ${due} again` : !tasks.length ? `${moved} moved to ${to}` : `${due} due ${to}${events.length ? `, ${moved} moved there` : ""}`
  if (ids.length) toast({ message: `${said}. ${undoes(client)}`, action: { label: "Undo", run: () => undoAll(client, toast, ids) } })
  if (!day) picks.clear()
}

/** The picked events that aren't on `day` yet, each there at its own time. */
function onDay(list: Pick[], day: string): (Pick & { from: Pick })[] {
  return list
    .filter((p) => p.event && !p.start.startsWith(day))
    .map((p) => {
      const start = `${day}T${p.start.slice(11, 16)}`
      return { ...p, start, end: fromMin(toMin(start) + toMin(p.end) - toMin(p.start)), from: p }
    })
}

/** One command for each, one after another; the ids of those that went through. */
async function sendEach<T>(list: T[], send: (it: T, n: number) => Promise<{ command_id: number | null } | undefined>): Promise<number[]> {
  const ids: number[] = []
  for (const [n, it] of list.entries()) {
    const out = await send(it, n)
    if (out?.command_id != null) ids.push(out.command_id)
  }
  return ids
}

/** The same, as one change. */
const eachOf = <T,>(list: T[], send: Parameters<typeof sendEach<T>>[1]) => asOne(() => sendEach(list, send))

/** To-do rows picked together in the drawer and dropped: on a day, all due that day; on the calendar, pinned one
 * after another from where they were let go. */
async function dropRows(client: QueryClient, toast: (t: Toast) => void, drag: Drag): Promise<void> {
  const rows = drag.rows ?? []
  const day = drag.over === "day" ? drag.day : null
  if (!day && !(drag.over === "calendar" && drag.at)) return
  const kind = drag.locked ? "locked" : "preferred"
  const placed = drag.at ? inARow(rows, drag.at.start) : []
  const ids = await eachOf(rows, (r, n) =>
    day
      ? runCommand(client, toast, "edit", { id: r.id, due: dueOn(day, knownDue(client, r.id)) }, { part: true })
      : runCommand(client, toast, "pin", { id: r.id, start: placed[n].start, end: placed[n].end, kind }, { part: true }),
  )
  const went = counted(ids.length, rows.length)
  const said = day ? `${went} due ${weekday(day)} ${Number(day.slice(8, 10))}` : `Planned ${went} one after another`
  if (ids.length) toast({ message: `${said}. ${undoes(client)}`, action: { label: "Undo", run: () => undoAll(client, toast, ids) } })
}

export function useDrop(onSelection: (selection: Selection) => void): (drag: Drag) => void {
  const client = useQueryClient()
  const toast = useToast()
  return useCallback(
    async (drag: Drag) => {
      if (!drag.moved) return
      if (drag.kind === "select") {
        if (drag.at) onSelection({ start: fromMin(drag.at.start), end: fromMin(drag.at.end), x: drag.x, y: drag.y })
        return
      }
      if (drag.itemId === null) return
      if (drag.event && !drag.group) {
        const span = eventDrop(drag)
        if (span) retimeEvent(client, toast, drag.itemId, drag.title, span)
        return
      }
      if (drag.rows && drag.rows.length > 1) return void dropRows(client, toast, drag)
      if (drag.group && drag.kind === "move") {
        const list = picks.get()
        if (drag.over === "day" && drag.day) return void groupTo(client, toast, list, drag.day)
        if (drag.over === "todo") return void groupTo(client, toast, list, null)
        if (drag.over === "calendar" && drag.at) return void moveGroup(client, toast, list, drag.at.start - drag.start, drag.locked)
        return
      }
      if (drag.over === "day" && drag.day) {
        const due = dueOn(drag.day, knownDue(client, drag.itemId))
        const day = drag.day
        runCommand(client, toast, "edit", { id: drag.itemId, due }, { label: () => `${drag.title} is due ${weekday(day)} ${Number(day.slice(8, 10))}` })
        return
      }
      if (drag.over === "todo" && drag.kind !== "row") {
        runCommand(client, toast, "unpin", { id: drag.itemId })
        return
      }
      if (drag.over !== "calendar" || !drag.at) return
      const start = fromMin(drag.at.start)
      const end = fromMin(drag.at.end)
      const kind = drag.locked ? "locked" : "preferred"
      // A row keeps the server's length (what's left of the item); a block keeps what was dragged, and its pin replaces
      // the one where it was.
      const went = drag.kind === "row"
        ? !!(await runCommand(client, toast, "pin", { id: drag.itemId, start, kind }))
        : await retimeBlock(client, toast, { key: drag.blockKey ?? "", itemId: drag.itemId, start: fromMin(drag.start), end: fromMin(drag.end) }, { start, end }, kind)
      if (went) askHolds(client, toast, drag.itemId, drag.title, start, end)
    },
    [client, toast, onSelection],
  )
}
