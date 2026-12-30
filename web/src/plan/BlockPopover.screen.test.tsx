// A block's card (BlockPopover) over Alex's weeks: what it is and why it's there, and everything it does to the
// block (start, pause, done, pin, unlock, tentative, skip, delete, try elsewhere, history), to an event (going or
// working through it, the task its time is for, its category, repeating, editing), to time you shoved, and to the
// past (a sitting's times, work counted done). Each test opens the card a week ahead, where every block is to come.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { addDays } from "@/lib/time"
import { asCalendarRepeat, friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"

type Plan = Schemas["PlanOut"]
type Block = Schemas["BlockOut"]
type Item = Schemas["ItemOut"]

const today = async () => (await friday.q<Schemas["CalendarOut"]>("calendar", { start: "2026-01-01", days: "1" })).today

async function settled() {
  const until = Date.now() + 60_000
  for (;;) {
    const s = await friday.q<Schemas["StatusOut"]>("status")
    if (s.plan_generation === s.generation || Date.now() > until) return s
    await new Promise((r) => setTimeout(r, 400))
  }
}

/** Friday's timer on `id`, or on nothing, as the server has it. */
async function timerIs(id: number | null) {
  await waitFor(async () => expect((await friday.q<Schemas["StatusOut"]>("status")).timer?.item_id ?? null).toBe(id), { timeout: 10_000 })
}

/** The plan from today to the end of the two weeks, once Friday has finished replanning. */
async function nextWeek(): Promise<Plan> {
  await settled()
  const first = await today()
  for (let tries = 0; ; tries++) {
    const plan = await friday.q<Plan>("plan", { start: `${first}T00:00`, end: `${addDays(first, 14)}T00:00` })
    if (plan.blocks || tries > 10) return plan // asked mid-replan, it can answer with an error: ask again
    await new Promise((r) => setTimeout(r, 500))
  }
}

/** A block still to come, one per task, by what it is. */
async function blockOf(test: (b: Block) => boolean, skip = 0): Promise<Block> {
  const seen = new Set<number>()
  const found = (await nextWeek()).blocks.filter((b) => b.key.startsWith("T") && !b.state && test(b) && !seen.has(b.item_id) && seen.add(b.item_id))
  return found[skip] ?? found[0]
}
const assignment = (b: Block) => b.preset === "Assignment"

const box = (key: string) => document.querySelector<HTMLElement>(`[data-block-key="${CSS.escape(key)}"]`)
const card = () => document.querySelector<HTMLElement>("aside.fr-block-card")
const inCard = () => within(card() as HTMLElement)

/** The plan at the week of `at` (a block or an event), with its card open; the page opened before is closed. */
async function openCard(at: { key: string; start: string } | Block) {
  const key = at.key
  cleanup()
  const opened = await openFriday("/")
  const ahead = Math.floor((Date.parse(`${at.start.slice(0, 10)}T00:00:00Z`) - Date.parse(`${await today()}T00:00:00Z`) + 3 * 86_400_000) / (7 * 86_400_000))
  for (let n = 0; n < ahead; n++) await opened.user.click(screen.getByRole("button", { name: "Next" }))
  await waitFor(() => expect(box(key)).not.toBeNull(), { timeout: 15_000 })
  await opened.user.click(box(key) as HTMLElement)
  await detailed()
  return opened
}

/** The card, once its item's detail has come (its facts show). */
async function detailed() {
  await waitFor(() => expect(card()?.textContent).toMatch(/Deadline|Calendar|Time you took back/), { timeout: 10_000 }) // a shoved card says what it is
}

/** An event's card key and time. */
const ofEvent = (e: Item) => ({ key: `F${e.id}`, start: e.start as string })

/** The block of item `id` a week on, wherever the plan has it now. */
const blockFor = (id: number) => blockOf((b) => b.item_id === id)

describe("a planned block's card", () => {
  it("says what it is, when, why there, and what's left", async () => {
    const block = await blockOf(assignment)
    await openCard(block)
    expect(inCard().getByText(block.title)).toBeTruthy()
    expect(inCard().getByText("Planned · Friday decides")).toBeTruthy()
    expect(await inCard().findByText("Why this time")).toBeTruthy()
    for (const fact of ["Due", "Deadline"]) expect(inCard().getByText(fact)).toBeTruthy()
    expect(inCard().getByText("Hard deadline")).toBeTruthy()
    expect(inCard().getByText("Double-click its time on the calendar to type a new one")).toBeTruthy()
  })

  it("starts the timer on it, then pauses it or finishes it from the card", async () => {
    const block = await blockOf(assignment)
    const { user } = await openCard(block)
    await user.click(inCard().getByRole("button", { name: /^(Start|Resume)/ }))
    expect((await waitForSent("start")).body).toEqual({ id: block.item_id })
    expect(card()).not.toBeNull() // the card stays open (12 Nov)
    await openCard(await blockFor(block.item_id))
    await user.click(await inCard().findByRole("button", { name: /^Pause/ }, { timeout: 10_000 }))
    expect((await waitForSent("stop")).body).toEqual({ id: block.item_id })
    await timerIs(null) // the pause has landed before the timer starts again
    await friday.c("start", { id: block.item_id })
    await timerIs(block.item_id)
    await openCard(await blockFor(block.item_id))
    await inCard().findByRole("button", { name: /^Pause/ }, { timeout: 10_000 }) // the card knows it's being timed
    await user.click(await inCard().findByRole("button", { name: /^Done/ }))
    expect((await waitForSent("stop")).body).toEqual({ id: block.item_id, done: true })
    await friday.c("reopen", { id: block.item_id })
  })

  it("switches to it from what's being timed, or times it alongside", async () => {
    const running = await blockOf(assignment, 1)
    await friday.c("start", { id: running.item_id })
    const block = await blockOf(assignment, 2)
    const { user } = await openCard(block)
    const switching = await inCard().findByRole("button", { name: /^Switch/ })
    expect(switching.getAttribute("title")).toMatch(/stops$/)
    await user.click(inCard().getByRole("button", { name: /^Alongside/ }))
    expect((await waitForSent("start")).body).toEqual({ id: block.item_id, alongside: true })
    await friday.c("stop", { id: block.item_id })
    await openCard(await blockFor(block.item_id))
    await user.click(await inCard().findByRole("button", { name: /^Switch/ }))
    expect((await waitForSent("start")).body).toEqual({ id: block.item_id })
    await friday.c("stop", {})
  })

  it("ticks it off with Done", async () => {
    const block = await blockOf(assignment, 3)
    const { user } = await openCard(block)
    await user.click(inCard().getByRole("button", { name: /^Done\s*Ticks it off/ }))
    expect((await waitForSent("done")).body).toEqual({ id: block.item_id })
    await friday.c("reopen", { id: block.item_id })
  })

  it("pins it where it is, then lets Friday decide again", async () => {
    const block = await blockOf(assignment)
    const { user } = await openCard(block)
    await user.click(inCard().getByRole("button", { name: "Pin here" }))
    expect((await waitForSent("pin")).body).toEqual({ id: block.item_id, start: block.start, end: block.end, kind: "preferred", from_start: block.start, from_end: block.end })
    const pinned = await blockOf((b) => b.item_id === block.item_id && b.pinned === "preferred")
    await openCard(pinned)
    expect(inCard().getByText("Pinned here · resists moving")).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Unpin" }))
    expect((await waitForSent("unpin")).body).toEqual({ id: block.item_id })
  })

  it("unlocks a locked block, leaving it pinned there", async () => {
    const block = await blockOf(assignment, 1)
    await friday.c("pin", { id: block.item_id, start: block.start, end: block.end, kind: "locked", from_start: block.start, from_end: block.end })
    const locked = await blockOf((b) => b.item_id === block.item_id && b.pinned === "locked")
    const { user } = await openCard(locked)
    expect(inCard().getByText("Locked · won’t move")).toBeTruthy()
    expect(inCard().queryByRole("button", { name: "Pin here" })).toBeNull()
    await user.click(inCard().getByRole("button", { name: "Unlock" }))
    expect((await waitForSent("pin")).body).toMatchObject({ id: block.item_id, kind: "preferred" })
    await friday.c("unpin", { id: block.item_id })
  })

  it("plans it loosely when it might not happen, and as usual again", async () => {
    // one due within the week: work that might not happen is planned nearer its due, so one due weeks off leaves the
    // plan's two weeks once it's tentative (as before 17 Nov; the sample's own block 2 now is such work)
    const by = `${addDays(await today(), 5)}T23:59`
    const soon = new Set((await friday.q<{ id: number; due: string | null }[]>("items")).filter((i) => i.due && i.due <= by).map((i) => i.id))
    const block = await blockOf((b) => assignment(b) && soon.has(b.item_id))
    const { user } = await openCard(block)
    await user.click(await inCard().findByRole("button", { name: "Might not happen" }))
    expect((await waitForSent("edit")).body).toEqual({ id: block.item_id, certainty: "tentative" })
    await openCard(await blockFor(block.item_id))
    await user.click(await inCard().findByRole("button", { name: "It will happen" }))
    expect((await waitForSent("edit")).body).toEqual({ id: block.item_id, certainty: "planned" })
  })

  it("finds the cheapest other place for it and moves it there, and shows its history", async () => {
    const block = await blockOf(assignment)
    const { user } = await openCard(block)
    await user.click(inCard().getByRole("button", { name: "History" }))
    expect(inCard().getByRole("button", { name: "History" }).getAttribute("aria-expanded")).toBe("true")
    // what was done to it, by whom
    await waitFor(() => expect(inCard().queryAllByText(/· (You|Friday)/).length + inCard().queryAllByText("Nothing done here yet.").length).toBeGreaterThan(0))
    await user.click(inCard().getByRole("button", { name: "Try elsewhere" }))
    await waitFor(() => expect(inCard().queryByText("Looking for the cheapest other place…")).toBeNull(), { timeout: 20_000 })
    const move = inCard().queryByRole("button", { name: "Move there" })
    if (move) {
      expect(inCard().getByText(/costs (no more|[\d.]+ points more)/)).toBeTruthy()
      // it moves on the calendar at once, before Friday answers (the audit, 12 Nov: it stayed put until the replan)
      const real = window.fetch
      let answer = () => {}
      const held = new Promise<void>((go) => (answer = go))
      window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).includes("/api/c/pin")) {
          sent.push({ name: "pin", body: JSON.parse(String(init?.body)) }) // said as sent, then held
          await held
        }
        return real(input, init)
      }) as typeof fetch
      try {
        await user.click(move)
        const pin = (await waitForSent("pin")).body as { start: string }
        expect(pin).toMatchObject({ id: block.item_id, kind: "preferred", from_start: block.start })
        expect(card()).toBeNull()
        // gone from where it was at once (its new place may be a day not on screen, late in the day)
        await waitFor(() => expect(box(block.key)).toBeNull(), { timeout: 2000 })
      } finally {
        answer()
        window.fetch = real
      }
    } else {
      expect(inCard().getByText(/^Nowhere else/)).toBeTruthy()
    }
  })

  it("deletes it from the card, or with Delete", async () => {
    const day = addDays(await today(), 6)
    for (const title of ["Return library books", "Email the TA"]) {
      await friday.c("add", { title, when: "window", release: `${day}T00:00`, due: `${day}T23:00`, amount: "fixed", duration_min: 30 })
    }
    const first = await blockOf((b) => b.title === "Return library books")
    const { user } = await openCard(first)
    await user.click(inCard().getByRole("button", { name: "Delete" }))
    expect((await waitForSent("drop")).body).toEqual({ id: first.item_id })
    const second = await blockOf((b) => b.title === "Email the TA")
    await openCard(second)
    await user.keyboard("{Delete}")
    expect((await waitForSent("drop")).body).toEqual({ id: second.item_id })
    await waitFor(() => expect(card()).toBeNull())
  })
})

