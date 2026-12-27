// The Now bar over Alex's weeks: timing something (Done, Pause, Do something else, alongside, More, Forgot to
// stop?), in a block, in a class, free (what to start, a nap, a snack), and the sleep and meal taps. What the server
// says is on depends on the hour the test runs at, so the tests that need a block, a class or free time say so to the
// page themselves (the `now` the server would answer then); what's timed, napped or eaten is the server's own.
import { cleanup, screen, waitFor, within } from "@testing-library/react"
import type { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { mealsKey, sleepKey } from "@/hooks/queries"
import { addDays, fromMin, toMin } from "@/lib/time"
import { clock, dur, span } from "@/lib/format"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { RING } from "./Dock"

type Now = Schemas["NowOut"]
type Block = Schemas["BlockOut"]

const dock = () => document.querySelector<HTMLElement>('[data-tour="now"]') as HTMLElement
const inDock = () => within(dock())
// "Timing since 2pm", its time a button of its own (8 Dec: a click on it changes when you started)
const timingSince = (_: string, el: Element | null) => !!el?.matches("span.tnum") && /^Timing since \S/.test(el.textContent ?? "")
const calendar = () => friday.q<Schemas["CalendarOut"]>("calendar", { start: "2026-01-01", days: "1" })
const at = (local: string, minutes: number) => new Date(Date.parse(`${local}:00Z`) + minutes * 60_000).toISOString().slice(0, 16)

/** Alex's assignments planned from tomorrow on, to time, soonest first. From tomorrow, not a week on: with work going
 * in as soon as there's time, most of it is planned within the next few days (17 Nov). */
async function work(): Promise<Block[]> {
  const first = addDays((await calendar()).today, 1)
  const planned = async () => {
    const plan = await friday.q<Schemas["PlanOut"]>("plan", { start: `${first}T00:00`, end: `${addDays(first, 14)}T00:00` })
    const seen = new Set<number>()
    return plan.blocks.filter((b) => b.preset === "Assignment" && !seen.has(b.item_id) && seen.add(b.item_id))
  }
  const found = await planned()
  if (found.length >= 2) return found
  // the sample has finished nearly all of it: two of its own, due in a few days, planned once Friday has replanned
  for (const n of [1, 2]) await friday.c("add", { title: `Problem set to time ${n}`, preset: "Assignment", release: `${first}T00:00`, due: `${addDays(first, 3)}T23:59`, duration_min: 90 })
  let more = found
  await waitFor(async () => expect((more = await planned()).length).toBeGreaterThanOrEqual(2), { timeout: 60_000, interval: 500 })
  return more
}

/** The bar, once it shows. */
/** Three of Alex's open assignments to time at once (Friday's most): two planned ones, and one more. */
async function threeToTime(): Promise<{ id: number; title: string }[]> {
  const [a, b] = await work()
  const items = await friday.q<Schemas["ItemOut"][]>("items")
  const c = items.find((i) => i.preset === "Assignment" && i.status === "todo" && i.when !== "fixed" && i.id !== a.item_id && i.id !== b.item_id)
  const third = c ?? (await friday.c<{ result: { item: { id: number; title: string } } }>("add", { title: "Problem set to time 3", preset: "Assignment", duration_min: 60 })).result.item
  return [{ id: a.item_id, title: a.title }, { id: b.item_id, title: b.title }, { id: third.id, title: third.title }]
}

/** The card of the timer on item `id`, once the Now bar draws it. */
async function timerCard(id: number): Promise<HTMLElement> {
  let card: HTMLElement | null = null
  await waitFor(() => expect((card = document.querySelector<HTMLElement>(`[data-testid="timer"][data-timer="${id}"]`))).not.toBeNull(), { timeout: 5000 })
  return card as unknown as HTMLElement
}

async function openDock(route = "/") {
  cleanup() // the page opened before, if any
  const opened = await openFriday(route)
  await waitFor(() => expect(dock()).not.toBeNull(), { timeout: 10_000 })
  return opened
}

/** The page told what's on now, as the server would say it at another hour. */
async function sayNow(client: QueryClient, change: (now: Now, local: string) => Partial<Now>) {
  await waitFor(() => expect(client.getQueryData(["now"])).toBeTruthy())
  await waitFor(() => expect(client.isFetching()).toBe(0)) // nothing on its way to say otherwise
  const local = (await calendar()).now
  client.setQueryData<Now>(["now"], (was) => was && { ...was, ...change(was, local) })
}

/** The nap or meal just tapped taken away again (begun this minute, it can't be ended yet). */
async function nappedNone() {
  await waitFor(async () => expect((await friday.q<Schemas["SleepOut"]>("sleep")).napping).not.toBeNull(), { timeout: 10_000 })
  const nap = (await friday.q<Schemas["SleepOut"]>("sleep")).napping
  if (nap) await friday.c("nap_remove", { id: nap.id })
}
// both wait as long as the server may take under a full run's load: the default second ran out (20 Nov)
async function eatenNone() {
  await waitFor(async () => expect((await friday.q<Schemas["MealsOut"]>("meals")).eating).not.toBeNull(), { timeout: 10_000 })
  const meal = (await friday.q<Schemas["MealsOut"]>("meals")).eating
  if (meal) await friday.c("meal_remove", { id: meal.id })
}

async function setting(key: string, value: Record<string, unknown>) {
  const settings = await friday.q<Record<string, Record<string, unknown>>>("settings")
  await friday.c("settings_set", { key, value: { ...settings[key], ...value } })
}

describe("timing something", () => {
  // 21 Nov, a user's notes: "0:09 left · then Preliminary Thesis 20:00" over "48m left" for Preliminary Thesis itself
  it("planned next as well, says how long the work has left in all, then the next other thing", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { client } = await openDock()
    expect(await inDock().findByText(a.title, {}, { timeout: 20_000 })).toBeTruthy()
    const { item } = await friday.q<{ item: { duration_min: number; done_min: number } }>("item", { id: String(a.item_id) })
    const all = item.duration_min - item.done_min
    await sayNow(client, (was, local) => ({
      then_same: true,
      current: was.current && { ...was.current, end: at(local, 9) },
      next: was.next && { ...was.next, title: "Lab report", item_id: -1 },
    }))
    // the timer counts whole minutes from the minute it started: one can tick over while the Dock opens (debian's gate,
    // 16 Dec: "1m of 2h done", so 1:59 left)
    const lefts = [all, all - 1].map((m) => span(m).replace(":", "\\:")).join("|")
    expect(await inDock().findByText(new RegExp(`· (${lefts}) left · then Lab report`))).toBeTruthy()
    let end = ""
    await sayNow(client, (was, local) => ({ then_same: false, current: was.current && { ...was.current, end: (end = at(local, 9)) } }))
    // something else next: when this block ends, never a second "left" beside the work's own (25 Dec: "0:36 left · then
    // Dinner 7:30pm" over "about 1h left")
    expect((await inDock().findByText(/· then Lab report/)).textContent).toMatch(new RegExp(`^· until ${clock(end)} · then Lab report`))
    expect(inDock().getAllByText(/ left\b/).length).toBe(1) // the work's, by its estimate
    // ending when the next begins, or by a reckoning after it (timing what isn't planned now), the next one's time says it
    for (const later of [0, 46]) {
      await sayNow(client, (was, local) => ({ then_same: false, current: was.current && { ...was.current, end: at(local, 30 + later) }, next: was.next && { ...was.next, start: at(local, 30) } }))
      expect((await inDock().findByText(/· then Lab report/)).textContent).toMatch(/^· then Lab report/)
    }
    await sayNow(client, (was, local) => ({ then_same: false, current: was.current && { ...was.current, end: at(local, -5) } }))
    expect(await inDock().findByText(/· past its time · then Lab report/)).toBeTruthy()
    await friday.c("stop", { id: a.item_id })
  })

  it("ticks, says what's next, and stops with Done or Pause", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { user } = await openDock()
    expect(await inDock().findByText(a.title)).toBeTruthy()
    expect(inDock().getByText(timingSince)).toBeTruthy()
    // the timing dot's ring isn't cut off by the edge of the line it's in (16 Nov, a screenshot)
    const dot = dock()?.querySelector("[data-pulse]") as HTMLElement
    expect(dot.style.margin).toBe(`${RING}px`)
    expect(dot.style.boxShadow).toContain(`0 0 0 ${RING}px`)
    expect(inDock().getByText(/then /)).toBeTruthy()
    await user.click(inDock().getByRole("button", { name: "Pause the timer (Space)" }))
    expect((await waitForSent("stop")).body).toEqual({ id: a.item_id }) // which one, said since 23 Dec (the audit)
    // the pause has landed before the timer starts again: sent isn't done, and a stop landing after the start
    // left no timer on a busy machine (13 Nov)
    await waitFor(async () => expect((await friday.q<{ timer: unknown }>("status")).timer).toBeNull(), { timeout: 10_000 })
    await friday.c("start", { id: a.item_id })
    await waitFor(async () => expect((await friday.q<{ timer: unknown }>("status")).timer).toBeTruthy())
    cleanup() // the first page gone, so the bar read is the new one's
    const { user: again } = await openDock()
    await again.click(await inDock().findByTitle("Stop the timer and mark it done", {}, { timeout: 20_000 }))
    expect((await waitForSent("stop")).body).toEqual({ id: a.item_id, done: true })
    await friday.c("reopen", { id: a.item_id })
  })

  it("Space stops the timer it shows, by name (23 Dec, the audit: it stopped whichever was newest)", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { user } = await openDock()
    await inDock().findByText(timingSince)
    await user.keyboard(" ")
    expect((await waitForSent("stop")).body).toEqual({ id: a.item_id })
    await waitFor(async () => expect((await friday.q<{ timer: unknown }>("status")).timer).toBeNull(), { timeout: 10_000 })
  })

  it("switches to something else, or starts it alongside, and stops what's alongside", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { user } = await openDock()
    const swap = await inDock().findByRole("button", { name: "Do something else" })
    await user.click(swap)
    const instead = await inDock().findByText(/^Instead, with nothing going late:|^Nothing else fits right now/)
    const plus = inDock().queryAllByRole("button", { name: /alongside$/ })
    if (plus.length) {
      await user.click(plus[0])
      const started = (await waitForSent("start")).body as { id: number; alongside: boolean }
      expect(started.alongside).toBe(true)
      // what was timed goes on beside it, as an equal: a whole card of its own, ticking, with its own Pause and Done
      const first = await timerCard(a.item_id)
      expect(within(first).getByText(a.title)).toBeTruthy()
      await user.click(within(first).getByRole("button", { name: `Pause the timer on ${a.title}` }))
      expect((await waitForSent("stop")).body).toEqual({ id: a.item_id })
      await friday.c("start", { id: a.item_id, alongside: true })
      const { user: again } = await openDock()
      const other = await timerCard(started.id)
      await again.click(within(other).getByRole("button", { name: /^Done: stop the timer on / }))
      expect((await waitForSent("stop")).body).toEqual({ id: started.id, done: true })
      await friday.c("reopen", { id: started.id })
      await again.click(await inDock().findByRole("button", { name: "Do something else" }))
      const chip = inDock().getAllByRole("button").find((b) => b.getAttribute("title") === "Switch to it: what you're on stops") as HTMLElement
      await again.click(chip)
      expect((await waitForSent("start")).body).toMatchObject({ id: expect.any(Number) })
    } else {
      expect(instead.textContent).toMatch(/Nothing else fits/)
    }
    await friday.c("stop", {})
  })

  // 16 Dec, the user: "if there are concurrent timers for both to look equally as important being timed", and how it
  // "scales to more then two timers": up to 3 (DESIGN §8), each the whole card, in the order they were started
  it("times two or three things at once as equals: a whole card each, in the order started, each acting on its own", async () => {
    const all = await threeToTime()
    try {
      await friday.c("start", { id: all[0].id })
      await friday.c("start", { id: all[1].id, alongside: true })
      await openDock()
      await waitFor(() => expect(screen.getAllByTestId("timer")).toHaveLength(2), { timeout: 10_000 })
      expect(screen.queryByText(/Also timing/)).toBeNull()
      await friday.c("start", { id: all[2].id, alongside: true })
      const { user } = await openDock()
      await waitFor(() => expect(screen.getAllByTestId("timer")).toHaveLength(3), { timeout: 10_000 })
      const cards = screen.getAllByTestId("timer")
      expect(cards.map((c) => Number(c.dataset.timer))).toEqual(all.map((t) => t.id)) // oldest first
      // each the same: its name and clock at one size, its own Done, Pause, Switch and More, and its own fixes
      const sizes = (pick: (c: HTMLElement) => HTMLElement | null) => new Set(cards.map((c) => pick(c)?.style.fontSize))
      expect(sizes((c) => c.querySelector<HTMLElement>(".fr-h")).size).toBe(1)
      expect(sizes((c) => c.querySelector<HTMLElement>("span.tnum[style]:not([data-pulse])")).size).toBe(1)
      cards.forEach((card, i) => {
        const it = within(card)
        expect(it.getByText(all[i].title)).toBeTruthy()
        expect(it.getByRole("button", { name: `Done: stop the timer on ${all[i].title} and mark it done` })).toBeTruthy()
        expect(it.getByRole("button", { name: `Pause the timer on ${all[i].title}` })).toBeTruthy()
        expect(it.getByRole("button", { name: "Do something else" })).toBeTruthy()
        expect(it.getByRole("button", { name: `More: ${all[i].title}` })).toBeTruthy()
        expect(it.getByText("Wrong start time?")).toBeTruthy()
        expect(it.getByText("Forgot to stop?")).toBeTruthy()
      })
      expect(within(screen.getByTestId("timers")).getAllByText(/^then /)).toHaveLength(1) // what's next, once
      // each acts on its own timer: the first one's start fixed, the middle one paused, the last stopped as of earlier
      await user.click(within(await timerCard(all[0].id)).getByText("Wrong start time?"))
      await user.click(await within(await timerCard(all[0].id)).findByRole("button", { name: "Save" }))
      expect((await waitForSent("started_at")).body).toMatchObject({ id: all[0].id, at: expect.any(String) })
      await user.click(within(await timerCard(all[1].id)).getByRole("button", { name: `Pause the timer on ${all[1].title}` }))
      expect((await waitForSent("stop")).body).toEqual({ id: all[1].id })
      await user.click(within(await timerCard(all[2].id)).getByText("Forgot to stop?"))
      await user.click(await within(await timerCard(all[2].id)).findByRole("button", { name: "Stop then" }))
      expect((await waitForSent("stop")).body).toMatchObject({ id: all[2].id, done: false, at: expect.any(String) })
    } finally {
      for (const t of all) await friday.c("stop", { id: t.id }).catch(() => {})
      await waitFor(async () => expect((await friday.q<{ timer: unknown }>("status")).timer).toBeNull(), { timeout: 10_000 })
    }
  })

  // 15 Nov, a client: "timing two tasks at once but only one is getting recorded in the calendar as im doing it"
  it("draws both things being timed on the calendar while they run, side by side", async () => {
    const [a, b] = await work()
    await friday.c("start", { id: a.item_id })
    await friday.c("start", { id: b.item_id, alongside: true })
    await openDock("/")
    await waitFor(() => expect(document.querySelector('[data-timer-lane="1"]')).not.toBeNull(), { timeout: 10_000 })
    // the one started alongside becomes the main timer; the one before it goes on beside it
    expect(document.querySelector('[data-timer-lane="0"]')?.textContent).toContain(b.title)
    expect(document.querySelector('[data-timer-lane="1"]')?.textContent).toContain(a.title)
    await friday.c("stop", { id: b.item_id })
    await friday.c("stop", {})
  })

  it("offers More: switch, stuck, shove, pace and the task's detail", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { user } = await openDock()
    const more = await inDock().findByRole("button", { name: "More" })
    await user.click(more)
    for (const option of ["Switch", "Stuck", "Shove", "Pace", "Open"]) expect(inDock().getByRole("button", { name: new RegExp(`^${option}`) })).toBeTruthy()
    await user.click(inDock().getByRole("button", { name: /^Switch/ }))
    expect(await inDock().findByText(/^Instead, with nothing going late:|^Nothing else fits right now/)).toBeTruthy()
    await user.click(inDock().getByRole("button", { name: "More" }))
    await user.click(inDock().getByRole("button", { name: /^Stuck/ }))
    expect((await waitForSent("stuck")).body).toEqual({ id: a.item_id })
    await user.click(inDock().getByRole("button", { name: "More" }))
    await user.click(inDock().getByRole("button", { name: /^Pace/ }))
    expect(await screen.findByText(/Easy/)).toBeTruthy()
    await user.keyboard("{Escape}")
    await user.click(inDock().getByRole("button", { name: "More" }))
    await user.click(inDock().getByRole("button", { name: /^Shove/ }))
    await user.keyboard("{Escape}")
    await user.click(inDock().getByRole("button", { name: "More" }))
    await user.click(inDock().getByRole("button", { name: /^Open/ }))
    await waitFor(() => expect(window.location.hash).toBe(`#/todo?item=${a.item_id}`))
    await friday.c("stop", {})
  })

  it("stops a timer left running as of when you really stopped", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { user } = await openDock()
    await user.click(await inDock().findByRole("button", { name: "Forgot to stop?" }))
    const group = inDock().getByRole("group", { name: "When you stopped" })
    await user.click(within(group).getByRole("button", { name: "Cancel" }))
    expect(inDock().queryByRole("group", { name: "When you stopped" })).toBeNull()
    await user.click(inDock().getByRole("button", { name: "Forgot to stop?" }))
    await user.click(within(inDock().getByRole("group", { name: "When you stopped" })).getByRole("button", { name: "Stop then" }))
    const stop = (await waitForSent("stop")).body as { at: string; done: boolean }
    expect(stop.done).toBe(false)
    expect(stop.at).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/)
    await friday.c("start", { id: a.item_id })
    const { user: again } = await openDock()
    await again.click(await inDock().findByRole("button", { name: "Forgot to stop?" }))
    await again.click(within(inDock().getByRole("group", { name: "When you stopped" })).getByRole("button", { name: "Done then" }))
    expect((await waitForSent("stop")).body).toMatchObject({ done: true })
    await friday.c("reopen", { id: a.item_id })
  })

  // 8 Dec, the user: "can you also add changing the start time during the work session (simimlar how you can say
  // 'forgot to stop')"
  it("changes when you started what's timed, from its link or its time, the bar timing from then at once", async () => {
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const started = (await friday.q<Schemas["StatusOut"]>("status")).timer?.started as string
    const { user } = await openDock()
    await user.click(await inDock().findByRole("button", { name: "Wrong start time?" }))
    await user.click(within(inDock().getByRole("group", { name: "When you started" })).getByRole("button", { name: "Cancel" }))
    expect(inDock().queryByRole("group", { name: "When you started" })).toBeNull()
    await user.click(inDock().getByTitle("Click to change when you started")) // the time on the bar opens it too
    const box = within(inDock().getByRole("group", { name: "When you started" })).getByRole("textbox", { name: "Started at" })
    const began = fromMin(toMin(started) - 20) // twenty minutes before pressing Start
    const held = holdCommand("started_at") // what shows before the server answers is the page's own
    try {
      await user.clear(box)
      await user.type(box, `${clock(began)}{Enter}`)
      await waitFor(() => expect(inDock().getByTitle("Click to change when you started").textContent).toBe(clock(began)), { timeout: 2000 })
      expect(inDock().queryByRole("group", { name: "When you started" })).toBeNull()
    } finally {
      held.release()
      held.restore()
    }
    expect((await waitForSent("started_at")).body).toEqual({ id: a.item_id, at: began })
    await waitFor(async () => expect((await friday.q<Schemas["StatusOut"]>("status")).timer?.started).toBe(began))
    await friday.c("stop", {})
  })

  // 15 Nov: Settings → Appearance drew Minimal as a one-line pill, and the bar was the full one, narrower
  it("is a one-line pill in the minimal style: the dot, what's timed, Done and Pause; a tap opens the full bar", async () => {
    window.localStorage.setItem("friday-look-v8", JSON.stringify({ dockStyle: "Minimal" }))
    const [a] = await work()
    await friday.c("start", { id: a.item_id })
    const { user } = await openDock()
    const open = await inDock().findByRole("button", { name: `Open the Now bar: ${a.title}` }, { timeout: 20_000 })
    expect(dock().hasAttribute("data-pill")).toBe(true)
    expect(inDock().getByRole("button", { name: "Stop the timer and mark it done" })).toBeTruthy()
    expect(inDock().getByRole("button", { name: "Pause the timer (Space)" })).toBeTruthy()
    // one row: no estimate chips, no "Timing since", no Do something else or More until it's opened
    expect(inDock().queryByRole("button", { name: "15 minutes more" })).toBeNull()
    expect(inDock().queryByText(timingSince)).toBeNull()
    expect(inDock().queryByRole("button", { name: "Do something else" })).toBeNull()
    await user.click(open)
    expect(await inDock().findByRole("button", { name: "15 minutes more" })).toBeTruthy()
    expect(inDock().getByText(timingSince)).toBeTruthy()
    expect(inDock().getByRole("button", { name: "Do something else" })).toBeTruthy()
    expect(dock().hasAttribute("data-pill")).toBe(false)
    // its title folds it back
    await user.click(inDock().getByRole("button", { name: "Fold the Now bar" }))
    expect(await inDock().findByRole("button", { name: `Open the Now bar: ${a.title}` })).toBeTruthy()
    // opened, an action folds it back too
    await user.click(inDock().getByRole("button", { name: `Open the Now bar: ${a.title}` }))
    await user.click(await inDock().findByRole("button", { name: "Pause the timer (Space)" }))
    expect((await waitForSent("stop")).body).toEqual({ id: a.item_id })
    await waitFor(() => expect(dock().hasAttribute("data-pill")).toBe(true))
    await waitFor(async () => expect((await friday.q<{ timer: unknown }>("status")).timer).toBeNull(), { timeout: 10_000 })
  })

  // 21 Nov, the user: timing CATC, then lunch, then math, and the pill showed one of them ("i would like the two or
  // more timers to be next to each other")
  it("in the minimal style, two things timed and a meal show side by side on the pill, oldest first", async () => {
    window.localStorage.setItem("friday-look-v8", JSON.stringify({ dockStyle: "Minimal" }))
    const [a, b] = await work()
    await friday.c("start", { id: a.item_id })
    await friday.c("start", { id: b.item_id, alongside: true })
    const { client } = await openDock()
    await waitFor(() => expect(client.getQueryData(mealsKey())).toBeTruthy())
    await waitFor(() => expect(client.isFetching()).toBe(0))
    // 25 Nov: the meal's start is now on Friday's clock, as the timers' are; it was this machine's clock, and on a Mac
    // an hour west of Alex's zone the meal began an hour before the timers and came first
    const local = (await calendar()).now
    client.setQueryData<Schemas["MealsOut"]>(mealsKey(), (m) => m && { ...m, on: true, next: null, eating: { id: 9, kind: "lunch", date: local.slice(0, 10), start: local, end: null, minutes: null, skipped: false, item_id: null, nth: 1 } })
    try {
      const open = await inDock().findByRole("button", { name: `Open the Now bar: ${a.title}, ${b.title}, Lunch` }, { timeout: 20_000 })
      expect([...open.querySelectorAll("[data-going]")].map((g) => g.getAttribute("data-going"))).toEqual(["timer", "timer", "meal"])
      expect(within(open).getByText("Lunch")).toBeTruthy()
      expect(within(open).queryByText(/^\+\d/)).toBeNull() // not "+1"
      // Done and Pause act on the one started last
      expect(inDock().getByRole("button", { name: `Pause the timer on ${b.title} (Space)` })).toBeTruthy()
    } finally {
      // 25 Nov: stopped whatever happened above, so a failure here doesn't leave the next test timing these two
      await friday.c("stop", { id: a.item_id })
      await friday.c("stop", { id: b.item_id })
    }
  })

  it("free in the minimal style: Start now's chips wait in the opened bar, the first a round Start on the pill", async () => {
    window.localStorage.setItem("friday-look-v8", JSON.stringify({ dockStyle: "Minimal" }))
    const { user, client } = await openDock()
    await sayNow(client, (was, local) => ({
      current: null,
      current_source: "free",
      gap_minutes: 95,
      fits: [
        { item_id: 566, title: "MATH 1910 Written HW 8", minutes: 95, price: 250, slack_hours: 40 },
        { item_id: 569, title: "CHEM 2090 lab report 6", minutes: 95, price: 250, slack_hours: 180 },
      ],
      next: was.next ?? { key: "T1@x", item_id: 1, title: "Breakfast", area: null, preset: "Routine", estimated: false, start: at(local, 95), end: at(local, 125), pinned: null, tentative: false, fixed: false, cost: {}, state: null, background: false },
    }))
    const open = await inDock().findByRole("button", { name: /^Open the Now bar: Free until / })
    expect(inDock().queryByText("Start now:")).toBeNull()
    expect(inDock().queryByRole("button", { name: /^CHEM 2090 lab report 6/ })).toBeNull()
    expect(inDock().getByRole("button", { name: "Start MATH 1910 Written HW 8" })).toBeTruthy()
    await user.click(open)
    expect(await inDock().findByText("Start now:")).toBeTruthy()
    expect(inDock().getByRole("button", { name: /^CHEM 2090 lab report 6/ })).toBeTruthy()
  })

  it("marks the pill when a meal tap waits, and the opened bar has the tap", async () => {
    window.localStorage.setItem("friday-look-v8", JSON.stringify({ dockStyle: "Minimal" }))
    const { user, client } = await openDock()
    await waitFor(() => expect(client.getQueryData(mealsKey())).toBeTruthy())
    await waitFor(() => expect(client.isFetching()).toBe(0))
    client.setQueryData<Schemas["MealsOut"]>(mealsKey(), (m) => m && { ...m, on: true, eating: null, next: "lunch" })
    const open = await inDock().findByRole("button", { name: /^Open the Now bar: / })
    expect(inDock().queryByText("Lunch?")).toBeNull()
    expect(open.querySelector(".ph-bowl-food, [class*='bowl-food']")).not.toBeNull()
    await user.click(open)
    expect(await inDock().findByText("Lunch?")).toBeTruthy()
    expect(inDock().getByRole("button", { name: "Eating now" })).toBeTruthy()
  })
})

