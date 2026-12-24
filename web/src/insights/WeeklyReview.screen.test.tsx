// The week's look back, its words and the note it promised (23 Dec, the audit).
import { act, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { friday, holdCommand, openFriday, sent } from "@/test/friday"
import { stub } from "@/test/stub"
import { paceWords } from "./WeeklyReview"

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

// 24 Dec, the audit: Undo of how the week felt, or of its note, said "Undone" over a page that kept the undone answer:
// Rough stayed lit, Easy stayed picked "because the week felt rough", and Finish then set Easy
describe("how the week felt and its note are what's saved", () => {
  const feel = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed")
  const box = () => screen.getByPlaceholderText(/A note for next Sunday/) as HTMLTextAreaElement
  const saved = () => sent.filter((s) => s.name === "week_note")
  const open = async () => {
    const start = (await friday.q<Week>("week_review", {})).start
    await friday.c("week_note", { week: start, feel: "Fine", notes: "Sleep more" })
    const view = await openFriday("/insights?tab=week")
    await screen.findByText(/^Week of/)
    sent.length = 0
    return { ...view, start }
  }

  it("a feel shows at once, and goes back with Undo, its pace with it", async () => {
    const { user } = await open()
    const held = holdCommand("week_note")
    try {
      await user.click(screen.getByRole("button", { name: "Rough" }))
      await waitFor(() => expect([feel("Rough"), feel("Fine")]).toEqual(["true", "false"]), { timeout: 1000 }) // unanswered yet
      expect(screen.getByText(/^Easy is picked because the week felt rough/)).toBeTruthy()
    } finally {
      held.release()
      held.restore()
    }
    await user.click(await screen.findByRole("button", { name: "Undo" }))
    await waitFor(() => expect([feel("Rough"), feel("Fine")]).toEqual(["false", "true"]))
    expect(screen.queryByText(/^Easy is picked/)).toBeNull()
  })

  it("a feel that's refused goes back", async () => {
    const { user } = await open()
    const down = stub("week_note", () => new Response(JSON.stringify({ message: "that week is closed" }), { status: 422, headers: { "content-type": "application/json" } }))
    try {
      await user.click(screen.getByRole("button", { name: "Great" }))
      expect(await screen.findByText(/that week is closed/i)).toBeTruthy()
      await waitFor(() => expect([feel("Great"), feel("Fine")]).toEqual(["false", "true"]))
      await user.type(box(), " and swim") // nor is a note lost with the refusal
      await user.click(screen.getByText("Anything to remember?"))
      await waitFor(() => expect(down.asked).toHaveLength(2))
      await new Promise((r) => setTimeout(r, 300))
      expect(box().value).toBe("Sleep more and swim")
    } finally {
      down.restore()
    }
  })

  it("a note taken back is out of its box, and isn't saved again as you leave it", async () => {
    const { user } = await open()
    await user.type(box(), " and swim")
    await user.click(screen.getByText("Anything to remember?"))
    await waitFor(() => expect(saved().map((s) => s.body)).toEqual([expect.objectContaining({ notes: "Sleep more and swim" })]))
    await user.click(await screen.findByRole("button", { name: "Undo" }))
    await waitFor(() => expect(box().value).toBe("Sleep more"))
    await user.click(box())
    await user.click(screen.getByText("Anything to remember?"))
    expect(saved()).toHaveLength(1)
  })

  /** To another page with no click, as the Mac's Go menu and back do; happy-dom says nothing of it itself. */
  const goTo = (route: string) =>
    act(() => {
      window.location.hash = `#${route}`
      window.dispatchEvent(new Event("popstate"))
    })
  // the Mac's Go menu, a notification or back leaves the page with the cursor still in the box, which React says nothing of
  it("a note is saved as you leave the page with it still being typed, once", async () => {
    const { user, start } = await open()
    await user.clear(box())
    await user.type(box(), "Start on Mondays{Enter}Drop chess")
    expect(saved()).toHaveLength(0) // Enter is a new line
    goTo("/todo")
    await waitFor(() => expect(saved().map((s) => s.body)).toEqual([{ week: start, notes: "Start on Mondays\nDrop chess" }]))
    await waitFor(async () => expect((await friday.q<Week>("week_review", {})).note?.notes).toBe("Start on Mondays\nDrop chess"))
  })

  it("nor twice, when you left the box first; nor at all, untouched", async () => {
    const { user } = await open()
    await user.type(box(), "!")
    const held = holdCommand("week_note")
    try {
      await user.click(screen.getByText("Anything to remember?"))
      goTo("/todo")
      await waitFor(() => expect(screen.queryByText(/^Week of/)).toBeNull())
    } finally {
      held.release()
      held.restore()
    }
    await waitFor(() => expect(saved()).toHaveLength(1))
    goTo("/insights?tab=week")
    await screen.findByText(/^Week of/)
    goTo("/todo")
    await waitFor(() => expect(screen.queryByText(/^Week of/)).toBeNull())
    await new Promise((r) => setTimeout(r, 200))
    expect(saved()).toHaveLength(1)
  })
})

// 24 Dec, the audit: once finished, a pace, Rough or Drop still lit up and the words agreed, and nothing was sent: the
// button that sends them had gone
describe("a choice changed after the review was finished", () => {
  const finish = () => screen.queryByRole("button", { name: /Finish review and plan the week/ })
  const reviewed = async (change: Partial<Week>) => {
    const answered = { command_id: null, result: { message: "Done" }, changes: null }
    const stubs = ["pace", "edit", "drop", "week_note"].map((name) => ({ name, ...stub(name, () => answered) }))
    const view = await review(change)
    await view.user.click(finish() as HTMLElement)
    await screen.findByText(/^The week is reviewed\./)
    const asked = (name: string) => stubs.find((s) => s.name === name)!.asked.map((a) => a.body)
    return { ...view, asked, restore: () => (view.restore(), [...stubs].reverse().forEach((s) => s.restore())) }
  }

  it.each([["the pace", "Push"], ["how it felt", "Heavy"]])("%s: it can be finished again, with that", async (_, name) => {
    const { user, asked, restore } = await reviewed({ note: {} })
    try {
      expect(finish()).toBeNull()
      await user.click(screen.getByRole("button", { name }))
      await waitFor(() => expect(finish()).toBeTruthy())
      expect(screen.queryByText(/^The week is reviewed\./)).toBeNull()
      if (name !== "Push") return
      await user.click(finish() as HTMLElement)
      await waitFor(() => expect(asked("pace")).toHaveLength(2))
      expect(asked("pace")[1]).toMatchObject({ name: "Push", for_days: 7 })
    } finally {
      restore()
    }
  })

  it("what carries over: only what changed is sent, and a move taken back is taken back", async () => {
    const { user, asked, restore } = await reviewed({ carried: carried(3), note: {} })
    const pick = async (paper: number, choice: string) => user.click(within(screen.getByText(`Paper ${paper}`).closest(".fr-row") as HTMLElement).getByRole("button", { name: choice }))
    try {
      await pick(1, "Next week")
      await pick(2, "Drop")
      await user.click(await waitFor(() => finish() as HTMLElement))
      await screen.findByText(/^The week is reviewed\./)
      expect([asked("edit"), asked("drop")]).toEqual([[expect.objectContaining({ id: 900 })], [{ id: 901 }]])
      await pick(1, "Keep")
      await pick(3, "Drop")
      await user.click(await waitFor(() => finish() as HTMLElement))
      await screen.findByText(/^The week is reviewed\./)
      expect(asked("edit")[1]).toEqual({ id: 900, release: null })
      expect(asked("drop")).toEqual([{ id: 901 }, { id: 902 }]) // Paper 2 went the first time
    } finally {
      restore()
    }
  })
})

// 24 Dec, the audit: with Easy deleted in Settings no pace was lit, the words said "Easy is picked", and Finish dropped
// and moved your work, then was refused: no pace called Easy
describe("the pace suggested for next week", () => {
  it.each([["Rough", "Easy"], ["Great", "Push"]])("is one you have: %s without %s keeps your usual", async (felt, gone) => {
    const all = await friday.q<{ default: string; paces: Record<string, unknown> }>("paces")
    const paces = stub("paces", () => ({ ...all, paces: Object.fromEntries(Object.entries(all.paces).filter(([name]) => name !== gone)) }))
    const { restore } = await review({ note: { feel: felt } })
    try {
      const of = within(screen.getByText("Pace for next week").parentElement as HTMLElement)
      expect((await of.findByRole("button", { name: all.default })).getAttribute("aria-pressed")).toBe("true")
      expect(of.getByText(new RegExp(`^${all.default}, your usual pace, is picked\\.`))).toBeTruthy()
      expect(screen.getByText(new RegExp(`pace ${all.default}$`))).toBeTruthy()
    } finally {
      restore()
      paces.restore()
    }
  })
  it("says why only when the week's feel picked it", () => {
    expect(paceWords(null, "Easy", "Rough", "Normal")).toMatch(/^Easy is picked because the week felt rough/)
    expect(paceWords(null, "Push", "Great", "Normal")).toMatch(/^Push is picked because the week felt great/)
    for (const feel of ["Rough", "Heavy", "Great"]) expect(paceWords(null, "Normal", feel, "Normal")).toMatch(/^Normal, your usual pace, is picked/)
    expect(paceWords("Sprint", "Normal", "Rough", "Normal")).toMatch(/^Sprint for the seven days/)
  })
})

// 24 Dec, the audit: a holiday next week was "Thu 12am"
it("a whole-day event coming up has its day, and no time", async () => {
  const coming = [{ item_id: 1, title: "Fair", area: null, when: "2098-10-29", note: "fixed" }]
  const { restore } = await review({ coming })
  try {
    expect((screen.getByText("Fair").closest(".fr-row") as HTMLElement).textContent).toBe("FairWed, Oct 29")
  } finally {
    restore()
  }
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
