// @vitest-environment happy-dom
// The meals and nights of Insights with what's recorded given to them (23 Dec, the audit): a meal still being eaten can
// be put right, one across the day's start is logged, and a skip isn't lost when the meal after all is refused.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { never, onePage, refused } from "@/test/onePage"
import { MealLog } from "./MealLog"
import { SleepLog } from "./SleepLog"

const TODAY = "2026-11-12"
const at = (time: string) => `${TODAY}T${time}`
const saved = { result: { message: "Saved" }, command_id: 5, generation: 0 }
const settings = { meal_tracking: { on: true }, sleep_tracking: { on: true }, time: { day_start: "04:00" }, sleep: {} }

afterEach(() => (cleanup(), vi.restoreAllMocks(), act(() => width(1440))))
const width = (w: number) => {
  ;(window as unknown as { happyDOM: { setViewport(v: { width: number }): void } }).happyDOM.setViewport({ width: w })
  window.dispatchEvent(new Event("resize"))
}

async function retime(user: ReturnType<typeof userEvent.setup>, name: string, typed: string) {
  await user.clear(screen.getByRole("textbox", { name }))
  await user.type(screen.getByRole("textbox", { name }), `${typed}{Tab}`)
}

describe("a meal in Insights", () => {
  const meal = (more: object) => ({ id: 5, kind: "lunch", nth: 1, start: null, end: null, minutes: null, skipped: false, zone: null, ...more })
  async function meals(given: object[], answers: Record<string, unknown> = {}) {
    const page = onePage(TODAY, <MealLog />, { settings, meals: { on: true, weeks: 2, eating: null, next: null, days: [{ date: TODAY, meals: given }] }, ...answers })
    await screen.findByText("Your meals")
    const sent = () => page.asked.filter((a) => a.name.startsWith("meal_")).map((a) => [a.name, a.body])
    return { ...page, user: userEvent.setup(), sent }
  }

  it("still being eaten, says no length and has its start put right", async () => {
    const { user, sent } = await meals([meal({ start: at("13:20") })], { meal_edit: saved })
    await user.click(screen.getByRole("button", { name: /Lunch 1:20pm \(eating\)/ }))
    const card = screen.getByRole("group", { name: /^Lunch/ })
    expect(card.textContent).not.toMatch(/\d+h|\d+m/) // it said 23h 40m, and Save stayed off
    await retime(user, "Started", "1:10pm")
    await user.click(within(card).getByRole("button", { name: "Save" }))
    await waitFor(() => expect(sent()).toEqual([["meal_edit", { id: 5, start: at("13:10") }]]))
  })

  it("from before your day starts to after it, is the one night (it was refused, an end before its start)", async () => {
    const { user, sent } = await meals([meal({ start: at("12:30"), end: at("13:00"), minutes: 30 })], { meal_log: saved })
    await user.click(screen.getByTitle("Log a snack"))
    await retime(user, "Started", "3:50am")
    await retime(user, "Finished", "4:10am")
    await user.click(screen.getByRole("button", { name: "Log it" }))
    await waitFor(() => expect(sent()).toEqual([["meal_log", { kind: "snack", start: "2026-11-13T03:50", end: "2026-11-13T04:10" }]]))
  })

  it("skipped and eaten after all, is logged before the skip goes", async () => {
    const { user, sent } = await meals([meal({ skipped: true })], { meal_log: saved, meal_remove: saved })
    await user.click(screen.getByRole("button", { name: /Lunch skipped/ }))
    await user.click(screen.getByRole("button", { name: "I ate it after all" }))
    await waitFor(() => expect(sent()).toEqual([["meal_log", { kind: "lunch", start: at("12:30"), end: at("13:00") }], ["meal_remove", { id: 5 }]]))
  })

  // 24 Dec, the audit: a delete answered late closed the card opened since, with the times typed in it
  it("answered late, closes only its own card", async () => {
    let answer: (x: unknown) => void = () => {}
    const { user } = await meals([meal({ start: at("12:30"), end: at("13:00"), minutes: 30 }), meal({ id: 6, kind: "dinner", start: at("18:00"), end: at("18:40"), minutes: 40 })], { meal_remove: () => new Promise((done) => (answer = done)) })
    await user.click(screen.getByRole("button", { name: /Lunch 12:30/ }))
    await user.click(screen.getByRole("button", { name: "Delete this meal" }))
    await waitFor(() => expect(screen.queryByRole("button", { name: /Lunch 12:30/ })).toBeNull()) // gone at once
    await user.click(screen.getByRole("button", { name: /Dinner 6pm/ }))
    await retime(user, "Started", "6:15pm")
    await act(async () => answer(saved))
    expect((screen.getByRole("textbox", { name: "Started" }) as HTMLInputElement).value).toMatch(/6:15/)
  })

  // 24 Dec, the audit: Save was gray over "4h 30m" or "23h 30m", with no word why
  it.each([
    ["8pm", "12:30am", /4h 30m: a meal is at most 4 hours/],
    ["12:30pm", "12pm", /The end comes before the start/],
    ["12:30pm", "12:30pm", /The end must come after the start/],
  ])("%s to %s: says why it can't be saved", async (from, to, why) => {
    const { user } = await meals([meal({ start: at("12:30"), end: at("13:00"), minutes: 30 })])
    await user.click(screen.getByTitle("Log a snack"))
    await retime(user, "Started", from)
    await retime(user, "Finished", to)
    expect(screen.getByRole("group", { name: /^Snack/ }).textContent).toMatch(why)
    expect((screen.getByRole("button", { name: "Log it" }) as HTMLButtonElement).disabled).toBe(true)
    await retime(user, "Started", "12pm")
    await retime(user, "Finished", "12:45pm")
    expect(screen.getByRole("group", { name: /^Snack/ }).textContent).toMatch(/45m/)
    expect(screen.queryByText(why)).toBeNull()
  })

  it("refused, keeps the skip and the times you gave", async () => {
    const { user, sent } = await meals([meal({ skipped: true })], { meal_log: () => refused("that's later than now"), meal_remove: saved })
    await user.click(screen.getByRole("button", { name: /Lunch skipped/ }))
    await retime(user, "Finished", "1:15pm")
    await user.click(screen.getByRole("button", { name: "I ate it after all" }))
    await screen.findByText("That's later than now")
    expect(sent().map(([name]) => name)).toEqual(["meal_log"])
    expect(screen.getByRole("button", { name: /Lunch skipped/ })).toBeTruthy()
    expect((screen.getByRole("textbox", { name: "Finished" }) as HTMLInputElement).value).toBe("1:15pm")
  })
})