describe("between timers", () => {
  it("in a planned block: Start, or Resume with some done, and Done", async () => {
    const [a, b] = await work()
    const { user, client } = await openDock()
    await sayNow(client, (_, local) => ({ current: { ...a, start: at(local, -10), end: at(local, 50) }, current_source: "block" }))
    expect(await inDock().findByText(a.title)).toBeTruthy()
    expect(inDock().getByText(/^Now /)).toBeTruthy()
    expect(inDock().getByText(/ left$/)).toBeTruthy()
    await user.click(inDock().getByTitle(/^(Start|Resume) the timer/))
    expect((await waitForSent("start")).body).toEqual({ id: a.item_id })
    await friday.c("stop", {})
    await sayNow(client, (_, local) => ({ current: { ...b, start: at(local, -10), end: at(local, 50) }, current_source: "block" }))
    await user.click(await inDock().findByRole("button", { name: "Mark it done" }))
    expect((await waitForSent("done")).body).toEqual({ id: b.item_id })
    await friday.c("reopen", { id: b.item_id })
  })

  it("says Resume, with how much is done, for work already begun", async () => {
    const items = await friday.q<Schemas["ItemOut"][]>("items")
    const begun = items.find((i) => i.when !== "fixed" && i.done_min > 0) as Schemas["ItemOut"]
    const [a] = await work()
    const { client } = await openDock()
    await sayNow(client, (_, local) => ({ current: { ...a, item_id: begun.id, title: begun.title, start: at(local, -10), end: at(local, 50) }, current_source: "block" }))
    await waitFor(() => expect(inDock().getByTitle(/^Resume the timer: .* done so far/).textContent).toMatch("Resume"))
  })

  // 30 Nov, the user: "what does the bar under the assignment mean ... deos it mean percent of assignment completed":
  // it was how far through the planned block you were; now it is how much of the task is done, as To-do details says
  it("draws how much of the task is done along its top, not how far through the block you are", async () => {
    const items = await friday.q<Schemas["ItemOut"][]>("items")
    const begun = items.find((i) => i.when !== "fixed" && i.amount === "fixed" && i.done_min > 0 && (i.remaining_min ?? 0) > 0) as Schemas["ItemOut"]
    const [a] = await work()
    const { client } = await openDock()
    // ten minutes into an hour's block: the block's share would be 17%
    await sayNow(client, (_, local) => ({ current: { ...a, item_id: begun.id, title: begun.title, start: at(local, -10), end: at(local, 50) }, current_source: "block" }))
    const total = begun.done_min + (begun.remaining_min ?? 0)
    const line = () => inDock().getByRole("progressbar") // asked again: the class the server said first had its own
    await waitFor(() => expect(line().getAttribute("title")).toBe(`${dur(begun.done_min)} of ${dur(total)} done`))
    expect(line().getAttribute("aria-valuenow")).toBe(String(Math.round((begun.done_min / total) * 100)))
  })

  it("in a class: the class, until when, and what's after", async () => {
    const { client } = await openDock()
    const first = addDays((await calendar()).today, 4)
    const plan = await friday.q<Schemas["PlanOut"]>("plan", { start: `${first}T00:00`, end: `${addDays(first, 7)}T00:00` })
    const lecture = plan.fixed.find((f) => f.title === "MATH 1910 Lecture") as Schemas["ItemOut"]
    await sayNow(client, (_, local) => ({
      current: { key: `F${lecture.id}`, item_id: lecture.id, title: lecture.title, area: lecture.area, preset: lecture.preset, estimated: false, start: at(local, -20), end: at(local, 30), pinned: null, tentative: false, fixed: true, cost: {}, state: null, background: false },
      current_source: "event",
    }))
    expect(await inDock().findByText("MATH 1910 Lecture")).toBeTruthy()
    expect(inDock().getByText(/^Now, until /)).toBeTruthy()
    // a class: how much of it has gone, 20 minutes of 50 (the page's minute may be the one before the server's, or after)
    const line = inDock().getByRole("progressbar")
    expect(line.getAttribute("title")).toMatch(/^(19|20|21)m of 50m gone$/)
    expect(inDock().queryByRole("button", { name: "More" })).toBeNull()
  })

  it("free: how long, what's next, and what to start, one tap each", async () => {
    const { user, client } = await openDock()
    await sayNow(client, (was, local) => ({
      current: null,
      current_source: "free",
      next: was.next ?? null,
      gap_minutes: 95,
      fits: [
        { item_id: 566, title: "MATH 1910 Written HW 8", minutes: 95, price: 250, slack_hours: 40 },
        { item_id: 569, title: "CHEM 2090 lab report 6", minutes: 95, price: 250, slack_hours: 180 },
      ],
      ...(was.next ? {} : { next: { key: "T1@x", item_id: 1, title: "Breakfast", area: null, preset: "Routine", estimated: false, start: at(local, 95), end: at(local, 125), pinned: null, tentative: false, fixed: false, cost: {}, state: null, background: false } }),
    }))
    expect(await inDock().findByText(/^Free until /)).toBeTruthy()
    expect(inDock().getByText("Start now:")).toBeTruthy()
    await user.click(inDock().getByRole("button", { name: /^CHEM 2090 lab report 6/ }))
    expect((await waitForSent("start")).body).toEqual({ id: 569 })
    await friday.c("stop", {})
    await sayNow(client, () => ({ current: null, current_source: "free", next: null, gap_minutes: 0, fits: [] }))
    expect(await inDock().findByText("Free for the rest of today")).toBeTruthy()
    expect(inDock().getByText("Nothing needs this time. It's yours.")).toBeTruthy()
  })
})