describe("the card's changes, at once", () => {
  // 17 Dec, the user: every action shows at once, "even if there is actually something being done in the backend";
  // the audit: the card's Skip and Unpin waited for the plan to be read again

  it("takes a skipped time off the calendar before Friday answers", async () => {
    const meal = await blockOf((b) => b.title === "Lunch", 2)
    const { user } = await openCard(meal)
    await inCard().findByRole("button", { name: "Skip this one" })
    const held = holdCommand("skip")
    try {
      await user.click(inCard().getByRole("button", { name: "Skip this one" }))
      await waitFor(() => expect(box(meal.key)).toBeNull(), { timeout: 1000 })
    } finally {
      held.release()
      held.restore()
    }
    expect((await waitForSent("skip")).body).toEqual({ id: meal.item_id })
  })

  it("lets Friday decide again before it answers", async () => {
    const block = await blockOf(assignment, 2)
    await friday.c("pin", { id: block.item_id, start: block.start, end: block.end, kind: "preferred", from_start: block.start, from_end: block.end })
    const pinned = await blockOf((b) => b.item_id === block.item_id && b.pinned === "preferred")
    const { user } = await openCard(pinned)
    const held = holdCommand("unpin")
    try {
      await user.click(inCard().getByRole("button", { name: "Unpin" }))
      await inCard().findByRole("button", { name: "Pin here" }, { timeout: 1000 })
    } finally {
      held.release()
      held.restore()
    }
    expect((await waitForSent("unpin")).body).toEqual({ id: block.item_id })
  })
})

