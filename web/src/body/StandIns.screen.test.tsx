// A nap or a meal just logged shows at once (39f7a75d), but until Friday has it, it can't be opened to change (19 Dec,
// the gate's e2e: a nap logged and clicked at once opened its stand-in, whose change named no nap Friday had and was
// refused). It's shown as being saved, and the row Friday made takes its place.
import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, holdCommand, openFriday } from "@/test/friday"

describe("a nap or a meal still being saved", () => {
  it("a nap: shown at once, opened only once Friday has it", async () => {
    await friday.c("settings_set", { key: "sleep_tracking", value: { on: true } })
    const { user } = await openFriday("/body")
    await user.click(await screen.findByRole("button", { name: /Log a nap/ }, { timeout: 10_000 }))
    await user.click(screen.getByRole("button", { name: "Day" }))
    await user.click(within(screen.getByRole("listbox", { name: "Day" })).getByText("Yesterday"))
    const held = holdCommand("nap_log")
    try {
      await user.clear(screen.getByLabelText("Lay down"))
      await user.type(screen.getByLabelText("Lay down"), "1:00pm")
      await user.clear(screen.getByLabelText("Got up"))
      await user.type(screen.getByLabelText("Got up"), "1:30pm{Enter}")
      const saving = await screen.findByTitle("Being saved", {}, { timeout: 2000 })
      expect(saving.textContent).toMatch("1pm–1:30pm")
      expect(screen.queryByRole("button", { name: /1pm–1:30pm/ })).toBeNull()
    } finally {
      held.release()
      held.restore()
    }
    expect(await screen.findByRole("button", { name: /1pm–1:30pm/ }, { timeout: 5000 })).toBeTruthy()
    await waitFor(() => expect(screen.queryByTitle("Being saved")).toBeNull())
  })

  it("a meal: shown at once, opened only once Friday has it", async () => {
    await friday.c("settings_set", { key: "meal_tracking", value: { on: true } })
    const today = (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
    const yesterday = new Date(Date.parse(`${today}T12:00:00Z`) - 86_400_000).toISOString().slice(0, 10)
    await friday.c("meal_log", { kind: "breakfast", start: `${yesterday}T08:00`, end: `${yesterday}T08:20` }) // the rows show
    const { user } = await openFriday("/insights?tab=meals")
    const chips = await screen.findAllByTitle(/^Log lunch/, {}, { timeout: 10_000 })
    const lunch = chips.find((b) => b.closest(".fr-row")?.textContent?.includes("Breakfast")) as HTMLElement // yesterday's
    await user.click(lunch)
    await screen.findByLabelText("Started")
    const held = holdCommand("meal_log")
    try {
      await user.clear(await screen.findByLabelText("Started"))
      await user.type(screen.getByLabelText("Started"), "4:00pm")
      await user.clear(screen.getByLabelText("Finished"))
      await user.type(screen.getByLabelText("Finished"), "4:10pm{Enter}")
      const saving = await screen.findByTitle("Being saved", {}, { timeout: 2000 })
      expect(saving.textContent).toMatch("4pm–4:10pm")
      expect(screen.queryByRole("button", { name: /Lunch 4pm–4:10pm/ })).toBeNull()
    } finally {
      held.release()
      held.restore()
    }
    expect(await screen.findByRole("button", { name: /Lunch 4pm–4:10pm/ }, { timeout: 5000 })).toBeTruthy()
    await waitFor(() => expect(screen.queryByTitle("Being saved")).toBeNull())
  })
})
