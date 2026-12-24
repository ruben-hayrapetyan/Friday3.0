import { beforeEach, describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { type Change, leading, placeholder, trialView, whatIf, within } from "./store"

type Plan = Schemas["PlanOut"]
type Out = Schemas["WhatIfOut"]

const answer = (made: number[][], plan: Partial<Plan> = {}, changed: number[][] = []) =>
  ({ plan: { plan_id: 2, blocks: [], fixed: [], day_hours: {}, sessions: [], ...plan }, changes: made.map((created, i) => ({ said: "", created, changed: changed[i] ?? [] })), verdict: "fits", said: "Fits" }) as unknown as Out

const block = (item_id: number, start: string, end: string) => ({ key: `T${item_id}@${start}`, item_id, title: `T${item_id}`, start, end }) as Plan["blocks"][number]
const event = (id: number, title: string, start: string, end: string) => ({ id, title, start, end, when: "fixed" }) as unknown as Plan["fixed"][number]
const plan = (fixed: Plan["fixed"] = [], blocks: Plan["blocks"] = []) => ({ plan_id: 1, blocks, fixed, day_hours: {}, sessions: [] }) as Plan
const staged = () => whatIf.get().changes

describe("What if", () => {
  beforeEach(() => {
    whatIf.stop()
    whatIf.here(false)
  })

  it("stages only while on, only on the Plan page, and only changes it can try", () => {
    expect(whatIf.stages("add")).toBe(false)
    whatIf.start()
    expect(whatIf.stages("add")).toBe(false) // another page: it saves as usual
    whatIf.here(true)
    expect(whatIf.stages("add")).toBe(true)
    expect(whatIf.stages("pin")).toBe(true)
    expect(whatIf.stages("done")).toBe(false) // what happened, not a plan: it's real
    expect(whatIf.stages("start")).toBe(false)
  })

  it("names an item a staged change made by its placeholder, and knows which change made it", () => {
    whatIf.start()
    whatIf.stage("add", { title: "Coffee", when: "fixed" })
    whatIf.learned(staged(), answer([[501]]))
    whatIf.stage("edit", { id: 501, start: "2026-10-20T14:00" })
    whatIf.stage("pin", { id: 7, start: "2026-10-20T09:00" }) // a real item keeps its id
    expect(staged()[1].input).toEqual({ id: -1, start: "2026-10-20T14:00" })
    expect(staged()[2].input.id).toBe(7)
    expect([whatIf.madeBy(501), whatIf.madeBy(placeholder(0)), whatIf.madeBy(7), whatIf.madeBy(placeholder(9))]).toEqual([0, 0, null, null])
  })

  it("taking a change out moves later placeholders one place earlier", () => {
    whatIf.start()
    whatIf.stage("add", { text: "laundry ~1h" })
    whatIf.stage("add", { title: "Coffee", when: "fixed" })
    whatIf.learned(staged(), answer([[500], [501]]))
    whatIf.stage("edit", { id: 501, title: "Coffee with Sam" })
    expect(staged()[2].input.id).toBe(placeholder(1))
    whatIf.remove(0)
    expect(staged().map((c) => c.input.id ?? null)).toEqual([null, placeholder(0)])
  })

  it("⌘Z takes back the last change tried, and nothing when there is none", () => {
    whatIf.start()
    expect(whatIf.undoLast()).toBe(false)
    whatIf.stage("drop", { id: 4 })
    whatIf.stage("drop", { id: 5 })
    expect(whatIf.undoLast()).toBe(true)
    expect(staged().map((c) => c.input.id)).toEqual([4])
  })

  // 23 Dec, the audit: an Undo of what was tried together had nothing to name it by
  // 24 Dec, the audit: a block stretched is its new length and its new place, and ⌘Z took back only the place
  it("⌘Z takes back everything one drag changed, and nothing before it", () => {
    whatIf.start()
    whatIf.stage("drop", { id: 4 })
    const from = staged().length
    whatIf.stage("edit", { id: 7, duration_min: 180 })
    whatIf.stage("pin", { id: 7, start: "2026-10-20T09:00" })
    whatIf.together(from)
    whatIf.stage("skip", { id: 9 })
    whatIf.undoLast()
    expect(staged().map((c) => c.command)).toEqual(["drop", "edit", "pin"])
    whatIf.undoLast()
    expect(staged().map((c) => c.command)).toEqual(["drop"])
    whatIf.undoLast()
    expect(staged()).toEqual([])
  })
  it("one of them taken out in the panel, ⌘Z takes back what's left of that drag", () => {
    whatIf.start()
    whatIf.stage("drop", { id: 4 })
    whatIf.stage("edit", { id: 7, duration_min: 180 })
    whatIf.stage("pin", { id: 7, start: "2026-10-20T09:00" })
    whatIf.together(1)
    whatIf.remove(0)
    expect(staged().map((c) => c.command)).toEqual(["edit", "pin"])
    whatIf.remove(1)
    whatIf.stage("skip", { id: 9 })
    whatIf.undoLast()
    expect(staged().map((c) => c.command)).toEqual(["edit"])
  })

  it("takes back the changes named, wherever they are by then, and the rest still point where they did", () => {
    whatIf.start()
    whatIf.stage("add", { text: "laundry ~1h" })
    whatIf.stage("add", { title: "Coffee", when: "fixed" })
    whatIf.stage("add", { title: "Lunch", when: "fixed" })
    const together = staged()
    whatIf.stage("add", { title: "Gym", when: "fixed" })
    whatIf.learned(staged(), answer([[500], [501], [502], [503]]))
    whatIf.stage("edit", { id: 503, title: "Gym with Sam" })
    whatIf.replace(2, { title: "Lunch with Sam", when: "fixed" }) // put another way since: yours now
    whatIf.remove(0)
    expect(whatIf.takeBack(together)).toBe(1) // laundry was taken out already
    expect(staged().map((c) => c.input.title)).toEqual(["Lunch with Sam", "Gym", "Gym with Sam"])
    expect(staged()[2].input.id).toBe(placeholder(1))
    whatIf.stop()
    expect(whatIf.takeBack(together)).toBe(0)
  })

  it("a tried event saved again stays the one change it was", () => {
    whatIf.start()
    whatIf.stage("add", { title: "Coffee", when: "fixed", start: "2026-10-20T14:00", end: "2026-10-20T15:00" })
    whatIf.replace(0, { title: "Coffee with Sam", when: "fixed", start: "2026-10-20T16:00", end: "2026-10-20T17:00" })
    expect(staged()).toHaveLength(1)
    expect(staged()[0].input.title).toBe("Coffee with Sam")
  })

  // 24 Dec, the audit: any item a change made was taken for the change itself, so one time of a repeat, saved or
  // deleted, rewrote or took out the whole change without asking
  it("an event is a change's own only when it's all the change added", () => {
    whatIf.start()
    whatIf.stage("add", { title: "Coffee", when: "fixed", start: "2026-10-20T14:00", end: "2026-10-20T15:00" })
    whatIf.stage("add", { text: "yoga every wed 6pm" })
    whatIf.stage("series_edit", { id: 4, every: "mon,wed", from_date: "2026-10-21" })
    whatIf.stage("repeat", { id: 12, every: "fri" })
    whatIf.stage("edit", { id: 13, title: "Lab", from_date: "2026-10-21" })
    whatIf.learned(staged(), answer([[500], [510, 511], [520], [530], [540]]))
    expect([500, 510, 511, 520, 530, 540].map((id) => whatIf.ownOf(id))).toEqual([0, null, null, null, null, null])
    expect([500, 511, 520].map((id) => whatIf.madeBy(id))).toEqual([0, 1, 2])
    // the event made to repeat is yours, and a time of the tried repeat all the same: by the change that did it
    whatIf.stop()
    whatIf.start()
    whatIf.stage("repeat", { id: 12, every: "fri" })
    whatIf.stage("edit", { id: 14, title: "Lab" })
    whatIf.learned(staged(), answer([[530], []], {}, [[12], [14]]))
    whatIf.stage("edit", { id: 12, title: "Coffee" })
    expect([whatIf.madeBy(12), whatIf.ownOf(12), whatIf.touchedBy(12), whatIf.touchedBy(14), whatIf.touchedBy(9)]).toEqual([null, null, 0, 1, null])
    whatIf.remove(0)
    expect(whatIf.touchedBy(12)).toBeNull() // taken out: the answer's word for it goes with it
  })

  it("and named by the change's own place, it's the change, a repeat too: the panel's pencil", () => {
    whatIf.start()
    whatIf.stage("add", { title: "Tea", when: "fixed", start: "2026-10-22T14:00", end: "2026-10-22T15:00", every: "thu" })
    whatIf.stage("add", { text: "yoga every wed 6pm" })
    whatIf.stage("series_edit", { id: 4, every: "mon,wed", from_date: "2026-10-21" })
    expect(whatIf.ownOf(placeholder(0))).toBe(0) // not answered yet: it's drawn once, as the change says it
    whatIf.learned(staged(), answer([[501, 502], [510, 511], [520]]))
    expect([whatIf.ownOf(placeholder(0)), whatIf.ownOf(501), whatIf.ownOf(placeholder(1)), whatIf.ownOf(placeholder(2)), whatIf.ownOf(9), whatIf.ownOf(null)]).toEqual([0, null, 1, null, null, null])
  })

  it("draws a change the moment it's made, before its answer", () => {
    const real = plan([event(9, "Club", "2026-10-21T18:00", "2026-10-21T19:00")], [block(3, "2026-10-20T10:00", "2026-10-20T11:00")])
    const changes: Change[] = [
      { command: "add", input: { title: "Coffee", when: "fixed", start: "2026-10-20T14:00", end: "2026-10-20T15:00" } },
      { command: "pin", input: { id: 3, start: "2026-10-22T10:00", end: "2026-10-22T11:00", from_start: "2026-10-20T10:00" } },
      { command: "drop", input: { id: 9 } },
    ]
    const view = trialView(real, undefined, changes, 0)
    expect(view.fixed.map((f) => [f.id, f.title, f.start])).toEqual([
      [9, "Club", "2026-10-21T18:00"], // deleted, but still drawn (faded) where it was
      [placeholder(0), "Coffee", "2026-10-20T14:00"],
    ])
    expect(view.blocks[0].start).toBe("2026-10-22T10:00") // the block moved at once
    expect(view.tried?.made.has(placeholder(0))).toBe(true)
    expect(view.tried?.gone.has(9)).toBe(true)
    expect([...(view.tried?.moved ?? [])]).toEqual([[view.blocks[0].key, "2026-10-20T10:00"]]) // said against your plan
    expect(view.tried?.pending).toBe(true)
  })

  it("an answer replaces what was drawn, and changes made since are drawn on it", () => {
    const real = plan([], [block(3, "2026-10-20T10:00", "2026-10-20T11:00")])
    const first: Change = { command: "add", input: { title: "Coffee", when: "fixed", start: "2026-10-20T14:00", end: "2026-10-20T15:00" } }
    const out = answer([[700]], { fixed: [event(700, "Coffee", "2026-10-20T14:00", "2026-10-20T15:00")], blocks: [block(3, "2026-10-20T16:00", "2026-10-20T17:00")] })
    const second: Change = { command: "add", input: { title: "Gym", when: "fixed", start: "2026-10-21T07:00", end: "2026-10-21T08:00" } }
    const view = trialView(real, out, [first, second], 1)
    expect(view.fixed.map((f) => f.id)).toEqual([700, placeholder(1)])
    expect(view.tried?.made).toEqual(new Set([700, placeholder(1)]))
    expect([...(view.tried?.moved ?? [])]).toEqual([["T3@2026-10-20T16:00", "2026-10-20T10:00"]]) // the answer moved it
    expect(view.tried?.pending).toBe(true)
  })

  it("what an answer made for a change since put another way is drawn once, where it is now", () => {
    const real = plan()
    const was: Change = { command: "add", input: { title: "Coffee", when: "fixed", start: "2026-10-20T11:00", end: "2026-10-20T12:00" } }
    const now: Change = { command: "add", input: { title: "Coffee", when: "fixed", start: "2026-10-20T15:00", end: "2026-10-20T16:00" } }
    const out = answer([[700]], { fixed: [event(700, "Coffee", "2026-10-20T11:00", "2026-10-20T12:00")] })
    const view = trialView(real, out, [now], leading([was], [now]))
    expect(view.fixed.map((f) => [f.id, f.start])).toEqual([[placeholder(0), "2026-10-20T15:00"]])
  })

  it("an answer stands only for the changes still as it answered them", () => {
    const a: Change = { command: "drop", input: { id: 1 } }
    const b: Change = { command: "drop", input: { id: 2 } }
    expect(leading([a, b], [a, b])).toBe(2)
    expect(leading([a, b], [a])).toBe(1) // the second taken out since
    expect(leading([a, b], [b, a])).toBe(0)
    expect(leading([a], [a, b])).toBe(1) // one tried since
  })

  it("shows the part of the trial calendar in view", () => {
    const p = plan([event(1, "A", "2026-10-20T09:00", "2026-10-20T10:00")], [block(2, "2026-10-19T10:00", "2026-10-19T11:00"), block(3, "2026-10-27T10:00", "2026-10-27T11:00")])
    const seen = within({ ...p, day_hours: { "2026-10-19": 1, "2026-10-27": 1 } }, "2026-10-19T00:00", "2026-10-26T00:00")
    expect(seen.blocks).toHaveLength(1)
    expect(seen.fixed).toHaveLength(1)
    expect(seen.day_hours).toEqual({ "2026-10-19": 1 })
  })
})

// 23 Dec, the audit, on What if
describe("taking a change out takes what was about it too", () => {
  beforeEach(() => {
    whatIf.stop()
    whatIf.start()
  })

  it("the move of a tried to-do goes with it, not to the next one", () => {
    whatIf.stage("add", { text: "essay ~3h due thu 5pm" })
    whatIf.stage("add", { text: "laundry ~1h" })
    whatIf.learned(staged(), answer([[500], [501]]))
    whatIf.stage("pin", { id: 500, start: "2026-10-23T07:00" })
    whatIf.stage("pin", { id: 501, start: "2026-10-23T12:00" })
    whatIf.remove(0) // it was: laundry pinned at the time chosen for the essay
    expect(staged().map((c) => [c.command, c.input.text ?? c.input.id])).toEqual([["add", "laundry ~1h"], ["pin", placeholder(0)]])
    expect(staged()[1].input.start).toBe("2026-10-23T12:00")
  })

  it("and what depended on that, in every way a change names an item", () => {
    whatIf.stage("add", { text: "essay" })
    whatIf.learned(staged(), answer([[500]]))
    whatIf.stage("add", { text: "outline", depends_on_id: 500 })
    whatIf.learned(staged(), answer([[500], [600]]))
    whatIf.stage("edit", { id: 600, title: "Outline" })
    whatIf.stage("pin", { item_id: 500 })
    whatIf.stage("edit", { ids: [7, 500] })
    whatIf.stage("drop", { id: 7 }) // a real one: stays
    whatIf.remove(0)
    expect(staged().map((c) => c.command)).toEqual(["drop"])
  })

  it("⌘Z takes back only the last", () => {
    whatIf.stage("add", { text: "essay" })
    whatIf.learned(staged(), answer([[500]]))
    whatIf.stage("pin", { id: 500 })
    whatIf.undoLast()
    expect(staged().map((c) => c.command)).toEqual(["add"])
  })
})

describe("the whole repeat, changed or deleted, is tried too", () => {
  beforeEach(() => {
    whatIf.stop()
    whatIf.start()
    whatIf.here(true)
  })
  const gym = (id: number, day: string) => ({ ...event(id, "Gym", `${day}T07:00`, `${day}T08:00`), series_id: 4 }) as Plan["fixed"][number]

  it("staged, never sent, and never taken off its calendar", () => {
    expect(whatIf.stages("series_delete")).toBe(true)
    expect(whatIf.stages("series_edit")).toBe(true)
    whatIf.stage("series_delete", { id: 4, from_id: 81, from_calendar: true })
    expect(staged()[0]).toEqual({ command: "series_delete", input: { id: 4, from_id: 81 } })
  })

  it("a repeat's own number is never taken for an item's", () => {
    whatIf.stage("add", { title: "Coffee" })
    whatIf.learned(staged(), answer([[4]]))
    whatIf.stage("series_edit", { id: 4, every: "tue" })
    expect(staged()[1].input.id).toBe(4)
    whatIf.remove(0)
    expect(staged().map((c) => c.input.id)).toEqual([4])
  })

  it("its times from that one on fade at once, and stay faded when the answer has none", () => {
    const real = plan([gym(80, "2026-10-20"), gym(81, "2026-10-21"), gym(82, "2026-10-22"), event(9, "Club", "2026-10-22T18:00", "2026-10-22T19:00")])
    const changes: Change[] = [{ command: "series_delete", input: { id: 4, from_id: 81 } as never }]
    expect(trialView(real, undefined, changes, 0).tried?.gone).toEqual(new Set([81, 82]))
    const view = trialView(real, answer([[]], { fixed: [real.fixed[0], real.fixed[3]] }), changes, 1)
    expect(view.tried?.gone).toEqual(new Set([81, 82]))
    expect(view.fixed.map((f) => f.id).sort()).toEqual([80, 81, 82, 9])
    expect(view.tried?.goneBy.get(82)).toBe(0) // a click on a faded one brings the repeat back
  })

  it("a break can't be tried: it's held back with why, never saved for real", () => {
    for (const name of ["vacation_add", "vacation_edit", "vacation_delete"]) expect(whatIf.holdsBack(name)).toMatch(/What if can’t try a break/)
    expect(whatIf.holdsBack("add")).toBeNull()
    expect(whatIf.holdsBack("done")).toBeNull()
    whatIf.here(false) // on another page it saves, as everything does
    expect(whatIf.holdsBack("vacation_add")).toBeNull()
  })
})

describe("the calendar beside the trial", () => {
  const RANGE = { start: "2026-10-19T00:00", end: "2026-11-10T00:00" }
  const lecture = (id: number, day: string) => event(id, "Lecture", `${day}T09:00`, `${day}T10:00`)

  it("keeps your real days outside what was planned", () => {
    const real = { ...plan([lecture(1, "2026-10-17"), lecture(2, "2026-10-20"), lecture(3, "2027-01-18")], [block(5, "2026-10-17T10:00", "2026-10-17T11:00"), block(6, "2026-10-20T10:00", "2026-10-20T11:00")]), day_hours: { "2026-10-17": 1, "2026-10-20": 1 } } as Plan
    const out = answer([[]], { fixed: [lecture(2, "2026-10-20")], blocks: [block(6, "2026-10-20T13:00", "2026-10-20T14:00")], day_hours: { "2026-10-20": 2 } })
    const view = trialView(real, out, [{ command: "add", input: { text: "essay" } as never }], 1, { range: RANGE })
    expect(view.fixed.map((f) => f.id).sort()).toEqual([1, 2, 3])
    expect(view.blocks.map((b) => [b.item_id, b.start])).toEqual([[6, "2026-10-20T13:00"], [5, "2026-10-17T10:00"]])
    expect(view.day_hours).toEqual({ "2026-10-17": 1, "2026-10-20": 2 })
  })

  it("one across the range's edge is drawn once", () => {
    const trip = event(4, "Trip", "2026-10-18T12:00", "2026-10-20T12:00")
    const view = trialView(plan([trip]), answer([[]], { fixed: [trip] }), [{ command: "add", input: { text: "x" } as never }], 1, { range: RANGE })
    expect(view.fixed.map((f) => f.id)).toEqual([4])
  })

  it("an event tried further off than that stays drawn once the answer is in", () => {
    const changes: Change[] = [
      { command: "add", input: { title: "Ski trip", when: "fixed", start: "2027-01-19T09:00", end: "2027-01-19T17:00" } as never },
      { command: "edit", input: { id: 3, start: "2027-01-20T09:00", end: "2027-01-20T10:00" } as never },
    ]
    const real = plan([lecture(3, "2027-01-18")])
    const view = trialView(real, answer([[700], []], {}, [[], [3]]), changes, 2, { range: RANGE })
    const drawn = view.fixed.map((f) => [f.id, f.title, f.start]).sort((a, b) => Number(a[0]) - Number(b[0]))
    expect(drawn).toEqual([[3, "Lecture", "2027-01-20T09:00"], [700, "Ski trip", "2027-01-19T09:00"]])
    expect(view.tried?.made).toEqual(new Set([700]))
    expect(view.tried?.changed.has(3)).toBe(true)
    expect(view.tried?.pending).toBe(false)
  })

  // 24 Dec, the audit: "dentist nov 20 2pm", tried in words on Oct 19, was on no day: only an event given as fields was
  // drawn past the three weeks planned. The answer now has every time the changes made or moved, however far off.
  it("one tried in words, or a repeat's later times, are drawn wherever the answer has them, once", () => {
    const changes: Change[] = [
      { command: "add", input: { text: "dentist nov 20 2pm" } as never },
      { command: "add", input: { title: "Yoga", when: "fixed", start: "2026-11-18T18:00", end: "2026-11-18T19:00", every: "wed" } as never },
    ]
    const far = [event(700, "Dentist", "2026-11-20T14:00", "2026-11-20T15:00"), event(701, "Yoga", "2026-11-18T18:00", "2026-11-18T19:00"), event(702, "Yoga", "2026-11-25T18:00", "2026-11-25T19:00")]
    const view = trialView(plan([lecture(3, "2027-01-18")]), answer([[700], [701, 702]], { fixed: far }), changes, 2, { range: RANGE })
    expect(view.fixed.map((f) => f.id)).toEqual([700, 701, 702, 3])
    expect(within(view, "2026-11-16T00:00", "2026-11-23T00:00").fixed.map((f) => f.id)).toEqual([700, 701])
    expect(view.tried?.made).toEqual(new Set([700, 701, 702]))
  })

  it("a repeat changed from a day on isn't also drawn as it was, past the days planned", () => {
    const old = ["2026-11-17", "2026-11-19", "2026-11-24"].map((d, n) => event(20 + n, "Gym", `${d}T17:00`, `${d}T18:00`))
    const now = [event(800, "Gym", "2026-11-16T17:00", "2026-11-16T18:00"), event(801, "Gym", "2026-11-18T17:00", "2026-11-18T18:00")]
    const changes: Change[] = [{ command: "series_edit", input: { id: 4, every: "mon,wed", from_date: "2026-10-21" } as never }]
    const view = trialView(plan([...old, lecture(3, "2027-01-18")]), answer([[800, 801]], { fixed: now }, [[20, 21, 22]]), changes, 1, { range: RANGE })
    expect(view.fixed.map((f) => f.id)).toEqual([800, 801, 3])
    // each time moved to 6pm: once, where it is now
    const later = trialView(plan(old), answer([[]], { fixed: old.map((f) => ({ ...f, start: f.start?.replace("17:", "18:") as string, end: f.end?.replace("18:", "19:") as string })) }, [[20, 21, 22]]), [{ command: "edit", input: { id: 20, start: "2026-10-20T18:00", end: "2026-10-20T19:00", from_date: "2026-10-20" } as never }], 1, { range: RANGE })
    expect(later.fixed.map((f) => [f.id, f.start?.slice(11)])).toEqual([[20, "18:00"], [21, "18:00"], [22, "18:00"]])
  })

  it("one deleted far off stays, faded, as one nearer does", () => {
    const view = trialView(plan([lecture(3, "2027-01-18")]), answer([[]], {}, [[3]]), [{ command: "drop", input: { id: 3 } as never }], 1, { range: RANGE })
    expect(view.fixed.map((f) => f.id)).toEqual([3])
    expect(view.tried?.gone.has(3)).toBe(true)
  })

  it("one moved from further off into those days is where the answer has it, once", () => {
    const changes: Change[] = [{ command: "edit", input: { id: 3, start: "2026-10-21T09:00", end: "2026-10-21T10:00" } as never }]
    const view = trialView(plan([lecture(3, "2027-01-18")]), answer([[]], { fixed: [lecture(3, "2026-10-21")] }), changes, 1, { range: RANGE })
    expect(view.fixed.map((f) => [f.id, f.start])).toEqual([[3, "2026-10-21T09:00"]])
  })
})

describe("a tried item changed again shows at once", () => {
  const coffee: Change = { command: "add", input: { title: "Coffee", when: "fixed", start: "2026-12-24T14:00", end: "2026-12-24T15:00" } as never }
  const out = answer([[700, 701]], { fixed: [event(700, "Coffee", "2026-12-24T14:00", "2026-12-24T15:00")], blocks: [block(701, "2026-12-24T10:00", "2026-12-24T11:00")] })
  it("moved, by its place among the changes", () => {
    const view = trialView(plan(), out, [coffee, { command: "edit", input: { id: placeholder(0), start: "2026-12-24T18:00", end: "2026-12-24T19:00" } as never }], 1)
    expect(view.fixed.map((f) => [f.id, f.start])).toEqual([[700, "2026-12-24T18:00"]])
    expect(view.tried?.changed.has(700)).toBe(true)
  })
  it("a block of it placed elsewhere, and one of it deleted", () => {
    const pinned = trialView(plan(), out, [coffee, { command: "pin", input: { id: placeholder(0, 1), start: "2026-12-24T20:00", end: "2026-12-24T21:00", from_start: "2026-12-24T10:00" } as never }], 1)
    expect(pinned.blocks[0].start).toBe("2026-12-24T20:00")
    expect(trialView(plan(), out, [coffee, { command: "drop", input: { id: placeholder(0) } as never }], 1).tried?.gone.has(700)).toBe(true)
  })
  it("before any answer, by the place it's drawn with", () => {
    const view = trialView(plan(), undefined, [coffee, { command: "edit", input: { id: placeholder(0), start: "2026-12-24T18:00", end: "2026-12-24T19:00" } as never }], 0)
    expect(view.fixed.map((f) => [f.id, f.start])).toEqual([[placeholder(0), "2026-12-24T18:00"]])
  })
})

describe("moved from is said only of what moved", () => {
  const RANGE = { start: "2026-12-22T00:00", end: "2027-01-13T00:00" }
  const daily = (days: string[], past: string[] = []) => days.map((d) => ({ ...block(7, `${d}T14:00`, `${d}T15:00`), ...(past.includes(d) ? { state: "done" } : {}) }) as Plan["blocks"][number])
  const all = daily(["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29"], ["2026-12-22"])
  const changes: Change[] = [{ command: "add", input: { text: "laundry" } as never }]
  const was = plan([], all)
  it("nothing moved: nothing says so, on any page", () => {
    const out = answer([[]], { blocks: all })
    for (const page of [daily(["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"], ["2026-12-20", "2026-12-21", "2026-12-22"]), daily(["2026-12-28", "2026-12-29"]), daily(["2027-01-18"])])
      expect([...(trialView(plan([], page), out, changes, 1, { range: RANGE, was }).tried?.moved ?? [])]).toEqual([])
  })
  it("one that moved to next week says from where, on next week's page too", () => {
    const out = answer([[]], { blocks: daily(["2026-12-22", "2026-12-28", "2026-12-29"], ["2026-12-22"]) })
    expect(trialView(plan([], daily(["2026-12-28", "2026-12-29"])), out, changes, 1, { range: RANGE, was }).tried?.moved.get("T7@2026-12-28T14:00")).toBe("2026-12-23T14:00")
  })
  it("only its first block still ahead says so: not one you've done, nor the ones after it", () => {
    // 25 Dec, looked at in a browser: Tuesday's work, done, "moved from Fri 8:15am"
    const out = answer([[]], { blocks: daily(["2026-12-22", "2026-12-28", "2026-12-29"], ["2026-12-22"]) })
    expect([...(trialView(plan([], daily(["2026-12-22"], ["2026-12-22"])), out, changes, 1, { range: RANGE, was }).tried?.moved ?? [])]).toEqual([["T7@2026-12-28T14:00", "2026-12-23T14:00"]])
  })
  it("while your real plan of those days is still being read, it says nothing", () => {
    expect(trialView(plan([], daily(["2026-12-28"])), answer([[]], { blocks: all }), changes, 1, { range: RANGE, was: null }).tried?.moved.size).toBe(0)
  })
  it("before the answer, a block just moved is said against the page it's on", () => {
    const pin: Change = { command: "pin", input: { id: 7, start: "2026-12-28T18:00", end: "2026-12-28T19:00", from_start: "2026-12-28T14:00" } as never }
    const page = daily(["2026-12-28", "2026-12-29"])
    expect(trialView(plan([], page), undefined, [pin], 0, { range: RANGE, was }).tried?.moved.get("T7@2026-12-28T14:00")).toBe("2026-12-28T14:00")
    expect(trialView(plan([], page), undefined, changes, 0, { range: RANGE, was }).tried?.moved.size).toBe(0)
  })
})

describe("keeping", () => {
  beforeEach(() => {
    whatIf.stop()
    whatIf.start()
    whatIf.stage("add", { text: "coffee" })
    whatIf.stage("add", { text: "laundry" })
  })

  it("sends the changes once however often it's pressed", async () => {
    const answers: ((made: number[][]) => void)[] = []
    const send = () => new Promise<number[][]>((go) => answers.push(go))
    const first = whatIf.keep(send)
    const second = whatIf.keep(send)
    expect(answers).toHaveLength(1)
    expect(whatIf.get().keeping).toBe(2)
    answers[0]([[500], [501]])
    await Promise.all([first, second])
    expect(whatIf.get()).toMatchObject({ on: false, changes: [], keeping: 0 })
  })

  it("one tried meanwhile is still being tried, and names what was kept by its own number", async () => {
    whatIf.learned(staged(), answer([[500], [501]]))
    let give: (made: number[][]) => void = () => undefined
    const done = whatIf.keep(() => new Promise((go) => (give = go)))
    whatIf.stage("add", { text: "dishes" })
    whatIf.learned(staged(), answer([[500], [501], [502]]))
    whatIf.stage("pin", { id: 501, start: "2026-10-23T07:00" }) // the laundry just kept
    whatIf.stage("pin", { id: 502, start: "2026-10-23T09:00" }) // the dishes, still only tried
    whatIf.remove(0) // what's being kept can't be taken out from under it
    whatIf.undoLast()
    whatIf.stage("pin", { id: 502, start: "2026-10-23T09:00" })
    expect(staged()).toHaveLength(5)
    give([[900], [901]])
    await done
    expect(whatIf.get()).toMatchObject({ on: true, keeping: 0 })
    expect(staged().map((c) => c.input.text ?? c.input.id)).toEqual(["dishes", 901, placeholder(0)])
  })

  // 23 Dec, the audit: Ask's Undo beside Keep
  it("taken back together: not while they're being kept, and with what later changes did to them", async () => {
    const together = staged()
    let give: (made: number[][] | null) => void = () => undefined
    const done = whatIf.keep(() => new Promise((go) => (give = go)))
    expect([whatIf.takeBack(together), staged().length]).toEqual([0, 2]) // on their way
    give(null)
    await done
    whatIf.learned(staged(), answer([[500], [501]]))
    whatIf.stage("pin", { id: 501, start: "2026-10-23T07:00" })
    whatIf.stage("add", { text: "dishes" })
    whatIf.takeBack(together)
    expect(staged().map((c) => c.input.text)).toEqual(["dishes"])
  })

  it("refused or cut off, it can be pressed again", async () => {
    await whatIf.keep(async () => null)
    expect(whatIf.get()).toMatchObject({ on: true, keeping: 0 })
    await whatIf.keep(() => Promise.reject(new Error("cut off"))).catch(() => undefined)
    expect(whatIf.get()).toMatchObject({ on: true, keeping: 0 })
    expect(staged()).toHaveLength(2)
  })
})

describe("what you'll do in an event's time is tried too", () => {
  beforeEach(() => {
    whatIf.stop()
    whatIf.start()
    whatIf.here(true)
  })
  const does = () => staged().map((c) => [c.command, c.input])

  it("staged, never sent", () => {
    expect([whatIf.stages("event_choice"), whatIf.stages("event_keep")]).toEqual([true, true])
  })

  it("one choice for each event: a new one takes the last one's place, whichever button said it", () => {
    whatIf.stage("event_choice", { id: 20, choice: "skip" })
    whatIf.stage("add", { title: "Coffee", when: "fixed" })
    whatIf.stage("edit", { id: placeholder(1), title: "Tea" })
    whatIf.stage("event_choice", { id: 21, choice: "skip" })
    whatIf.stage("event_choice", { id: 20, choice: "through" })
    whatIf.stage("event_keep", { id: 21, going: false })
    expect(does()).toEqual([
      ["event_choice", { id: 20, choice: "through" }],
      ["add", { title: "Coffee", when: "fixed" }],
      ["edit", { id: placeholder(1), title: "Tea" }], // what it names is still in its place
      ["event_keep", { id: 21, going: false }],
    ])
    expect([whatIf.triedChoice(20), whatIf.triedChoice(21), whatIf.triedChoice(22)]).toEqual(["through", null, undefined])
  })

  it("chosen while the last one is being kept, it's a change of its own", async () => {
    whatIf.stage("event_choice", { id: 20, choice: "skip" })
    let answer: (made: number[][]) => void = () => undefined
    const kept = whatIf.keep(() => new Promise((done) => (answer = done)))
    whatIf.stage("event_choice", { id: 20, choice: "through" })
    expect(does().map(([, input]) => input)).toEqual([{ id: 20, choice: "skip" }, { id: 20, choice: "through" }])
    expect(whatIf.triedChoice(20)).toBe("through")
    answer([[]])
    await kept
    expect(does()).toEqual([["event_choice", { id: 20, choice: "through" }]])
  })

  it("taken out, whatever it was, the event is as it really is again", () => {
    whatIf.stage("add", { title: "Coffee", when: "fixed" })
    whatIf.stage("event_choice", { id: 20, choice: "skip" })
    whatIf.untryChoice(20)
    whatIf.untryChoice(99)
    expect(does().map(([command]) => command)).toEqual(["add"])
    expect(whatIf.triedChoice(20)).toBeUndefined()
  })

  it("the calendar draws it at once, and the answer's own word after", () => {
    const [class_, gym] = [event(20, "Lecture", "2026-10-20T10:00", "2026-10-20T11:00"), { ...event(21, "Gym", "2026-10-20T17:00", "2026-10-20T18:00"), optional: true, going: false, gives_way_to: "Essay" }] as Plan["fixed"]
    const drawn = (id: number, command: string, input: Record<string, unknown>) => {
      const view = trialView(plan([class_, gym]), undefined, [{ command, input: { id, ...input } } as unknown as Change], 0)
      const f = view.fixed.find((x) => x.id === id)
      return [f?.left_out ?? null, f?.going ?? null, f?.gives_way_to ?? null, view.tried?.changed.has(id), view.tried?.gone.has(id)]
    }
    expect(drawn(20, "event_choice", { choice: "skip" })).toEqual(["skipped", null, null, true, false])
    expect(drawn(20, "event_choice", { choice: "through" })).toEqual(["through", null, null, true, false])
    expect(drawn(21, "event_choice", { choice: "going" })).toEqual([null, true, null, true, false])
    expect(drawn(21, "event_keep", { going: true })).toEqual([null, true, null, true, false])
    expect(drawn(21, "event_keep", { going: false })).toEqual([null, false, null, true, false])
    const out = answer([[]], { fixed: [{ ...class_, left_out: "through" }] as Plan["fixed"] }, [[20]])
    const after = trialView(plan([class_]), out, [{ command: "event_choice", input: { id: 20, choice: "skip" } } as unknown as Change], 1)
    expect(after.fixed.map((f) => f.left_out)).toEqual(["through"])
  })
})

describe("what can't be tried is held back, and says what to do", () => {
  const NAMES = ["vacation_add", "vacation_edit", "vacation_delete", "event_optional", "event_hold", "event_category", "event_calendar", "series_end", "unshove", "pace", "late_accept", "other_way_pick"]
  it("never saved for real under “Nothing is saved”", () => {
    whatIf.stop()
    for (const name of NAMES) expect(whatIf.holdsBack(name), name).toBeNull()
    whatIf.start()
    whatIf.here(true)
    for (const name of NAMES) {
      expect(whatIf.stages(name), name).toBe(false)
      expect(whatIf.holdsBack(name), name).toMatch(/^What if can’t try [^.]+\. Keep or discard what you’re trying, then [^.]+\.$/)
    }
    whatIf.here(false) // another page saves as usual
    for (const name of NAMES) expect(whatIf.holdsBack(name), name).toBeNull()
  })
})