describe("a repeating block's card", () => {
  it("skips one occurrence, and asks which when it's deleted", async () => {
    const meal = await blockOf((b) => b.title === "Lunch")
    const { user } = await openCard(meal)
    expect(await inCard().findByText(/^Repeats/)).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Skip this one" }))
    expect((await waitForSent("skip")).body).toEqual({ id: meal.item_id })
    const another = await blockOf((b) => b.title === "Lunch", 1)
    await openCard(another)
    await inCard().findByRole("button", { name: "Skip this one" })
    await user.click(inCard().getByRole("button", { name: "Delete" }))
    expect(inCard().getByRole("button", { name: "From this one on" })).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Just this one" }))
    expect((await waitForSent("skip")).body).toEqual({ id: another.item_id })
  })

  it("deletes a series from this time on when asked by Backspace", async () => {
    const chore = await blockOf((b) => b.title === "Laundry")
    const { user } = await openCard(chore)
    await waitFor(() => expect(inCard().getByText(/^Repeats/)).toBeTruthy())
    await user.keyboard("{Backspace}")
    await user.click(await inCard().findByRole("button", { name: "From this one on" }))
    expect((await waitForSent("series_delete")).body).toEqual({ id: expect.any(Number), from_id: chore.item_id }) // 1 Dec
  })
})

