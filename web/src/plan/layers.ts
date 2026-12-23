// Which layer of a day column each event is drawn in (2 Nov: "have the skipped events (the ones that are grayed
// out) be not so in poppy... i basically can't see the stuff behind them"): drawn in this order, later on top.
import type { Item } from "@/api/client"
import { type Axis, columnSpan, layout, type Placed, type Span, toMin } from "@/lib/time"

type Event = Pick<Item, "gives_way_to" | "left_out">

export type Layers<T> = {
  notGoing: T[] // you said you're not going: first, behind the work planned over it, faint
  going: T[] // events that hold their time: beside each other, under work
  proposed: T[] // Friday's "Skip?" for work that needs the time: in view, at the side, yours to decide
}

/** Whether you said you're not going to an event, or a break pauses it (core/vacations.py): off, crossed out wherever
 * it's drawn. Not one Friday would skip for work ("Skip?"), which is yours to decide. */
export const isOff = (e: Event): boolean => !e.gives_way_to && (e.left_out === "skipped" || e.left_out === "paused")

export function layers<T extends Event>(events: T[]): Layers<T> {
  const proposed = events.filter((e) => !!e.gives_way_to)
  const notGoing = events.filter(isOff)
  const going = events.filter((e) => !proposed.includes(e) && !notGoing.includes(e))
  return { notGoing, going, proposed }
}

/** Whether an event is drawn dashed and the plan may put work over it: it doesn't hold its time (a "Just show it"
 * calendar's, one marked free, one you're working through). Not one you said you're not going to, which sits behind,
 * nor one holding a task's time, whose blocks are drawn inside it (planner/holds.py). */
export function givesTimeToWork(e: Pick<Item, "left_out" | "holds" | "gives_way_to">): boolean {
  return !!e.left_out && e.left_out !== "skipped" && e.left_out !== "paused" && !e.holds && !e.gives_way_to
}

type Holder = Span & { holds?: { [key: string]: unknown } | null } // the held to-do's id is `holds.id`

/** The event a block is planned in: one whose time is for the block's to-do (planner/holds.py) and that it overlaps.
 * Of several holding one to-do (finals prep held by Monday's and Tuesday's Uris 4B04), the one it's in: keyed by the
 * to-do alone, only the last day's was found, and the other day's block covered its event whole, saying nothing (1 Dec,
 * a tester's notes). */
export function holderOf<E extends Holder>(events: E[], block: Span & { item_id?: number }): E | undefined {
  return events.find((e) => e.holds?.id != null && e.holds.id === block.item_id && block.start < e.end && block.end > e.start)
}

/** A day column's events and blocks, each placed. An event that lets work over it is laid out with the work, side by
 * side as two overlapping events are (15 Nov: a client's dashed event was drawn under the task planned over it), with
 * the events it overlaps; the rest of the events are laid out among themselves, under the work, as before. A block in
 * the event holding its to-do (`hostOf`) takes that event's place, drawn over it whatever is beside it (1 Dec, a
 * tester's notes: with another event at the same time the held one went beside its block; the user's choice, "Over the
 * event"). */
export function sideBySide<E extends Span, B extends Span>(
  events: E[],
  blocks: B[],
  date: string,
  axis: Axis,
  withWork: (e: E) => boolean,
  hostOf: (b: B) => E | undefined = () => undefined,
): { events: Placed<E>[]; blocks: Placed<B>[] } {
  const [lo, hi] = columnSpan(date, axis)
  const inside = events
    .map((e) => ({ e, s: Math.max(toMin(e.start), lo), t: Math.min(toMin(e.end), hi) }))
    .filter((p) => p.t > p.s)
    .sort((a, b) => a.s - b.s || b.t - a.t)
  // Events that overlap, one after another, stay together: one beside the work takes the others with it, so two
  // events at one time are never drawn one over the other.
  const pulled = new Set<E>()
  let cluster: E[] = []
  let end = -Infinity
  const flush = () => {
    if (cluster.some(withWork)) for (const e of cluster) pulled.add(e)
    cluster = []
  }
  for (const p of inside) {
    if (p.s >= end) flush()
    cluster.push(p.e)
    end = Math.max(end, p.t)
  }
  flush()
  // (only an event drawn in this column, and a block alone at its time: one with another block beside it, a session
  // timed over it, stays laid out with the work, as before, so no two blocks are drawn one over the other)
  const drawn = (e: E | undefined): e is E => !!e && events.includes(e) && layout([e], date, axis).length > 0
  const alone = (b: B) => !blocks.some((o) => o !== b && o.start < b.end && o.end > b.start)
  const hosts = new Map(
    blocks.flatMap((b) => {
      const host = hostOf(b)
      return drawn(host) && alone(b) ? [[b, host] as const] : []
    }),
  )
  type Either = Span & ({ event: E; block?: undefined } | { block: B; event?: undefined })
  const together: Either[] = [
    ...events.filter((e) => pulled.has(e)).map((event) => ({ start: event.start, end: event.end, event })),
    ...blocks.filter((b) => !hosts.has(b)).map((block) => ({ start: block.start, end: block.end, block })),
  ]
  const placed = layout(together, date, axis)
  const apart = layout(
    events.filter((e) => !pulled.has(e)),
    date,
    axis,
  )
  const allEvents = [...apart, ...placed.flatMap((p) => (p.item.event ? [{ ...p, item: p.item.event }] : []))]
  const where = new Map(allEvents.map((p) => [p.item, p]))
  // a held block in its event's column, its own time: over the event, never beside it
  const held = [...hosts].flatMap(([block, host]) => {
    const at = where.get(host) as Placed<E>
    return layout([block], date, axis).map((p) => ({ ...p, column: at.column, columns: at.columns }))
  })
  return {
    events: allEvents,
    blocks: [...placed.flatMap((p) => (p.item.block ? [{ ...p, item: p.item.block }] : [])), ...held],
  }
}
