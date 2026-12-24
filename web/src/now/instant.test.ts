// Timing two things at once (2 Nov), shown the moment you tap: what the Now bar shows before the server answers.
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { nowMin } from "@/hooks/useClock"
import { fromMin } from "@/lib/time"
import { mealsKey, sleepKey } from "@/hooks/queries"
import { setDayStart } from "@/lib/dayStart"
import type { Item } from "@/api/client"
import { deleted, itemEdited, markedDone, mealLogged, mealRoutine, napLogged, sleepTapMoved, sleepTapRemoved, started, stopped, timerStarted, timerStopped } from "./instant"

type Status = Schemas["StatusOut"]
const timer = (item_id: number) => ({ item_id, title: `T${item_id}`, started: "2026-11-02T09:00", minutes: 5, elapsed_s: 300 })
const status = (on: number | null, alongside: number[] = []): Status =>
  ({ timer: on == null ? null : timer(on), alongside: alongside.map(timer) }) as unknown as Status
const ids = (s: Status) => ({ timer: s.timer?.item_id ?? null, alongside: (s.alongside ?? []).map((t) => t.item_id) })

describe("starting", () => {
  it("switches: what was timed stops", () => {
    expect(ids(started(status(1, [2]), 3, false))).toEqual({ timer: 3, alongside: [] })
  })
  it("alongside: what was timed goes on beside it, the oldest first", () => {
    expect(ids(started(status(1), 2, true))).toEqual({ timer: 2, alongside: [1] })
    expect(ids(started(status(2, [1]), 3, true))).toEqual({ timer: 3, alongside: [1, 2] })
  })
  it("never shows one thing twice", () => {
    expect(ids(started(status(2, [1]), 1, true))).toEqual({ timer: 1, alongside: [2] })
  })
  it("in place of one of several: only that one stops (23 Dec, the audit: they all did)", () => {
    expect(ids(started(status(2, [1]), 3, false, null, 2))).toEqual({ timer: 3, alongside: [1] })
    expect(ids(started(status(2, [1]), 3, false, null, 1))).toEqual({ timer: 3, alongside: [2] })
    expect(ids(started(status(2, [1]), 1, false, null, 2))).toEqual({ timer: 1, alongside: [] }) // one already going beside it
  })
  it("from nothing, alongside is just a start", () => {
    expect(ids(started(status(null), 4, true))).toEqual({ timer: 4, alongside: [] })
  })
})

describe("stopping", () => {
  it("the timer: the last started of the rest takes its place", () => {
    expect(ids(stopped(status(3, [1, 2]), null))).toEqual({ timer: 2, alongside: [1] })
    expect(ids(stopped(status(3, [1, 2]), 3))).toEqual({ timer: 2, alongside: [1] })
  })
  it("one alongside: only it goes", () => {
    expect(ids(stopped(status(3, [1, 2]), 1))).toEqual({ timer: 3, alongside: [2] })
  })
  it("the last one: nothing is timed", () => {
    expect(ids(stopped(status(3), null))).toEqual({ timer: null, alongside: [] })
  })
  it("starting then stopping alongside gives back what there was", () => {
    const before = status(1)
    expect(ids(stopped(started(before, 2, true), 2))).toEqual(ids(before))
  })
})


