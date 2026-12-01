import { describe, expect, it } from "vitest"
import { givesTimeToWork, holderOf, layers, sideBySide } from "./layers"

const event = (title: string, more: { gives_way_to?: string | null; left_out?: string | null } = {}) => ({ title, gives_way_to: null, left_out: null, ...more })

describe("layers of a day column", () => {
  it("one you're not going to goes behind, apart from the events you go to", () => {
    const salsa = event("Salsa", { left_out: "skipped" })
    const lecture = event("Lecture")
    expect(layers([salsa, lecture])).toEqual({ notGoing: [salsa], going: [lecture], proposed: [] })
  })
  it("Friday's own Skip? stays in view, even if it's also left out", () => {
    const gym = event("Gym", { gives_way_to: "Essay", left_out: "skipped" })
    expect(layers([gym])).toEqual({ notGoing: [], going: [], proposed: [gym] })
  })
  it("left out for other reasons (free, filtered) is still drawn with the events", () => {
    const free = event("Office hours", { left_out: "free" })
    expect(layers([free]).going).toEqual([free])
  })
  it("every event lands in exactly one layer, order kept", () => {
    const all = [event("a"), event("b", { left_out: "skipped" }), event("c", { gives_way_to: "x" }), event("d")]
    const { notGoing, going, proposed } = layers(all)
    expect([...notGoing, ...going, ...proposed].sort((x, y) => x.title.localeCompare(y.title))).toEqual(all)
    expect(going.map((e) => e.title)).toEqual(["a", "d"])
  })
})

describe("a dashed event and the work over it", () => {
  const axis = { startMin: 6 * 60, endMin: 24 * 60 }
  const at = (title: string, from: string, to: string, more: { left_out?: string | null; holds?: { id: number; title: string } | null } = {}) =>
    ({ title, start: `2026-11-16T${from}`, end: `2026-11-16T${to}`, left_out: null, holds: null, gives_way_to: null, ...more })
  const block = (key: string, from: string, to: string) => ({ key, start: `2026-11-16T${from}`, end: `2026-11-16T${to}` })
  const overlaps = (a: { column: number }, b: { column: number }) => a.column !== b.column

  it("share the column side by side, as two overlapping events do", () => {
    const office = at("Office hours", "14:00", "15:00", { left_out: "calendar" }) // a "Just show it" calendar's
    const essay = block("T1", "14:00", "15:30")
    const { events, blocks } = sideBySide([office], [essay], "2026-11-16", axis, givesTimeToWork)
    expect(events).toHaveLength(1)
    expect(blocks).toHaveLength(1)
    expect(overlaps(events[0], blocks[0])).toBe(true)
    expect([events[0].columns, blocks[0].columns]).toEqual([2, 2])
  })

  it("leave the events that hold their time, and the work apart from them, as they were", () => {
    const lecture = at("Lecture", "10:00", "11:00")
    const holder = at("Study hall", "16:00", "17:00", { holds: { id: 2, title: "Reading" } })
    const reading = block("T2", "16:00", "17:00")
    const later = block("T3", "19:00", "20:00")
    const { events, blocks } = sideBySide([lecture, holder], [reading, later], "2026-11-16", axis, givesTimeToWork)
    expect(events.map((p) => [p.item.title, p.column, p.columns])).toEqual([["Lecture", 0, 1], ["Study hall", 0, 1]])
    expect(blocks.map((p) => [p.item.key, p.column, p.columns])).toEqual([["T2", 0, 1], ["T3", 0, 1]]) // drawn inside the hold
  })

  it("takes an event it overlaps along, so the two are never drawn one over the other", () => {
    const free = at("Club fair", "12:00", "14:00", { left_out: "free" })
    const meeting = at("Advisor", "13:00", "13:30")
    const work = block("T4", "13:30", "14:30")
    const { events, blocks } = sideBySide([free, meeting], [work], "2026-11-16", axis, givesTimeToWork)
    const columns = new Map([...events.map((p) => [p.item.title, p.column] as const), ...blocks.map((p) => [p.item.key, p.column] as const)])
    expect(columns.get("Club fair")).not.toBe(columns.get("Advisor"))
    expect(columns.get("Club fair")).not.toBe(columns.get("T4"))
  })

  it("one you're not going to, or one holding a task's time, isn't put beside the work", () => {
    expect(givesTimeToWork({ left_out: "skipped", holds: null, gives_way_to: null })).toBe(false)
    expect(givesTimeToWork({ left_out: "calendar", holds: { id: 1, title: "x" }, gives_way_to: null })).toBe(false)
    expect(givesTimeToWork({ left_out: "through", holds: null, gives_way_to: null })).toBe(true)
    expect(givesTimeToWork({ left_out: null, holds: null, gives_way_to: null })).toBe(false)
  })
})

