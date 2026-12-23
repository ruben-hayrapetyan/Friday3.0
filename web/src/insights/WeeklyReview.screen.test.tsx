// The week's look back, its words and the note it promised (23 Dec, the audit).
import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { friday, openFriday } from "@/test/friday"
import { stub } from "@/test/stub"

type Week = Schemas["WeekOut"]
const carried = (n: number) => Array.from({ length: n }, (_, i) => ({ item_id: 900 + i, title: `Paper ${i + 1}`, area: null, note: "2 h left", when: "" })) as unknown as Week["carried"]

/** This week's review with some of it said otherwise. */
async function review(change: Partial<Week>) {
  const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
  const week = await friday.q<Week>("week_review", { date: today })
  const read = stub("week_review", () => ({ ...week, ...change }))
  const view = await openFriday("/insights?tab=week")
  await screen.findByRole("heading", { name: /^Week of/ }).catch(() => screen.findByText(/^Week of/))
  return { ...view, restore: read.restore }
}

describe("last week's note", () => {
  it("is at the top of this week's review, as last week's said it would be", async () => {
    const { restore } = await review({ last_note: { feel: "Heavy", notes: "Drop chess club\nStart essays earlier" }, note: {} })
    try {
      const said = await screen.findByText(/Drop chess club/)
      expect(said.textContent).toContain("Start essays earlier")
      expect(screen.getByText("Your note from last week")).toBeTruthy()
      expect(said.compareDocumentPosition(screen.getByText("Where the time went")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      expect((screen.getByPlaceholderText(/A note for next Sunday/) as HTMLTextAreaElement).value).toBe("") // this week's own is another
    } finally {
      restore()
    }
  })
  it.each([{}, { feel: "Fine" }, { notes: "  " }] as Week["last_note"][])("isn't there when there was none, or only how the week felt: %o", async (last_note) => {
    const { restore } = await review({ last_note })
    try {
      expect(screen.queryByText("Your note from last week")).toBeNull()
    } finally {
      restore()
    }
  })
})

describe("one of a thing", () => {
  it("one carried over carries over, and one change is a change", async () => {
    const { user, restore } = await review({ carried: carried(1) })
    try {
      expect(screen.getByText(/ 1 carries over\./)).toBeTruthy()
      expect(screen.getByText(/^0 changes to carried work/)).toBeTruthy()
      await user.click(within(screen.getByText("Paper 1").closest(".fr-row") as HTMLElement).getByRole("button", { name: "Drop" }))
      expect(screen.getByText(/^1 change to carried work/)).toBeTruthy()
    } finally {
      restore()
    }
  })
  it("two carry over", async () => {
    const { restore } = await review({ carried: carried(2) })
    try {
      expect(screen.getByText(/ 2 carry over\./)).toBeTruthy()
    } finally {
      restore()
    }
  })
})

describe("picking another period", () => {
  it("keeps the figures there until the new ones are in", async () => {
    let give: () => void = () => {}
    const gate = new Promise<void>((go) => (give = go))
    const { user } = await openFriday("/insights?tab=trends")
    await screen.findByText("things finished in 4 weeks")
    const read = stub("insights", (_, url) => (/weeks=12/.test(url) ? gate.then(() => undefined) : undefined))
    try {
      await user.click(screen.getByRole("button", { name: "12 weeks" }))
      expect(screen.getByText("things finished in 4 weeks")).toBeTruthy()
      give()
      expect(await screen.findByText("things finished in 12 weeks")).toBeTruthy()
    } finally {
      read.restore()
    }
  })
  it("on Sleep and Meals too", async () => {
    const was = await friday.q<Record<string, object>>("settings")
    await friday.c("settings_set", { key: "meal_tracking", value: { ...was.meal_tracking, on: true } })
    let give: () => void = () => {}
    const gate = new Promise<void>((go) => (give = go))
    const read = stub("meals", (_, url) => (/weeks=12/.test(url) ? gate.then(() => undefined) : undefined))
    try {
      const { user } = await openFriday("/insights?tab=meals")
      const panel = async () => await waitFor(() => expect(document.querySelector(".fr-panel")!.textContent!.length).toBeGreaterThan(100))
      await panel()
      await user.click(screen.getByRole("button", { name: "12 weeks" }))
      expect(document.querySelector(".fr-panel")!.textContent!.length).toBeGreaterThan(100)
      give()
      await panel()
    } finally {
      read.restore()
      await friday.c("settings_set", { key: "meal_tracking", value: was.meal_tracking })
    }
  })
})