describe("an event's card", () => {
  const lecture = async (title = "MATH 1910 Lecture", n = 0) => (await nextWeek()).fixed.filter((f) => f.title === title)[n] as Item

  // 6 Dec, the user: classes deleted here stayed on their Google calendar; their choice "Ask each time". A repeat of
  // the test's own, so the sample's lectures stay for the tests after it.
  const seminar = async (title: string) => {
    const day = addDays(await today(), 2)
    await friday.c("add", { title, when: "fixed", start: `${day}T15:00`, end: `${day}T16:00`, every: "rrule:FREQ=DAILY;COUNT=3" })
    await settled()
    return (await nextWeek()).fixed.find((f) => f.title === title) as Item
  }

  it("asks whether a calendar's own repeat goes from the calendar too, From this one on", async () => {
    const event = await seminar("Seminar on the calendar")
    const marked = asCalendarRepeat(event.series_id as number)
    try {
      const { user } = await openCard(ofEvent(event))
      await user.click(inCard().getByRole("button", { name: "Delete" }))
      await user.click(inCard().getByRole("button", { name: "From this one on" }))
      const asked = inCard().getByRole("group", { name: "Delete it from your calendar too?" })
      expect(within(asked).getByRole("button", { name: "Only in Friday" })).toBeTruthy()
      await user.click(within(asked).getByRole("button", { name: "On your calendar too" }))
      expect((await waitForSent("series_delete")).body).toEqual({ id: event.series_id, from_id: event.id, from_calendar: true })
    } finally {
      marked.restore()
    }
  })

  it("Only in Friday leaves a calendar's repeat on the calendar; one of Friday's own isn't asked", async () => {
    const event = await seminar("Seminar only here")
    const marked = asCalendarRepeat(event.series_id as number)
    try {
      const { user } = await openCard(ofEvent(event))
      await user.click(inCard().getByRole("button", { name: "Delete" }))
      await user.click(inCard().getByRole("button", { name: "From this one on" }))
      await user.click(inCard().getByRole("button", { name: "Only in Friday" }))
      expect((await waitForSent("series_delete")).body).toEqual({ id: event.series_id, from_id: event.id })
    } finally {
      marked.restore()
    }
    const own = await seminar("Seminar of Friday's own")
    const { user } = await openCard(ofEvent(own))
    await user.click(inCard().getByRole("button", { name: "Delete" }))
    await user.click(inCard().getByRole("button", { name: "From this one on" }))
    expect((await waitForSent("series_delete")).body).toEqual({ id: own.series_id, from_id: own.id })
  })

  it("says its calendar, color and category, and that it repeats", async () => {
    const event = await lecture()
    await openCard(ofEvent(event))
    expect(inCard().getByText("Fixed time")).toBeTruthy()
    expect(inCard().getAllByText("Cornell Classes").length).toBeGreaterThan(0)
    for (const fact of ["Calendar", "Color", "Notes", "Category"]) expect(inCard().getByText(fact)).toBeTruthy()
    expect(await inCard().findByText(/^Repeats/)).toBeTruthy()
    expect((await inCard().findByRole("radio", { name: /^I'm going/ }, { timeout: 5000 })).getAttribute("aria-checked")).toBe("true")
  })

  it("makes one of its times the last, the ones before staying (4 Dec: a repeating event's stop date)", async () => {
    const event = await lecture("MATH 1910 Lecture", 1)
    const { user } = await openCard(ofEvent(event))
    await user.click(await inCard().findByRole("button", { name: "Make this the last one" }))
    expect((await waitForSent("series_end")).body).toEqual({ id: event.series_id, last_id: event.id })
    const day = (event.start as string).slice(0, 10)
    await waitFor(async () => expect((await friday.q<Schemas["SeriesRow"][]>("series_list")).find((r) => r.id === event.series_id)?.ends).toBe(day), { timeout: 10_000 })
    const left = (await nextWeek()).fixed.filter((f) => f.title === "MATH 1910 Lecture").map((f) => (f.start as string).slice(0, 10))
    expect(left.length).toBeGreaterThan(0)
    expect(left.every((d) => d <= day)).toBe(true) // none after it; the first, before it, still there
  })

  it("changes its color from the card, and back to automatic", async () => {
    // 17 Nov, a client's notes: the Color row "is not editable"
    const event = await lecture("MATH 1910 Lecture", 1)
    const { user } = await openCard(ofEvent(event))
    await user.click(await inCard().findByRole("button", { name: /^Color: / }))
    await user.click(inCard().getByRole("radio", { name: "Ochre" }))
    expect(inCard().getByRole("radio", { name: "Ochre" }).getAttribute("aria-checked")).toBe("true") // at once
    expect(inCard().getByRole("button", { name: /^Color: Ochre/ })).toBeTruthy()
    expect((await waitForSent("edit")).body).toEqual({ id: event.id, color: "yellow" })
    await user.click(inCard().getByRole("radio", { name: "Automatic" }))
    expect((await waitForSent("edit")).body).toEqual({ id: event.id, color: null })
  })

  it("changes its category from the card", async () => {
    const event = await lecture()
    const { user } = await openCard(ofEvent(event))
    await user.click(inCard().getByRole("button", { name: `Category of ${event.title}` }))
    const options = screen.getAllByRole("option")
    const other = options.find((o) => o.getAttribute("aria-selected") !== "true" && o.textContent !== "None") as HTMLElement
    await user.click(other)
    expect((await waitForSent("event_category")).body).toEqual({ id: event.id, category: other.textContent })
  })

  it("is worked through, its time for any work or a to-do first, and gone to again", async () => {
    const event = await lecture("ENGL 1170 Seminar")
    const { user } = await openCard(ofEvent(event))
    await user.click(await inCard().findByRole("radio", { name: /^Work through it/ }, { timeout: 5000 }))
    expect((await waitForSent("event_choice")).body).toEqual({ id: event.id, choice: "through" })
    expect(inCard().getByRole("radio", { name: /^Work through it/ }).getAttribute("aria-checked")).toBe("true")
    expect(inCard().getByText("Any work Friday picks.")).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Pick a to-do" }))
    const find = inCard().getByRole("textbox", { name: "Find a task" })
    await user.type(find, "no such task anywhere")
    expect(inCard().getByText("No task by that name.")).toBeTruthy()
    await user.clear(find)
    await user.type(find, "CHEM")
    // the event comes back worked through meanwhile and the card redraws: the pick is made on the list as it is then
    const seen: { held: Awaited<ReturnType<typeof waitForSent>> | null } = { held: null } // read once, kept here
    await waitFor(
      async () => {
        const task = inCard().queryAllByRole("button").find((b) => /^CHEM 2090 lab report/.test(b.textContent ?? ""))
        if (!sent.some((c) => c.name === "event_hold") && task) await user.click(task)
        seen.held ??= await waitForSent("event_hold", 300)
      },
      { timeout: 10_000 },
    )
    expect(seen.held?.body).toMatchObject({ id: event.id, task_id: expect.any(Number) })
    expect(inCard().getByText(/^Time for CHEM 2090 lab report/)).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Change" }))
    await user.click(inCard().getByRole("button", { name: "Cancel" }))
    await user.click(inCard().getByRole("button", { name: "Any work" }))
    expect((await waitForSent("event_hold")).body).toEqual({ id: event.id })
    // worked through still: going again puts its time back
    await settled()
    await openCard(ofEvent(event))
    await waitFor(() => expect(inCard().getByRole("radio", { name: /^Work through it/ }).getAttribute("aria-checked")).toBe("true"))
    await user.click(inCard().getByRole("radio", { name: /^I'm going/ }))
    expect((await waitForSent("event_choice")).body).toEqual({ id: event.id, choice: "going" })
    expect(inCard().getByRole("radio", { name: /^I'm going/ }).getAttribute("aria-checked")).toBe("true") // still open
  })

  it("is skipped: not going, crossed out, its time free; not the same as working through it", async () => {
    const event = await lecture("ENGL 1170 Seminar", 1)
    const { user } = await openCard(ofEvent(event))
    await user.click(await inCard().findByRole("radio", { name: /^Skip it/ }, { timeout: 5000 }))
    expect((await waitForSent("event_choice")).body).toEqual({ id: event.id, choice: "skip" })
    // the card stays open on its new choice (12 Nov: "when i hit skip it, the sidebar shouldn't close")
    expect(inCard().getByRole("radio", { name: /^Skip it/ }).getAttribute("aria-checked")).toBe("true")
    await waitFor(async () => expect(((await friday.q("item", { id: String(event.id) })) as { item: Item }).item.left_out).toBe("skipped"))
    await settled()
    await openCard(ofEvent(event))
    await waitFor(() => expect(inCard().getByRole("radio", { name: /^Skip it/ }).getAttribute("aria-checked")).toBe("true"))
    expect(inCard().getByRole("radio", { name: /^Work through it/ }).getAttribute("aria-checked")).toBe("false")
  })

  it("is crossed out on the calendar the moment you skip it, before Friday answers (18 Dec)", async () => {
    // the audit for "every action instant": the card said Skip it at once, the calendar only once the plan came
    const event = await seminar("Reading group")
    const { user } = await openCard(ofEvent(event))
    const held = holdCommand("event_choice")
    try {
      await user.click(await inCard().findByRole("radio", { name: /^Skip it/ }, { timeout: 5000 }))
      await waitFor(() => expect(box(`F${event.id}`)?.querySelector('[title*="not counted as busy"]')).not.toBeNull(), { timeout: 1000 })
    } finally {
      held.release()
      held.restore()
    }
    expect((await waitForSent("event_choice")).body).toEqual({ id: event.id, choice: "skip" })
    await user.click(inCard().getByRole("radio", { name: /^I'm going/ }))
    await waitFor(() => expect(box(`F${event.id}`)?.querySelector('[title*="not counted as busy"]')).toBeNull(), { timeout: 1000 })
    await waitForSent("event_choice")
  })

  it("goes back to what it was when Friday refuses the choice", async () => {
    // the audit, 12 Nov: Skip it stayed chosen on the card after the server said no, though nothing had changed
    const event = await lecture("ENGL 1170 Seminar", 2)
    const { user } = await openCard(ofEvent(event))
    const going = await inCard().findByRole("radio", { name: /^I'm going/ }, { timeout: 5000 })
    expect(going.getAttribute("aria-checked")).toBe("true")
    const real = window.fetch
    window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes("/api/c/event_choice") ? new Response(JSON.stringify({ message: "Friday couldn't save that" }), { status: 500 }) : real(input, init)) as typeof fetch
    try {
      await user.click(inCard().getByRole("radio", { name: /^Skip it/ }))
      expect(await screen.findByText("Friday couldn't save that")).toBeTruthy()
      await waitFor(() => expect(inCard().getByRole("radio", { name: /^I'm going/ }).getAttribute("aria-checked")).toBe("true"))
      expect(inCard().getByRole("radio", { name: /^Skip it/ }).getAttribute("aria-checked")).toBe("false")
    } finally {
      window.fetch = real
    }
  })

  it("asks whether an event's time is for the task its name suggests", async () => {
    const day = addDays(await today(), 5)
    await friday.c("add", { title: "CHEM 2090 lab report 6 writing time", when: "fixed", start: `${day}T16:30`, end: `${day}T17:30` })
    const event = (await nextWeek()).fixed.find((f) => f.title === "CHEM 2090 lab report 6 writing time") as Item
    const { user } = await openCard(ofEvent(event))
    expect(await inCard().findByText(/^Is this time for CHEM 2090 lab report 6\?/)).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Yes" }))
    expect((await waitForSent("event_hold")).body).toMatchObject({ id: event.id, task_id: expect.any(Number) })
    // held: once the event comes back with it, the card says whose time it is
    expect(await inCard().findByText("Time for CHEM 2090 lab report 6", {}, { timeout: 10_000 })).toBeTruthy()
    await user.click(inCard().getByRole("button", { name: "Free it" }))
    expect((await waitForSent("event_hold")).body).toEqual({ id: event.id })
  })

  it("offers a free event the three choices, worked through until you choose, and no separate button for a task", async () => {
    // 16 Nov, a client's note: events marked free in their calendar had only "Use this time for a task"
    const day = addDays(await today(), 5)
    await friday.c("add", { title: "Open studio hours", when: "fixed", start: `${day}T13:00`, end: `${day}T14:00`, free: true })
    const event = (await nextWeek()).fixed.find((f) => f.title === "Open studio hours") as Item
    const { user } = await openCard(ofEvent(event))
    expect((await inCard().findByRole("radio", { name: /^Work through it/ }, { timeout: 5000 })).getAttribute("aria-checked")).toBe("true")
    expect(inCard().getByRole("radio", { name: /^I'm going/ }).getAttribute("aria-checked")).toBe("false")
    expect(inCard().queryByRole("button", { name: /Use this time for a task/ })).toBeNull()
    expect(inCard().getByRole("button", { name: "Pick a to-do" })).toBeTruthy() // what that button did, under Work through it
    await user.click(inCard().getByRole("radio", { name: /^I'm going/ }))
    expect((await waitForSent("event_choice")).body).toEqual({ id: event.id, choice: "going" })
    expect(inCard().getByRole("radio", { name: /^I'm going/ }).getAttribute("aria-checked")).toBe("true") // at once
  })

  it("makes an event of your own repeat, and opens it in the drawer to edit", async () => {
    const day = addDays(await today(), 5)
    await friday.c("add", { title: "Coffee with Priya", when: "fixed", start: `${day}T15:00`, end: `${day}T15:45` })
    const event = (await nextWeek()).fixed.find((f) => f.title === "Coffee with Priya") as Item
    const { user } = await openCard(ofEvent(event))
    expect(inCard().getAllByText("Friday").length).toBeGreaterThan(0) // the calendar: Friday's own
    await user.click(inCard().getByRole("button", { name: "Repeats" }))
    const weekly = screen.getAllByRole("option").find((o) => /^Every week|weekly/i.test(o.textContent ?? "")) ?? screen.getAllByRole("option")[1]
    await user.click(weekly)
    expect((await waitForSent("repeat")).body).toMatchObject({ id: event.id, every: expect.any(String) })
    await openCard(ofEvent(event))
    await user.click(inCard().getByRole("button", { name: /^Edit/ }))
    expect(card()).toBeNull()
    expect((await screen.findAllByDisplayValue("Coffee with Priya")).length).toBeGreaterThan(0)
  })

  it("gives shoved time back to the plan", async () => {
    const day = addDays(await today(), 5)
    const weekday = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][new Date(`${day}T12:00:00Z`).getUTCDay()]
    const shoved = await friday.c<{ result: { created: number[] } }>("shove", { range: `21:00-22:00 ${weekday}`, decision: "shove_anyway" })
    const id = shoved.result.created[0]
    const { user } = await openCard({ key: `F${id}`, start: `${day}T21:00` })
    expect(box(`F${id}`)?.textContent).toMatch(/^Your time/)
    // what it is, in words: no category, calendar, color or notes of its own (17 Nov, a client's notes)
    expect(await inCard().findByText(/^Time you took back from the plan: Friday plans no work here/)).toBeTruthy()
    for (const fact of ["Category", "Calendar", "Color", "Notes"]) expect(inCard().queryByText(fact)).toBeNull()
    await user.click(await inCard().findByRole("button", { name: /Give it back/ }))
    expect((await waitForSent("unshove")).body).toEqual({ id })
  })
})

describe("the past's cards", () => {
  /** This week's plan around today, where the past is. */
  const thisWeek = async () => {
    const first = addDays(await today(), -3)
    return friday.q<Plan>("plan", { start: `${first}T00:00`, end: `${addDays(first, 7)}T00:00` })
  }
  const open = async (key: string) => {
    cleanup()
    const opened = await openFriday("/")
    await waitFor(() => expect(box(key)).not.toBeNull(), { timeout: 15_000 })
    await opened.user.click(box(key) as HTMLElement)
    await detailed()
    return opened
  }
  const long = (b: { start: string; end: string }) => Date.parse(`${b.end}:00Z`) - Date.parse(`${b.start}:00Z`) >= 30 * 60_000

  it("puts a sitting's times right, or removes it", async () => {
    const sitting = ((await thisWeek()).sessions ?? []).find(long) as Block
    const { user } = await open(sitting.key)
    expect(inCard().getByText("Timed · when you worked on it")).toBeTruthy()
    expect(inCard().queryByRole("button", { name: "Delete" })).toBeNull()
    await user.click(inCard().getByRole("button", { name: "Change when you worked" }))
    const group = inCard().getByRole("group", { name: "When you worked" })
    expect(within(group).getByLabelText("Started")).toBeTruthy()
    await user.click(within(group).getByRole("button", { name: "Cancel" }))
    await user.click(inCard().getByRole("button", { name: "Change when you worked" }))
    await user.click(inCard().getByRole("button", { name: /Save/ }))
    expect((await waitForSent("sitting_edit")).body).toMatchObject({ id: sitting.item_id, start: sitting.start, end: sitting.end, new_start: sitting.start, new_end: sitting.end })
    await waitFor(() => expect(card()).toBeNull())
    await user.click(box(sitting.key) as HTMLElement)
    await user.click(await inCard().findByRole("button", { name: "Remove this sitting" }))
    expect((await waitForSent("sitting_delete")).body).toEqual({ id: sitting.item_id, start: sitting.start, end: sitting.end })
  })

  it("plans work counted done again if you didn't do it, and opens a finished to-do again", async () => {
    const plan = await thisWeek()
    const items = await friday.q<Item[]>("items", { status: "all" })
    const counted = plan.blocks.find((b) => b.state === "done" && long(b) && items.find((i) => i.id === b.item_id)?.status !== "done")
    if (counted) {
      const { user } = await open(counted.key)
      expect(inCard().getByText("Past · counted as done")).toBeTruthy()
      await user.click(await inCard().findByRole("button", { name: "Didn’t do it? Plan it again" }))
      expect((await waitForSent("settle")).body).toEqual({ block_key: counted.key, status: "not_done", until: counted.end })
    }
    const finished = plan.blocks.find((b) => b.state === "done" && long(b) && b.key !== counted?.key)
    if (finished) {
      const { user } = await open(finished.key)
      const again = await inCard().findByRole("button", { name: "Open again" }).catch(() => null)
      if (again) {
        await user.click(again)
        expect((await waitForSent("reopen")).body).toEqual({ id: finished.item_id })
      }
    }
    expect(counted ?? finished).toBeTruthy()
  })

  it("shows work you didn't do as missed the moment you say so, before Friday answers (18 Dec)", async () => {
    // the audit for "every action instant": "Didn't do it? Plan it again" waited for the plan to be read again
    const plan = await thisWeek()
    const items = await friday.q<Item[]>("items", { status: "all" })
    const counted = plan.blocks.filter((b) => b.state === "done" && long(b) && items.find((i) => i.id === b.item_id)?.status !== "done")
    const block = (counted[1] ?? counted[0]) as Block
    const { user } = await open(block.key)
    const held = holdCommand("settle")
    try {
      await user.click(await inCard().findByRole("button", { name: "Didn’t do it? Plan it again" }))
      await waitFor(() => expect(box(block.key)?.title).toMatch(/not done, so Friday planned it again/), { timeout: 1000 })
    } finally {
      held.release()
      held.restore()
    }
    expect((await waitForSent("settle")).body).toEqual({ block_key: block.key, status: "not_done", until: block.end })
  })

  it("lets go of the card on another page, and on a press elsewhere", async () => {
    const block = (await thisWeek()).blocks.find((b) => b.key.startsWith("T") && b.state !== "gone" && b.state !== "timed") as Block
    const { user } = await open(block.key)
    fireEvent.pointerDown(document.querySelector('[data-tour="calendar"]') as HTMLElement)
    await waitFor(() => expect(card()).toBeNull())
    await user.click(box(block.key) as HTMLElement)
    await waitFor(() => expect(card()).not.toBeNull())
    await user.click(screen.getByRole("link", { name: /^To-do/ }))
    await waitFor(() => expect(card()).toBeNull())
  })
})

// 27 Nov, a user's notes ("Friday Notes-3"), a birthday's card: "Is this time for TC/HS Detection?" on a whole-day
// event (a task due before it at that); "Repeats every Tuesday, all day. Skipping leaves the others as they are." for
// a yearly one, with nothing to skip.
describe("a whole-day event's card", () => {
  async function wholeDay(title: string, daysAhead = 1, extra: Record<string, unknown> = {}) { // in the week shown
    const day = addDays(await today(), daysAhead)
    await friday.c("add", { title, when: "fixed", start: `${day}T00:00`, end: `${addDays(day, 1)}T00:00`, ...extra })
    cleanup()
    const opened = await openFriday("/")
    const bar = await screen.findByRole("button", { name: title }, { timeout: 15_000 })
    await opened.user.click(bar)
    await waitFor(() => expect(card()).not.toBeNull(), { timeout: 10_000 })
    return opened
  }

  // 24 Dec, the user's answer: once skipped, its card said nothing of it and had no way back
  it("that keeps its day is skipped, crossed out, and gone to again from its card", async () => {
    const { user } = await wholeDay("Career fair", 2, { blocks_time: true })
    const bar = () => document.querySelector('.fr-whole-day[title="Career fair"]') as HTMLElement
    const kept = async () => (await friday.q<Item[]>("events", { text: "Career fair", limit: "5" }))[0]
    await user.click(await inCard().findByRole("button", { name: "Skip it" }, { timeout: 5000 }))
    expect(inCard().getByText("You're skipping it.")).toBeTruthy()
    expect(bar().style.textDecoration).toBe("line-through")
    await waitFor(async () => expect((await kept()).left_out).toBe("skipped"))
    await user.click(inCard().getByRole("button", { name: "I'm going" }))
    expect(inCard().getByText("You're going.")).toBeTruthy()
    expect(bar().style.textDecoration).not.toBe("line-through")
    await waitFor(async () => expect([(await kept()).left_out, (await kept()).blocks_time]).toEqual([null, true]))
  })

  it("never asks which task its time is for, though its name is a task's", async () => {
    await wholeDay("CHEM 2090 lab report 6 day")
    await detailed()
    expect(inCard().queryByText(/^Is this time for/)).toBeNull()
    expect(inCard().queryByRole("button", { name: "Another task" })).toBeNull()
  })

  it("a timed event with the same name still asks (only whole days don't)", async () => {
    const day = addDays(await today(), 5)
    await friday.c("add", { title: "CHEM 2090 lab report 6 hour", when: "fixed", start: `${day}T15:00`, end: `${day}T16:00` })
    const event = (await nextWeek()).fixed.find((f) => f.title === "CHEM 2090 lab report 6 hour") as Item
    await openCard(ofEvent(event))
    expect(await inCard().findByText(/^Is this time for CHEM 2090 lab report 6\?/)).toBeTruthy()
  })
})

describe("a repeating event's card", () => {
  it("says how it repeats, and nothing about skipping", async () => {
    const day = addDays(await today(), 4)
    await friday.c("add", { title: "Notes repeat check", when: "fixed", start: `${day}T08:00`, end: `${day}T08:30`, every: "rrule:FREQ=WEEKLY" })
    const event = (await nextWeek()).fixed.find((f) => f.title === "Notes repeat check") as Item
    await openCard(ofEvent(event))
    expect(await inCard().findByText(/^Repeats every/)).toBeTruthy()
    expect(inCard().queryByText(/Skipping/)).toBeNull()
  })
})

describe("a calendar's yearly birthday, on its card", () => {
  it("repeats yearly, from its calendar, changed here this time only; no task asked for, no skipping", async () => {
    // whole-day events read in, as a new user's settings have it (the sample says otherwise: plan/AllDayIn.screen.test)
    const { gcal } = await friday.q<{ gcal: Record<string, unknown> }>("settings")
    const { include_all_day: _said, ...defaults } = gcal
    await friday.c("settings_set", { key: "gcal", value: defaults })
    const day = addDays(await today(), 1)
    const calendars = [{ id: "notes-birthdays", name: "Birthdays", account: "iCloud", type: "subscription", color: "#c2185b" }]
    const event = { id: "logan@1", calendar: "notes-birthdays", title: "CHEM 2090 lab report 6 Birthday", start: day, end: addDays(day, 1), all_day: true, series: "logan", rule: "FREQ=YEARLY" }
    const offset = (d: string) => `${d}T00:00:00-05:00`
    await friday.c("mac_sync", { calendars, events: [event], since: offset(addDays(day, -2)), until: offset(addDays(day, 30)) })
    await friday.c("calendar_set", { id: "notes-birthdays", mac: true, on: true, trusted: true })
    await waitFor(async () => expect((await friday.q<Plan>("plan", { start: `${day}T00:00`, end: `${addDays(day, 1)}T00:00` })).fixed.map((f) => f.title)).toContain(event.title), { timeout: 80_000, interval: 1000 }) // the next minute's sync reads it
    cleanup()
    const { user } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: event.title }, { timeout: 15_000 }))
    await waitFor(() => expect(card()).not.toBeNull(), { timeout: 10_000 })
    expect(await inCard().findByText(/^Repeats yearly, all day in Birthdays: changes here are to this time only\.$/, {}, { timeout: 10_000 })).toBeTruthy()
    expect(inCard().queryByText(/Skipping|every Tuesday|every Wednesday/i)).toBeNull()
    expect(inCard().queryByText(/^Is this time for/)).toBeNull()
  }, 120_000)
})
