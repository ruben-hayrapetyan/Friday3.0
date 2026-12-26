// A break day's list inside the calendar, in the day view (20 Dec, the user, of round 2: "i really like the one day
// view with the mandatory todo list open (the middle should be a slider that saves position of where the user wants
// the calendar vs the todo list and the position of that slider shouldn't affect other lisders' positions wether it
// is activly being shown or not)"). Over a real Friday (black box).
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { addDays } from "@/lib/time"
import { friday, openFriday, openPhone } from "@/test/friday"

const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
const views = () => screen.getByRole("group", { name: "View" })
const lane = () => screen.findByRole("region", { name: /the day's list$/ }, { timeout: 15_000 })

/** A break from today; a Light one once its list is planned (the day's list is its planned work, and the planner
 * takes a while on a busy machine: the Now bar's "Today's list" waits for something to list). */
async function onBreak(mode: "light" | "off") {
  const day = await today()
  await friday.c("vacation_add", { name: "Winter break", start: day, end: addDays(day, 2), mode, work_min: 120 })
  if (mode === "off") return
  await waitFor(async () => expect((await friday.q<{ items: unknown[] }>("vacation_day", { date: day })).items.length).toBeGreaterThan(0), { timeout: 60_000, interval: 400 })
}

afterEach(async () => {
  for (const v of (await friday.q<{ vacations: { id: number }[] }>("vacations")).vacations) await friday.c("vacation_delete", { id: v.id })
  localStorage.removeItem("friday-split-break-day")
})

async function dayView() {
  const opened = await openFriday("/")
  await opened.user.click(within(await screen.findByRole("group", { name: "View" }, { timeout: 15_000 })).getByRole("button", { name: "Day" }))
  return opened
}

describe("a break day in the day view", () => {
  it("shows the day's whole list inside the calendar, always open, beside the hours", async () => {
    await onBreak("light")
    await dayView()
    const list = await lane()
    expect(list.textContent).toMatch(/Winter break · day 1 of 3/)
    expect((await within(list).findAllByRole("checkbox", {}, { timeout: 15_000 })).length).toBeGreaterThan(0) // its rows, once read
    expect(within(list).queryByRole("button", { name: "Close" })).toBeNull() // it can be narrowed, not closed
    await waitFor(() => expect(document.querySelector('[data-tour="calendar"]')).not.toBeNull(), { timeout: 15_000 }) // the hours, beside it, once planned
  })

  it("has a slider between the hours and the list that keeps its place for the day view only", async () => {
    await onBreak("light")
    localStorage.setItem("friday-drawer-width", "400")
    await dayView()
    await lane()
    const slider = screen.getByRole("separator", { name: /between your hours and the list/ })
    const start = Number(slider.getAttribute("aria-valuenow"))
    slider.focus()
    fireEvent.keyDown(slider, { key: "ArrowLeft" })
    fireEvent.keyDown(slider, { key: "ArrowLeft" })
    await waitFor(() => expect(Number(slider.getAttribute("aria-valuenow"))).toBe(start + 6)) // the list 3% wider a press
    expect(Number(localStorage.getItem("friday-split-break-day"))).toBeCloseTo((start + 6) / 100, 2)
    expect(localStorage.getItem("friday-drawer-width")).toBe("400") // the to-do drawer's own, untouched
    cleanup()
    await dayView()
    await lane()
    expect(Number(screen.getByRole("separator", { name: /between your hours and the list/ }).getAttribute("aria-valuenow"))).toBe(start + 6) // kept
    fireEvent.doubleClick(screen.getByRole("separator", { name: /between your hours and the list/ }))
    await waitFor(() => expect(Number(screen.getByRole("separator", { name: /between your hours and the list/ }).getAttribute("aria-valuenow"))).toBe(start))
    expect(localStorage.getItem("friday-split-break-day")).toBeNull() // back where it starts
  })

  it("an Off day has nothing to list: no lane, the day as it is", async () => {
    await onBreak("off")
    await dayView()
    await screen.findAllByText(/Winter break/, {}, { timeout: 15_000 }) // on the calendar, and in the Now bar
    expect(screen.queryByRole("region", { name: /the day's list$/ })).toBeNull()
  })

  it("the week shows no lane: each day's list is under its date", async () => {
    await onBreak("light")
    const { user } = await dayView()
    await lane()
    await user.click(within(views()).getByRole("button", { name: "Week" }))
    await waitFor(() => expect(screen.queryByRole("region", { name: /the day's list$/ })).toBeNull())
  })

  it("the Now bar's Today's list opens today's day view, with its list inside the calendar, not a drawer", async () => {
    await onBreak("light")
    const { user } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: "Today's list" }, { timeout: 15_000 }))
    await lane()
    expect(within(views()).getByRole("button", { name: "Day" }).getAttribute("aria-pressed")).toBe("true")
  })
})

// 26 Dec: a phone has no room for a list beside the hours: it lay over the day's date, its own name a word a line. There
// the break's line opens it from the bottom, as the iPhone app's does.
describe("a break day on a phone", () => {
  const band = () => screen.findByRole("button", { name: /^Winter break: \d+ things? to do$/ }, { timeout: 15_000 })

  it("keeps the hours' whole width, and the break's line opens the day's list and closes it", async () => {
    await onBreak("light")
    const { user } = await openPhone("/")
    await user.click(await band())
    const list = await screen.findByRole("dialog", { name: /^Winter break · day 1 of 3$/ })
    expect(screen.queryByRole("region", { name: /the day's list$/ })).toBeNull() // no lane over the hours
    const box = () => within(list).getAllByRole("checkbox")[0]
    await within(list).findAllByRole("checkbox", {}, { timeout: 15_000 })
    for (const ticked of ["true", "false"]) {
      await user.click(box())
      await waitFor(() => expect(box().getAttribute("aria-checked")).toBe(ticked))
    }
    await user.click(within(list).getByRole("button", { name: "Close" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    // Friday has done both: one still on its way when the break goes is refused, and the next test's list is all done
    await screen.findByText(/back on the list$/, {}, { timeout: 15_000 })
  })

  it("the break's settings open from the list, in its place", async () => {
    await onBreak("light")
    const { user } = await openPhone("/")
    await user.click(await band())
    await user.click(within(await screen.findByRole("dialog", { name: /^Winter break/ })).getByRole("button", { name: "Break settings" }))
    await waitFor(() => expect(screen.getAllByRole("dialog")).toHaveLength(1))
    expect(within(screen.getByRole("dialog")).queryByText(/day 1 of 3/)).toBeNull()
  })

  it("an Off day has no list: its line opens the break's settings", async () => {
    await onBreak("off")
    const { user } = await openPhone("/")
    await user.click(await screen.findByRole("button", { name: /^Winter break: Off$/ }, { timeout: 15_000 }))
    expect(within(await screen.findByRole("dialog")).queryByText(/day 1 of 3/)).toBeNull()
  })
})