describe("sleep and meals, tracked", () => {
  it("offers a nap and a snack when free, and says so while napping or eating, until you're done", async () => {
    await setting("sleep_tracking", { on: true })
    await setting("meal_tracking", { on: true })
    const { user, client } = await openDock()
    await sayNow(client, () => ({ current: null, current_source: "free", next: null, gap_minutes: 0, fits: [] }))
    await user.click(await inDock().findByRole("button", { name: /^Snack/ }))
    expect((await waitForSent("meal_start")).body).toEqual({ kind: "snack" })
    await eatenNone()
    await sayNow(client, () => ({ current: null, current_source: "free", next: null, gap_minutes: 0, fits: [] }))
    await user.click(await inDock().findByRole("button", { name: /^Nap/ }))
    expect((await waitForSent("nap_start")).body).toEqual({})
    expect(await inDock().findByText(/^Napping since /)).toBeTruthy()
    await nappedNone()
    // begun a while ago: the bar says since when, and ends it
    const now = (await calendar()).now
    await friday.c("nap_start", { at: at(now, -30) })
    const { user: again } = await openDock()
    expect(await inDock().findByText(/^Napping since /)).toBeTruthy()
    await again.click(inDock().getByRole("button", { name: "I'm up" }))
    expect(await waitForSent("nap_end")).toBeTruthy()
    await waitFor(async () => expect((await friday.q<Schemas["SleepOut"]>("sleep")).napping).toBeNull())
    await friday.c("meal_start", { kind: "snack", at: at(now, -20) })
    await openDock()
    await again.click(await inDock().findByRole("button", { name: "Done eating" }))
    expect(await waitForSent("meal_end")).toBeTruthy()
    await waitFor(async () => expect((await friday.q<Schemas["MealsOut"]>("meals")).eating).toBeNull())
  })

  it("asks, for a nap while timing, whether to stop timing it: stopped, kept, or no nap after all", async () => {
    // 16 Nov: "when you are starting a nap, if you are still in the middle of recording a task, ask whether to stop
    // that task or not" (it stopped the timer by itself, and only the one started last)
    await setting("sleep_tracking", { on: true })
    await setting("meal_tracking", { on: true }) // the snack after it, below
    const [a, b] = await work()
    await friday.c("start", { id: a.item_id })
    await friday.c("start", { id: b.item_id, alongside: true })
    const napFromMore = async () => {
      const { user } = await openDock()
      // two timed at once: each its own card, so its own More (16 Dec); the first one's
      await user.click(await inDock().findByRole("button", { name: `More: ${a.title}` }))
      await user.click(await inDock().findByRole("button", { name: /^Nap/ }, { timeout: 8000 }))
      const asked = await screen.findByRole("dialog", { name: "Taking a nap" })
      expect(within(asked).getByText(new RegExp(`You're timing ${a.title} and ${b.title}\\. Stop timing them while you nap\\?`))).toBeTruthy()
      return { user, asked }
    }
    const first = await napFromMore()
    expect(sent.some((c) => c.name === "stop" || c.name === "nap_start")).toBe(false) // nothing until you answer
    await first.user.click(within(first.asked).getByRole("button", { name: "Cancel" }))
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Taking a nap" })).toBeNull())
    await new Promise((r) => setTimeout(r, 300))
    expect(sent.some((c) => c.name === "stop" || c.name === "nap_start")).toBe(false) // called off: nothing sent
    const kept = await napFromMore()
    await kept.user.click(within(kept.asked).getByRole("button", { name: "Nap, keep timing" }))
    expect(await waitForSent("nap_start")).toBeTruthy()
    expect(sent.some((c) => c.name === "stop")).toBe(false)
    await nappedNone()
    await waitFor(async () => expect((await friday.q<Schemas["SleepOut"]>("sleep")).napping).toBeNull())
    const stopped = await napFromMore()
    await stopped.user.click(within(stopped.asked).getByRole("button", { name: "Stop timing and nap" }))
    await waitFor(() => expect(sent.filter((c) => c.name === "stop").map((c) => c.body)).toEqual([{ id: a.item_id }, { id: b.item_id }]))
    expect(await waitForSent("nap_start")).toBeTruthy()
    await nappedNone()
    await friday.c("start", { id: a.item_id })
    const { user: again } = await openDock()
    await again.click(await inDock().findByRole("button", { name: "More" }))
    await again.click(await inDock().findByRole("button", { name: /^Snack/ }))
    expect((await waitForSent("meal_start")).body).toEqual({ kind: "snack" })
    await eatenNone()
    await friday.c("stop", {})
  })

  it("offers the sleep tap that fits the hour", async () => {
    const { user, client } = await openDock()
    // a tap waits for the one before it to be saved
    const press = async (name: string) => {
      const button = await inDock().findByRole("button", { name })
      await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false))
      await user.click(button)
    }
    const tap = async (next: "up" | "ready" | "done" | "bed") => {
      await waitFor(() => expect(client.getQueryData(sleepKey())).toBeTruthy())
      await waitFor(() => expect(client.isFetching()).toBe(0))
      client.setQueryData<Schemas["SleepOut"]>(sleepKey(), (s) => s && { ...s, on: true, napping: null, next })
    }
    await tap("up")
    expect(await inDock().findByText("Just up?")).toBeTruthy()
    await press("I'm up")
    expect((await waitForSent("sleep_mark")).body).toEqual({ kind: "up" })
    await tap("ready")
    await press("Ready to work")
    expect((await waitForSent("sleep_mark")).body).toEqual({ kind: "ready" })
    await tap("done")
    expect(await inDock().findByText("Done with work for the night?")).toBeTruthy()
    await press("Going to bed")
    expect((await waitForSent("sleep_mark")).body).toEqual({ kind: "bed" })
    await tap("done")
    await press("Done with work")
    expect((await waitForSent("sleep_mark")).body).toEqual({ kind: "done" })
    await tap("bed")
    expect(await inDock().findByText("Heading to sleep?")).toBeTruthy()
  })

  it("asks about a meal at its time: eating now, or skip it; and another of the last one", async () => {
    await setting("meal_tracking", { on: true }) // its own, not the test before's: alone it failed (20 Nov)
    const { user, client } = await openDock()
    const meal = async (change: Partial<Schemas["MealsOut"]>) => {
      await waitFor(() => expect(client.getQueryData(mealsKey())).toBeTruthy())
      await waitFor(() => expect(client.isFetching()).toBe(0))
      client.setQueryData<Schemas["MealsOut"]>(mealsKey(), (m) => m && { ...m, on: true, eating: null, ...change })
    }
    await meal({ next: "lunch" })
    expect(await inDock().findByText("Lunch?")).toBeTruthy()
    await user.click(inDock().getByRole("button", { name: "Skip" }))
    expect((await waitForSent("meal_skip")).body).toEqual({ kind: "lunch" })
    await meal({ next: "dinner" })
    // clicked until it's sent, as below: Skip's own refresh can redraw the Dock under the click (23 Dec, a full run)
    const sentDinner = await waitFor(
      async () => {
        client.setQueryData<Schemas["MealsOut"]>(mealsKey(), (m) => m && { ...m, on: true, eating: null, next: "dinner" })
        await user.click(inDock().getByRole("button", { name: "Eating now" }))
        return waitForSent("meal_start", 1000)
      },
      { timeout: 20_000 },
    )
    expect(sentDinner.body).toEqual({ kind: "dinner" })
    await eatenNone()
    const free = { current: null, current_source: "free" as const, next: null, gap_minutes: 0, fits: [] }
    await sayNow(client, () => free)
    await meal({ next: null, again: "dinner" })
    // set again until it shows: the refresh "Eating now" started can land after it and put the server's meals back
    // (failed so under a full run's load in 0.6.1's gate, 19 Nov; alone it always passed). The free moment too: the
    // same refresh puts the server's now back, a lab until 4:25pm, and no meal is asked about during it (6 Dec, a
    // full run on a Linux server). One is made to land here, so the test meets it every time.
    await client.refetchQueries({ queryKey: ["now"] })
    // and clicked until it's sent: a refresh can redraw the Dock between finding the button and the click, which then
    // lands on a button no longer there (9 Dec, at 2pm: half the runs, with and without that day's changes)
    const sentAgain = await waitFor(
      async () => {
        client.setQueryData<Now>(["now"], (was) => was && { ...was, ...free })
        client.setQueryData<Schemas["MealsOut"]>(mealsKey(), (m) => m && { ...m, on: true, eating: null, next: null, again: "dinner" })
        await user.click(inDock().getByRole("button", { name: /^Another dinner/ }))
        return waitForSent("meal_start", 1000)
      },
      { timeout: 20_000 },
    )
    expect(sentAgain.body).toEqual({ kind: "dinner" })
  }, 60_000)

  it("draws a meal you're eating on the calendar, opening Insights → Meals", async () => {
    const now = (await calendar()).now
    await friday.c("meal_log", { kind: "snack", start: at(now, -60), end: at(now, -25) })
    const { user } = await openDock()
    const eaten = await waitFor(
      () => {
        const found = document.querySelector<HTMLElement>('[data-block-key^="M"]')
        expect(found).not.toBeNull()
        expect(found?.closest('[aria-busy="true"]'), "its days are still on their way: nothing there can be pressed yet").toBeNull()
        return found as HTMLElement
      },
      { timeout: 10_000 },
    )
    await user.click(eaten)
    await waitFor(() => expect(window.location.hash).toBe("#/insights?tab=meals"))
  })
})

describe("the room it takes", () => {
  // 15 Nov: with the sleep and meal rows up the bar stood taller than the Inbox's 80px of room, and Accept and
  // Decline sat under it where no scroll reached them. The bar says what it covers; the Inbox's columns end below it.
  // (happy-dom drops a padding with max() in it, so the columns' room is checked in Chrome: overflow-check.mjs)
  it("says how much of the window it covers, and nothing once it's gone", async () => {
    await openDock("/inbox")
    await waitFor(() => expect(document.documentElement.style.getPropertyValue("--fr-dock")).toMatch(/^[1-9]\d*px$/))
    cleanup()
    expect(document.documentElement.style.getPropertyValue("--fr-dock")).toBe("0px") // gone, it covers nothing
  })
})
