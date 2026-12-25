// A break day's list under its date in 3 days and the week (20 Dec, the user chose round 2's design A: "i like A"):
// its next three things, what's done folded into a line, "N more" opening that day only ("opening a todo list for one
// day shouldn't do it for all days") and "Show less" folding it again ("there shoudl also be a "show less" button to
// compact aagain"). Over a real Friday (black box).
import { screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { addDays } from "@/lib/time"
import { friday, openFriday } from "@/test/friday"
import { dayWords } from "./words"

type Day = { items: { item_id: number; title: string; ticked: boolean }[] }
const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
const named = (date: string) => new RegExp(`^${dayWords(date).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}'s list`)
const rows = (list: HTMLElement) => within(list).queryAllByRole("listitem")
/** A day's list once it's read: it's under its date before that, with nothing in it (25 Dec, on a busy machine). */
const slip = (date: string) =>
  waitFor(() => {
    const list = screen.getByRole("list", { name: named(date) })
    expect(rows(list).length).toBeGreaterThan(0)
    return list
  }, { timeout: 15_000 })

const added: number[] = []
afterEach(async () => {
  for (const v of (await friday.q<{ vacations: { id: number }[] }>("vacations")).vacations) await friday.c("vacation_delete", { id: v.id })
  for (const id of added.splice(0)) await friday.c("drop", { id }).catch(() => {})
})

/** Until the plan has every change made: a break day's list is that day's planned work. */
async function settled() {
  const until = Date.now() + 60_000
  for (;;) {
    const s = await friday.q<{ plan_generation: number | null; generation: number }>("status")
    if (s.plan_generation === s.generation || Date.now() > until) return
    await new Promise((r) => setTimeout(r, 400))
  }
}

/** A Light break from today for three days, asking for a lot of work, so a day has more than three things. */
async function longBreak(): Promise<{ days: string[]; longest: string; count: number }> {
  const day = await today()
  // six small things due tomorrow: the sample alone gives a break day three at most
  for (let n = 1; n <= 6; n++) added.push((await friday.c<{ result: { item: { id: number } } }>("add", { title: `Small errand ${n}`, due: `${addDays(day, 1)}T18:00`, duration_min: 20 })).result.item.id)
  await friday.c("vacation_add", { name: "Winter break", start: day, end: addDays(day, 2), mode: "light", work_min: 600 })
  await settled()
  const days = [day, addDays(day, 1), addDays(day, 2)]
  const counts = await Promise.all(days.map(async (d) => (await friday.q<Day>("vacation_day", { date: d })).items.length))
  const at = counts.indexOf(Math.max(...counts))
  return { days, longest: days[at], count: counts[at] }
}

async function threeDays() {
  const opened = await openFriday("/")
  await opened.user.click(within(await screen.findByRole("group", { name: "View" }, { timeout: 15_000 })).getByRole("button", { name: "3 days" }))
  return opened
}

describe("a break day's list under its date, in 3 days and the week", () => {
  it("shows its next three things; more opens that day only, and Show less folds it again", async () => {
    const { days, longest, count } = await longBreak()
    expect(count).toBeGreaterThan(3) // the sample has enough to do
    const { user } = await threeDays()
    const list = await slip(longest)
    expect(rows(list)).toHaveLength(3)
    await user.click(within(list.parentElement as HTMLElement).getByRole("button", { name: `${count - 3} more` }))
    await waitFor(() => expect(rows(list)).toHaveLength(count))
    const others = days.filter((d) => d !== longest).map((d) => screen.queryByRole("list", { name: named(d) })).filter((l): l is HTMLElement => !!l)
    expect(others.length).toBeGreaterThan(0) // another break day in view
    for (const other of others) expect(rows(other).length).toBeLessThanOrEqual(3) // only that day opened
    await user.click(within(list.parentElement as HTMLElement).getByRole("button", { name: "Show less" }))
    await waitFor(() => expect(rows(list)).toHaveLength(3))
  })

  it("a thing ticked off leaves the three at once, counted in the done line, and the next one comes up", async () => {
    const { longest } = await longBreak()
    const before = (await friday.q<Day>("vacation_day", { date: longest })).items
    const { user } = await threeDays()
    const list = await slip(longest)
    const first = before[0].title
    await user.click(within(list).getByRole("checkbox", { name: first }))
    await waitFor(() => expect(within(list).queryByRole("checkbox", { name: first })).toBeNull()) // at once
    expect((list.parentElement as HTMLElement).textContent).toMatch(/1 done/)
    expect(rows(list)).toHaveLength(Math.min(3, before.length - 1))
  })

  it("an Off day says Off, with no list", async () => {
    const day = await today()
    await friday.c("vacation_add", { name: "Long weekend", start: day, end: addDays(day, 1), mode: "off" })
    await threeDays()
    await waitFor(() => expect(screen.getAllByText("Off").length).toBeGreaterThan(0), { timeout: 15_000 })
    expect(screen.queryByRole("list", { name: named(day) })).toBeNull()
  })

  it("the month says how far along each break day is, and its first two things", async () => {
    const { longest, count } = await longBreak()
    const items = (await friday.q<Day>("vacation_day", { date: longest })).items
    const { user } = await openFriday("/")
    await user.click(within(await screen.findByRole("group", { name: "View" }, { timeout: 15_000 })).getByRole("button", { name: "Month" }))
    const cell = await waitFor(() => {
      const found = document.querySelector<HTMLElement>(`[data-month-break="${longest}"]`)
      expect(found).not.toBeNull()
      return found as HTMLElement
    }, { timeout: 15_000 })
    expect(cell.textContent).toMatch(new RegExp(`0 of ${count} done`))
    await waitFor(() => expect(cell.textContent).toContain(items[0].title), { timeout: 10_000 }) // the day's list read
    expect(cell.textContent).toContain(items[1].title)
    expect(cell.textContent).not.toContain(items[2].title) // two, then how many more
    expect(cell.textContent).toMatch(new RegExp(`${count - 2} more`))
  })
})