// 22 Nov, the user: Resume on "Math read 17.5" seemed to start Math 1920 HW 11. The timer took the started task at
// once, but the bar's main row is the Now query's current, still the planned Math 1920 HW 11 until the server answered
// (seconds, on a busy Mac), so it showed that one as what you were on.
describe("the Now bar the moment you start", () => {
  const block = (item_id: number, title: string) => ({ key: `T${item_id}@2026-11-22T13:00`, item_id, title, area: "MATH 1920", preset: "Assignment", start: "2026-11-22T13:00", end: "2026-11-22T15:00", fixed: false })
  const planned = () => {
    const client = new QueryClient()
    client.setQueryData(["status"], status(null))
    client.setQueryData(["now"], { current: block(7, "Math 1920 HW 11"), current_source: "block", next: null })
    return client
  }
  const now = (client: QueryClient) => client.getQueryData<Schemas["NowOut"]>(["now"])

  it("shows the task you started, named, not what was planned", () => {
    const client = planned()
    client.setQueryData(["item", 9], { item: { id: 9, title: "Math read 17.5", area: "MATH 1920", preset: "Reading", status: "todo" } })
    timerStarted(client, { id: 9 })
    expect(now(client)?.current).toMatchObject({ item_id: 9, title: "Math read 17.5", area: "MATH 1920", preset: "Reading", fixed: false })
    expect(now(client)?.current_source).toBe("timer")
    expect(client.getQueryData<Status>(["status"])?.timer).toMatchObject({ item_id: 9, title: "Math read 17.5" })
  })

  it("finds it on the plan, or in a list, when its detail isn't open", () => {
    const client = planned()
    client.setQueryData(["plan", "2026-11-22"], { blocks: [block(7, "Math 1920 HW 11"), block(9, "Math read 17.5")] })
    timerStarted(client, { id: 9 })
    expect(now(client)?.current).toMatchObject({ item_id: 9, title: "Math read 17.5" })
    const other = planned()
    other.setQueryData(["items", { status: "todo" }], [{ id: 9, title: "Math read 17.5", area: null, preset: "Reading", status: "todo" }])
    timerStarted(other, { id: 9 })
    expect(now(other)?.current).toMatchObject({ item_id: 9, title: "Math read 17.5", preset: "Reading" })
  })

  it("runs until its block on now ends, else until what's left of it is done", () => {
    const client = planned()
    const start = fromMin(nowMin() - 30)
    const end = fromMin(nowMin() + 45)
    client.setQueryData(["plan", "today"], { blocks: [{ ...block(9, "Math read 17.5"), start, end }] })
    timerStarted(client, { id: 9 })
    expect(now(client)?.current?.end).toBe(end)
    const other = planned()
    other.setQueryData(["item", 9], { item: { id: 9, title: "Math read 17.5", status: "todo", remaining_min: 50, duration_min: 90 } })
    timerStarted(other, { id: 9 })
    expect(now(other)?.current?.end).toBe(fromMin(nowMin() + 50))
  })

  it("in place of one of several, as the page sends it", () => {
    const client = planned()
    client.setQueryData(["status"], status(7, [5]))
    timerStarted(client, { id: 9, replaces: 7 })
    expect(ids(client.getQueryData<Status>(["status"]) as Status)).toEqual({ timer: 9, alongside: [5] })
  })

  it("counts from now for the block you're in, not from when it was planned (23 Dec, the audit: \"Timing since 1pm\" beside 0:00)", () => {
    const client = planned()
    timerStarted(client, { id: 7 })
    expect(now(client)).toMatchObject({ current: { item_id: 7, start: fromMin(nowMin()), end: "2026-11-22T15:00" }, current_source: "timer" })
  })

  it("keeps what's on when it's the one started", () => {
    const client = planned()
    timerStarted(client, { id: 7 })
    expect(now(client)?.current).toMatchObject({ item_id: 7, title: "Math 1920 HW 11" })
  })
})

// 23 Dec, the audit: with two things timed, Done or Pause on the one started last showed "Free until 4pm" (or the paused
// one, with Resume) until the server answered, as if nothing were being timed.
describe("the Now bar the moment one of two timers stops", () => {
  const two = () => {
    const client = new QueryClient()
    client.setQueryData(["status"], status(2, [1]))
    client.setQueryData(["now"], { current: { key: "T2@2026-11-02T09:00", item_id: 2, title: "T2", start: "2026-11-02T09:00", end: "2026-11-02T10:00", fixed: false }, current_source: "timer", next: null })
    return client
  }
  const now = (client: QueryClient) => client.getQueryData<Schemas["NowOut"]>(["now"])

  it("shows the one that goes on, whether that was Done or Pause", () => {
    for (const done of [true, false]) {
      const client = two()
      timerStopped(client, { id: 2, done })
      expect(now(client)).toMatchObject({ current: { item_id: 1, title: "T1", start: "2026-11-02T09:00", fixed: false }, current_source: "timer" })
    }
  })

  // 24 Dec, the audit: ticked off in the to-do list, its row went on counting beside the other; deleted, the bar said
  // "Free until 4pm" while the other was still timed
  it.each([["ticked off", markedDone], ["deleted", deleted]])("one of them %s: the other is the bar's", (_, go) => {
    const client = two()
    go(client, { id: 2 })
    expect(ids(client.getQueryData<Status>(["status"]) as Status)).toEqual({ timer: 1, alongside: [] })
    expect(now(client)).toMatchObject({ current: { item_id: 1, title: "T1" }, current_source: "timer" })
    const other = two()
    go(other, { id: 1 }) // the one alongside: only it goes
    expect(ids(other.getQueryData<Status>(["status"]) as Status)).toEqual({ timer: 2, alongside: [] })
    expect(now(other)?.current).toMatchObject({ item_id: 2 })
  })

  it.each([["ticked off", markedDone], ["deleted", deleted]])("the only one timed %s: nothing is; the same of something not timed leaves the timers alone", (_, go) => {
    const client = two()
    client.setQueryData(["status"], status(2))
    go(client, { id: 2 })
    expect([client.getQueryData<Status>(["status"])?.timer, now(client)?.current]).toEqual([null, null])
    const other = two()
    go(other, { id: 9 })
    expect(ids(other.getQueryData<Status>(["status"]) as Status)).toEqual({ timer: 2, alongside: [1] })
    expect(now(other)?.current).toMatchObject({ item_id: 2 })
  })

  it("stays on the one started last when the other stops, and is free after the last one's Done", () => {
    const client = two()
    timerStopped(client, { id: 1, done: true })
    expect(now(client)?.current).toMatchObject({ item_id: 2 })
    timerStopped(client, { done: true })
    expect(now(client)?.current).toBeNull()
  })
})