// 1 Dec, a tester's notes: finals prep held in Uris 4B04 ("work through it", the to-do locked there) was drawn beside
// its event where another event was at the same time, over it elsewhere; and on one of two days held by Uris 4B04 the
// block covered its event whole with no "in Uris 4B04". The user's choice: over the event, always.
describe("a block held in an event", () => {
  const axis = { startMin: 6 * 60, endMin: 24 * 60 }
  type Ev = { title: string; start: string; end: string; left_out: string | null; holds: { id: number; title: string } | null; gives_way_to: null }
  const on = (date: string, title: string, from: string, to: string, more: Partial<Ev> = {}): Ev =>
    ({ title, start: `${date}T${from}`, end: `${date}T${to}`, left_out: null, holds: null, gives_way_to: null, ...more })
  const block = (date: string, key: string, item_id: number, from: string, to: string) =>
    ({ key, item_id, start: `${date}T${from}`, end: `${date}T${to}` })
  const MON = "2026-12-07"
  const TUE = "2026-12-08"
  const prep = { id: 9, title: "finals prep" }
  const lay = (events: Ev[], blocks: ReturnType<typeof block>[], date = MON) =>
    sideBySide(events, blocks, date, axis, givesTimeToWork, (b) => holderOf(events, b))
  const placeOf = <T,>(placed: { item: T; column: number; columns: number }[], item: T) => {
    const p = placed.find((x) => x.item === item)
    return p && [p.column, p.columns]
  }

  it("is drawn over its event when another event is at the same time (the tester's first picture)", () => {
    const uris = on(MON, "Uris 4B04", "14:00", "16:00", { left_out: "through", holds: prep })
    const other = on(MON, "Study group", "14:00", "16:00", { left_out: "through" }) // lets work over it: was pulling Uris beside
    const work = block(MON, "T9", 9, "14:00", "16:00")
    const { events, blocks } = lay([uris, other], [work])
    expect(placeOf(blocks, work)).toEqual(placeOf(events, uris))
    expect(placeOf(events, uris)).not.toEqual(placeOf(events, other))
  })

  it("is drawn over its event alone, the whole column, as before", () => {
    const uris = on(MON, "Uris 4B04", "13:00", "17:00", { left_out: "through", holds: prep })
    const work = block(MON, "T9", 9, "13:00", "17:00")
    const { events, blocks } = lay([uris], [work])
    expect(placeOf(blocks, work)).toEqual([0, 1])
    expect(placeOf(events, uris)).toEqual([0, 1])
  })

  it("with an ordinary event at the same time, takes its event's half, not the other's too", () => {
    const uris = on(MON, "Uris 4B04", "14:00", "16:00", { holds: prep })
    const lecture = on(MON, "Lecture", "15:00", "16:00")
    const work = block(MON, "T9", 9, "14:00", "16:00")
    const { events, blocks } = lay([uris, lecture], [work])
    expect(placeOf(blocks, work)).toEqual(placeOf(events, uris))
    expect(placeOf(events, uris)?.[1]).toBe(2)
  })

  it("held on two days, each day's block is in that day's event (the tester's second picture)", () => {
    const mon = on(MON, "Uris 4B04", "14:00", "18:00", { left_out: "through", holds: prep })
    const tue = on(TUE, "Uris 4B04", "13:00", "17:00", { left_out: "through", holds: prep })
    const monWork = block(MON, "T9a", 9, "14:00", "18:00")
    const tueWork = block(TUE, "T9b", 9, "13:00", "17:00")
    expect(holderOf([mon, tue], monWork)).toBe(mon)
    expect(holderOf([mon, tue], tueWork)).toBe(tue)
    expect(holderOf([tue, mon], monWork)).toBe(mon) // whichever comes first in the list
  })

  it("isn't in an event holding another to-do, or one it doesn't overlap", () => {
    const uris = on(MON, "Uris 4B04", "14:00", "16:00", { holds: prep })
    expect(holderOf([uris], block(MON, "T8", 8, "14:00", "16:00"))).toBeUndefined()
    expect(holderOf([uris], block(MON, "T9", 9, "16:00", "17:00"))).toBeUndefined()
    expect(holderOf([on(MON, "Lecture", "14:00", "16:00")], block(MON, "T9", 9, "14:00", "16:00"))).toBeUndefined()
  })

  it("a block with another block at its time stays laid out beside it, never drawn over it", () => {
    const uris = on(MON, "Uris 4B04", "14:00", "16:00", { holds: prep })
    const work = block(MON, "T9", 9, "14:00", "16:00")
    const session = block(MON, "S1", 9, "14:30", "15:00")
    const { blocks } = lay([uris], [work, session])
    expect(placeOf(blocks, work)?.[0]).not.toBe(placeOf(blocks, session)?.[0])
  })

  it("random days: a held block always has its event's place; every block and event is placed once", () => {
    let seed = 7
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647)
    const hhmm = (q: number) => `${String(6 + Math.floor(q / 4)).padStart(2, "0")}:${String((q % 4) * 15).padStart(2, "0")}`
    for (let round = 0; round < 300; round++) {
      const events: Ev[] = []
      const blocks: ReturnType<typeof block>[] = []
      let free = 0 // blocks one after another, as a plan's are
      for (let n = 0; n < 1 + Math.floor(rnd() * 5); n++) {
        const s = Math.floor(rnd() * 60)
        const len = 2 + Math.floor(rnd() * 12)
        const kind = rnd()
        const holds = kind < 0.4 ? { id: 100 + n, title: `task ${n}` } : null
        const left_out = kind < 0.2 || (kind > 0.6 && kind < 0.8) ? "through" : kind > 0.9 ? "free" : null
        events.push(on(MON, `E${n}`, hhmm(s), hhmm(s + len), { holds, left_out }))
        if (holds && s >= free) {
          blocks.push(block(MON, `T${n}`, 100 + n, hhmm(s), hhmm(s + len)))
          free = s + len
        }
      }
      if (rnd() < 0.5) blocks.push(block(MON, "Tx", 999, hhmm(free), hhmm(free + 4)))
      const placed = lay(events, blocks)
      expect(placed.events).toHaveLength(events.length)
      expect(placed.blocks).toHaveLength(blocks.length)
      for (const b of blocks) {
        const host = holderOf(events, b)
        const alone = !blocks.some((o) => o !== b && o.start < b.end && o.end > b.start)
        if (host && alone) expect(placeOf(placed.blocks, b)).toEqual(placeOf(placed.events, host))
      }
    }
  })
})