describe("sleep in Insights", () => {
  const night = { date: "2026-11-11", done: "2026-11-11T21:15", bed: "2026-11-11T22:45", up: at("07:30"), ready: at("08:10"), done_id: 1, bed_id: 2, up_id: 3, ready_id: 4, done_timed: false, ready_timed: true, slept_min: 525, planned_min: 480, zone: null }
  async function sleep(answers: Record<string, unknown> = {}) {
    const page = onePage(TODAY, <SleepLog />, { settings, sleep: { on: true, weeks: 2, next: null, napping: null, naps: [], usual_nap_min: null, usual_night_min: null, nights: [night] }, ...answers })
    await screen.findByText("Your nights")
    return { ...page, user: userEvent.setup() }
  }

  it("a nap from before your day starts to after it, is the one night", async () => {
    const { user, asked } = await sleep({ nap_log: saved })
    await user.click(screen.getByRole("button", { name: /Log a nap/ }))
    await retime(user, "Lay down", "3:45am")
    await retime(user, "Got up", "4:15am")
    await user.click(screen.getByRole("button", { name: "Log it" }))
    await waitFor(() => expect(asked.filter((a) => a.name === "nap_log").map((a) => a.body)).toEqual([{ start: "2026-11-13T03:45", end: "2026-11-13T04:15" }]))
  })

  // 24 Dec, the audit: a nap of 4h 30m couldn't be saved, with no word why
  it("a nap too long, or that ends before it begins, says so", async () => {
    const { user } = await sleep()
    await user.click(screen.getByRole("button", { name: /Log a nap/ }))
    const said = () => screen.getByRole("group", { name: "Log a nap" }).textContent
    for (const [from, to, why] of [["1pm", "5:30pm", "4h 30m: a nap is at most 4 hours"], ["3pm", "2pm", "The end comes before the start"], ["3pm", "3pm", "The end must come after the start"]]) {
      await retime(user, "Lay down", from)
      await retime(user, "Got up", to)
      expect(said()).toContain(why)
      expect((screen.getByRole("button", { name: "Log it" }) as HTMLButtonElement).disabled).toBe(true)
    }
    await retime(user, "Got up", "3:30pm")
    expect(said()).toContain("30m")
    expect(said()).not.toMatch(/at most|The end/)
  })

  // 24 Dec, the audit: a card saved slowly closed the one opened since, with the times typed in it
  it("a night's or a nap's card answered late closes only itself", async () => {
    let answer: (x: unknown) => void = () => {}
    const slow = () => new Promise((done) => (answer = done))
    const nap = (id: number, from: string, to: string) => ({ id, date: TODAY, start: at(from), end: at(to), minutes: 30, zone: null })
    const { user } = await sleep({ sleep_mark_edit: slow, nap_edit: slow, sleep: { on: true, weeks: 2, next: null, napping: null, naps: [nap(8, "13:00", "13:30"), nap(9, "10:00", "10:30")], usual_nap_min: null, usual_night_min: null, nights: [night, { ...night, date: "2026-11-10", bed_id: 12 }] } })
    const [last, before] = screen.getAllByTitle("Change this night")
    await user.click(last)
    await retime(user, "Went to bed", "11pm")
    await user.click(screen.getByRole("button", { name: "Save changes" }))
    await user.click(before)
    await act(async () => answer(saved))
    expect(screen.getByRole("group", { name: /night$/ })).toBeTruthy()
    await user.click(before)
    const [first, second] = screen.getAllByTitle("Change this nap")
    await user.click(first)
    await retime(user, "Got up", "1:45pm")
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(second)
    await act(async () => answer(saved))
    expect(screen.getByRole("group", { name: /^Nap/ })).toBeTruthy()
  })

  it("a time missing from a night slept elsewhere is sent with that night's clock (24 Dec, the audit); one slept here isn't", async () => {
    for (const zone of ["America/New_York", null]) {
      const there = { ...night, up: null, up_id: null, ready: null, ready_id: null, ready_timed: false, zone }
      const { user, asked } = await sleep({ sleep_mark: saved, sleep: { on: true, weeks: 2, next: null, napping: null, naps: [], usual_nap_min: null, usual_night_min: null, nights: [there] } })
      await user.click(screen.getByRole("button", { name: /^Last night/ }))
      await retime(user, "Got up", "8am")
      await user.click(screen.getByRole("button", { name: "Save changes" }))
      await waitFor(() => expect(asked.filter((a) => a.name === "sleep_mark").map((a) => a.body)).toEqual([{ kind: "up", at: "2026-11-12T08:00", ...(zone ? { zone } : {}) }]))
      cleanup()
    }
  })

  it("a night's four times are in two rows of two where there's no width for four (they were drawn over one another)", async () => {
    await sleep()
    const row = () => screen.getByRole("button", { name: /^Last night/ })
    const place = (said: RegExp) => within(row()).getByText(said).style
    expect(row().style.gridTemplateColumns).toContain("repeat(4")
    expect(place(/^Bed/).gridRow).toBe("")
    await act(() => width(390))
    await waitFor(() => expect(row().style.gridTemplateColumns).not.toContain("repeat(4"))
    const cells = [/^Done/, /^Bed/, /^Up/, /^Ready/].map((said) => [place(said).gridRow, place(said).gridColumn])
    expect(new Set(cells.map(String)).size).toBe(4) // each its own place
    expect(new Set(cells.map(([line]) => line)).size).toBe(2)
    expect(place(/^8h 45m$/).gridRow).toBe("1") // how long, beside the night's name
    expect(within(row()).getByText("(timer)")).toBeTruthy()
  })
})

// 24 Dec: Insights → Meals said "Off." for a moment, beside a switch that was on, before the settings had come.
describe("whether it's tracked", () => {
  it.each([["meals", <MealLog key="m" />], ["sleep", <SleepLog key="s" />]])("isn't said before your settings are read (%s)", async (_, log) => {
    const { container, asked } = onePage(TODAY, log, { settings: () => never(), meals: () => never(), sleep: () => never() })
    await waitFor(() => expect(asked.some((a) => a.name === "settings")).toBe(true))
    expect(container.textContent).not.toMatch(/Off/)
    expect(screen.queryByRole("switch")).toBeNull()
  })

  it.each([["meals", <MealLog key="m" />], ["sleep", <SleepLog key="s" />]])("is said, with its switch, once they are (%s)", async (_, log) => {
    onePage(TODAY, log, { settings: { ...settings, meal_tracking: { on: false }, sleep_tracking: { on: false } }, meals: { on: false }, sleep: { on: false } })
    expect(await screen.findByText(/^Off\. Turn it on/)).toBeTruthy()
    expect(screen.getByRole("switch")).toBeTruthy()
  })
})