// 23 Dec, the audit: a to-do's name, due and kind changed at once; its tag, "Runs by itself", "After it's due" and
// "Getting there" waited for the server, so the click looked as if it did nothing.
describe("a to-do changed in its details", () => {
  const changed = (input: object) => {
    const client = new QueryClient()
    const item = { id: 7, title: "Laundry", area: null, background: false, expires: false, pointless_late: false, buffer_before_min: 0, buffer_after_min: 0 } as unknown as Item
    client.setQueryData(["item", 7], { item, blocks: [] })
    client.setQueryData(["items"], [item, { ...item, id: 8 }])
    itemEdited(client, { id: 7, ...input })
    const list = client.getQueryData<Item[]>(["items"]) as Item[]
    expect(list[1].area).toBeNull() // another's is left alone
    expect(client.getQueryData<{ item: Item }>(["item", 7])?.item).toEqual(list[0])
    return list[0]
  }

  it("shows its tag, running by itself, its margins and what it's worth late", () => {
    expect(changed({ area: "Home" }).area).toBe("Home")
    expect(changed({ background: true }).background).toBe(true)
    expect(changed({ buffer_before_min: 15, buffer_after_min: 10 })).toMatchObject({ buffer_before_min: 15, buffer_after_min: 10 })
    expect(changed({ expires: true })).toMatchObject({ expires: true, pointless_late: true })
    expect(changed({ expires: false })).toMatchObject({ expires: false, pointless_late: false })
  })
})

// 25 Nov, the user: Start on Dinner timed it and logged no meal. With meals tracked, Start on a meal's routine is that
// meal eaten, shown at once as eating, with no timer the server's answer then takes back.
describe("start on a meal's routine", () => {
  const client = () => {
    const c = new QueryClient()
    c.setQueryData(mealsKey(), { on: true, eating: null, next: "dinner", days: [], learned: [], changes: [], min_days: 4 })
    c.setQueryData(["status"], { timer: null, alongside: [] })
    c.setQueryData(["items", { status: "todo" }], [
      { id: 7, title: "Dinner", preset: "Routine", series_id: 3 },
      { id: 8, title: "Essay", preset: "Assignment", series_id: null },
    ])
    return c
  }

  it("shows eating that meal, and no timer", () => {
    const c = client()
    timerStarted(c, { id: 7 })
    expect((c.getQueryData(mealsKey()) as { eating: { kind: string } }).eating.kind).toBe("dinner")
    expect((c.getQueryData(["status"]) as { timer: unknown }).timer).toBeNull()
  })

  it("times anything else, and a meal's routine when meals aren't tracked", () => {
    const c = client()
    timerStarted(c, { id: 8 })
    expect((c.getQueryData(["status"]) as { timer: { item_id: number } }).timer.item_id).toBe(8)
    c.setQueryData(mealsKey(), { on: false })
    expect(mealRoutine(c, 7)).toBeNull()
  })
})

// 24 Dec, the audit: with a Lunch and a Pack lunch the same day, Start on Pack lunch showed "Eating lunch" while Friday
// timed the packing. The server takes the routine nearest the meal's name (commands/eating.py routine_of).
describe("which of a day's routines is the meal", () => {
  const day = (d: string) => ({ release: `${d}T11:00`, due: `${d}T14:30` })
  const routine = (id: number, title: string, d = "2026-11-12") => ({ id, title, preset: "Routine", series_id: id, ...day(d) })
  const client = (...items: object[]) => {
    const c = new QueryClient()
    c.setQueryData(mealsKey(), { on: true, eating: null, next: null, days: [], learned: [], changes: [], min_days: 4 })
    c.setQueryData(["status"], { timer: null, alongside: [] })
    c.setQueryData(["items"], items)
    return c
  }

  it("the one named for it, before one that gets it ready", () => {
    const c = client(routine(4, "Pack lunch"), routine(5, "Lunch"))
    expect([mealRoutine(c, 4), mealRoutine(c, 5)]).toEqual([null, "lunch"])
    timerStarted(c, { id: 4 })
    expect((c.getQueryData(["status"]) as { timer: { item_id: number } }).timer.item_id).toBe(4)
    expect((c.getQueryData(mealsKey()) as { eating: unknown }).eating).toBeNull()
  })

  it("named with more, before one that gets it ready; the same nearness, the one made first", () => {
    const c = client(routine(4, "Cooking lunch"), routine(6, "Lunch with Mira"), routine(7, "Lunch at home"))
    expect([4, 6, 7].map((id) => mealRoutine(c, id))).toEqual([null, "lunch", null])
  })

  // the day's Lunch, eaten or not in the list of what's open, is known by what Friday says of today
  it("today, the one Friday says it is", () => {
    const now = fromMin(nowMin() - 4 * 60).slice(0, 10) // your day starts at 4am
    const c = client(routine(4, "Pack lunch", now), routine(6, "Cook dinner", now))
    c.setQueryData(mealsKey(), (m: object) => ({ ...m, routines: { lunch: 5, dinner: 6 } }))
    expect([mealRoutine(c, 4), mealRoutine(c, 6)]).toEqual([null, "dinner"])
  })

  it("one that gets it ready, where nothing nearer is that day", () => {
    const c = client(routine(4, "Cook dinner"), routine(5, "Dinner", "2026-11-13"))
    expect([mealRoutine(c, 4), mealRoutine(c, 5)]).toEqual(["dinner", "dinner"])
  })
})

describe("meals and sleep put right after the fact", () => {
  // 24 Dec, the audit: a snack at 1am, of the night of Thursday, was drawn under Friday (a day the list doesn't have)
  // until Friday had answered; a nap likewise
  it("one in the small hours is its day's, as Friday files it", () => {
    const c = new QueryClient()
    c.setQueryData(mealsKey(), { on: true, eating: null, days: [{ date: "2026-11-12", meals: [] }] })
    c.setQueryData(sleepKey(), { on: true, nights: [], naps: [] })
    mealLogged(c, { kind: "snack", start: "2026-11-13T01:00", end: "2026-11-13T01:20" })
    napLogged(c, { start: "2026-11-13T03:30", end: "2026-11-13T04:10" })
    const meals = () => (c.getQueryData(mealsKey()) as { days: { date: string; meals: unknown[] }[] }).days.map((d) => [d.date, d.meals.length])
    expect(meals()).toEqual([["2026-11-12", 1]])
    expect((c.getQueryData(sleepKey()) as { naps: { date: string }[] }).naps.map((n) => n.date)).toEqual(["2026-11-12"])
    mealLogged(c, { kind: "breakfast", start: "2026-11-13T04:00", end: "2026-11-13T04:20" }) // the day's start: the new day
    expect(meals()).toEqual([["2026-11-13", 1], ["2026-11-12", 1]])
    setDayStart("00:00")
    mealLogged(c, { kind: "snack", start: "2026-11-13T01:00", end: "2026-11-13T01:20" }) // your day starts at midnight
    setDayStart(undefined)
    expect(meals()).toEqual([["2026-11-13", 2], ["2026-11-12", 1]])
  })

  // 24 Dec, the audit: Done with work changed only once the list was read again, beside the other three at once
  it("each of a night's four taps moves, and goes, at once", () => {
    const night = { date: "2026-11-11", done: "2026-11-11T21:00", done_id: 1, bed: "2026-11-11T23:30", bed_id: 2, up: "2026-11-12T07:30", up_id: 3, ready: "2026-11-12T08:00", ready_id: 4, slept_min: 480 }
    for (const [kind, id] of [["done", 1], ["bed", 2], ["up", 3], ["ready", 4]] as const) {
      const c = new QueryClient()
      c.setQueryData(sleepKey(), { on: true, nights: [night], naps: [] })
      const shown = () => (c.getQueryData(sleepKey()) as { nights: Record<string, unknown>[] }).nights[0]
      const to = `${String(night[kind]).slice(0, 11)}${kind === "bed" ? "23:45" : "08:15"}`
      sleepTapMoved(c, { id, at: to })
      expect(shown()[kind]).toBe(to)
      sleepTapRemoved(c, { id })
      expect([shown()[kind], shown()[`${kind}_id`]]).toEqual([null, null])
    }
  })
})
