// What if over Alex's sample: started from the Plan menu, it's a mode the header says you're in; what you try is kept
// beside the week rather than sent, planned with your week to say how it lands, and made real only on Keep.
import { act, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, onTestFinished } from "vitest"
import { runCommand } from "@/hooks/useCommand"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { stub } from "@/test/stub"
import { addDays } from "@/lib/time"
import { placeholder, whatIf } from "./store"

afterEach(() => whatIf.stop())

const bar = () => screen.getByRole("group", { name: "What if" })
const tryBox = () => screen.getByRole("textbox", { name: "Something to try" })

async function startWhatIf() {
  const view = await openFriday("/")
  const { user } = view
  await user.click(await screen.findByRole("button", { name: "Plan" }))
  await user.click(await screen.findByRole("button", { name: /^What if/ }))
  await screen.findByRole("group", { name: "What if" })
  return view
}

describe("What if", () => {
  // 20 Nov: on a user's week the first change tried planned twice, 22 s; the plan without the changes is asked for as
  // What if opens, so the first try plans once
  it("asks for the plan without your changes as it opens", async () => {
    const asked: string[] = []
    const real = window.fetch
    window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
      asked.push(typeof input === "string" ? input : input instanceof URL ? input.href : input.url)
      return real(input, init)
    }) as typeof fetch
    try {
      await startWhatIf()
      await waitFor(() => expect(asked.some((u) => /\/api\/q\/whatif_ready\b/.test(u))).toBe(true))
      expect(asked.filter((u) => /\/api\/q\/whatif_ready\b/.test(u))).toHaveLength(1)
    } finally {
      window.fetch = real
    }
  })

  it("starts from the Plan menu, with nothing tried yet and a way out", async () => {
    const { user } = await startWhatIf()
    expect(within(bar()).getByText("nothing tried yet")).toBeTruthy()
    expect(screen.getByText(/Nothing is saved. The calendar shows your week with these changes/)).toBeTruthy()
    expect(screen.getByText(/Try things as you normally would/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Leave What if" }))
    await waitFor(() => expect(screen.queryByRole("group", { name: "What if" })).toBeNull())
  })

  it("tries a to-do typed in words, says how it lands, and keeps it", async () => {
    const { user } = await startWhatIf()
    // an example fills the box
    await user.click(screen.getByRole("button", { name: "essay ~3h due thu 5pm" }))
    expect((tryBox() as HTMLInputElement).value).toBe("essay ~3h due thu 5pm")
    expect(screen.getByRole("button", { name: "Try" })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Try" }))
    expect((tryBox() as HTMLInputElement).value).toBe("")
    expect(screen.getByText("Trying")).toBeTruthy()
    expect(screen.getByText("Add essay ~3h due thu 5pm")).toBeTruthy()
    expect(within(bar()).getByText("· 1 change")).toBeTruthy()
    // nothing was sent: it's tried, not made
    expect(sent.some((s) => s.name === "add")).toBe(false)
    expect(screen.getByText("How it lands")).toBeTruthy()
    await waitFor(() => expect(within(bar()).getByText(/^(Fits|Tight|Late)$/)).toBeTruthy(), { timeout: 60_000 })
    const keep = screen.getByRole("button", { name: /Keep it/ })
    await waitFor(() => expect((keep as HTMLButtonElement).disabled).toBe(false))
    await user.click(keep)
    const kept = await waitForSent("whatif_keep")
    expect(kept.body).toEqual({ changes: [{ command: "add", input: { text: "essay ~3h due thu 5pm" } }] })
    await waitFor(() => expect(screen.queryByRole("group", { name: "What if" })).toBeNull())
    const items = await friday.q<{ title: string }[]>("items")
    expect(items.some((i) => /essay/i.test(i.title))).toBe(true)
  }, 90_000)

  it("tries a rule said in words, takes a change out, and discards the rest", async () => {
    const { user } = await startWhatIf()
    await user.type(tryBox(), "No work after 10pm")
    expect(screen.getByRole("button", { name: "Try rule" })).toBeTruthy()
    await user.keyboard("{Enter}")
    expect(screen.getByText("Rule: No work after 10pm")).toBeTruthy()
    await user.type(tryBox(), "dinner with Sam fri 7–10pm")
    await user.click(screen.getByRole("button", { name: "Try" }))
    expect(within(bar()).getByText("· 2 changes")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Keep all 2" })).toBeTruthy()
    // the first taken out: the other stays
    await user.click(screen.getAllByRole("button", { name: "Take this out" })[0])
    expect(screen.queryByText("Rule: No work after 10pm")).toBeNull()
    expect(within(bar()).getByText("· 1 change")).toBeTruthy()
    await user.click(within(bar()).getByRole("button", { name: "Discard" }))
    await waitFor(() => expect(screen.queryByRole("group", { name: "What if" })).toBeNull())
    expect(sent.some((s) => s.name === "whatif_keep" || s.name === "rule_add")).toBe(false)
  })

  it("a tried weekly event, changed in the drawer, still repeats (23 Dec, the audit)", async () => {
    const { user } = await startWhatIf()
    act(() => whatIf.stage("add", { title: "Yoga", when: "fixed", start: "2027-01-06T10:00", end: "2027-01-06T11:00", every: "rrule:FREQ=WEEKLY;BYDAY=WE" }))
    await user.click(await screen.findByRole("button", { name: "Edit" }))
    const title = (await screen.findByRole("textbox", { name: "Title" })) as HTMLInputElement
    await user.clear(title)
    await user.type(title, "Hot yoga")
    await user.click(screen.getByRole("button", { name: "Update" }))
    expect(whatIf.get().changes.map((c) => c.input)).toEqual([expect.objectContaining({ title: "Hot yoga", every: "rrule:FREQ=WEEKLY;BYDAY=WE" })])
  })

  it("hides the changes and shows them again from the header", async () => {
    const { user } = await startWhatIf()
    await user.click(screen.getByRole("button", { name: "Hide the changes" }))
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Something to try" })).toBeNull())
    expect(bar()).toBeTruthy()
    await user.click(within(bar()).getByRole("button", { name: /nothing tried yet/ }))
    expect(await screen.findByRole("textbox", { name: "Something to try" })).toBeTruthy()
    await user.click(within(bar()).getByRole("button", { name: "Leave" }))
    await waitFor(() => expect(screen.queryByRole("group", { name: "What if" })).toBeNull())
  })
})

/** How it lands is answered at once by `answer` (none: it couldn't be planned), not planned: the first tests plan for
 * real, and a plan left on its way holds one of the page's two turns for the next test (api/client.ts). */
function lands(answer: (asked: unknown) => unknown = () => new Response("{}", { status: 503 })) {
  const ready = stub("whatif_ready", () => ({ planned: true }))
  const plans = stub("whatif", answer)
  onTestFinished(() => (plans.restore(), ready.restore()))
}

// 23 Dec, the audit
describe("What if, pressed and typed as people do", () => {
  it("something to finish by a time is a to-do; a meal before a time, or a curly Don’t, is a rule", async () => {
    lands() // how the words are taken, not how they land
    const { user } = await startWhatIf()
    await user.type(tryBox(), "finish essay by thu 5pm{Enter}")
    expect(await screen.findByText("Add finish essay by thu 5pm")).toBeTruthy()
    await waitFor(() => expect((tryBox() as HTMLInputElement).value).toBe(""))
    await user.type(tryBox(), "lunch before 1pm")
    expect(await screen.findByRole("button", { name: "Try rule" })).toBeTruthy() // said before it's pressed
    await user.keyboard("{Enter}")
    expect(await screen.findByText("Rule: lunch before 1pm")).toBeTruthy()
    await waitFor(() => expect((tryBox() as HTMLInputElement).value).toBe(""))
    await user.type(tryBox(), "Don’t work after 10pm")
    expect(screen.getByRole("button", { name: "Try rule" })).toBeTruthy()
    expect(within(bar()).getByText("· 2 changes")).toBeTruthy()
  })

  // 24 Dec, the user's answer: Friday's guess was only in the button's word, with no way to say it guessed wrong
  it("“Read as” says Friday's guess as you type, and yours stays until the box is emptied", async () => {
    lands()
    const { user } = await startWhatIf()
    const readAs = () => screen.queryByRole("group", { name: "Read as" })
    const picked = () => within(readAs() as HTMLElement).getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent)
    expect(readAs()).toBeNull() // only while there's text
    await user.type(tryBox(), "no dinner after 9")
    expect(picked()).toEqual(["A rule"])
    expect(screen.getByRole("button", { name: "Try rule" })).toBeTruthy()
    await user.click(within(readAs() as HTMLElement).getByRole("button", { name: "A to-do" }))
    expect(picked()).toEqual(["A to-do"])
    await user.type(tryBox(), "pm") // still words a rule starts with: yours stays
    expect(picked()).toEqual(["A to-do"])
    expect(screen.queryByRole("button", { name: "Try rule" })).toBeNull()
    await user.type(tryBox(), "{Enter}")
    expect(await screen.findByText("Add no dinner after 9pm")).toBeTruthy()
    expect(whatIf.get().changes).toEqual([{ command: "add", input: { text: "no dinner after 9pm" } }])
    await waitFor(() => expect(readAs()).toBeNull())
    // emptied, it's Friday's guess again; and the other way round
    await user.type(tryBox(), "never on sundays")
    expect(picked()).toEqual(["A rule"])
    await user.clear(tryBox())
    await user.type(tryBox(), "laundry")
    expect(picked()).toEqual(["A to-do"])
    await user.click(within(readAs() as HTMLElement).getByRole("button", { name: "A rule" }))
    await user.click(screen.getByRole("button", { name: "Try rule" }))
    await waitFor(() => expect(whatIf.get().changes.map((c) => c.command)).toEqual(["add", "rule_add"]))
    // pressed for words since replaced by an example: those are read afresh
    await user.type(tryBox(), "laundry")
    await user.click(within(readAs() as HTMLElement).getByRole("button", { name: "A rule" }))
    await user.click(screen.getByRole("button", { name: "essay ~3h due thu 5pm" }))
    expect(picked()).toEqual(["A to-do"])
  })

  // 24 Dec, the user's answer: a shove was tried as "Shove anyway", asking nothing
  it("a shove asks first, and what you choose is what's tried", async () => {
    const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
    const day = addDays(today, 1)
    const made = await friday.c<{ result: { item: { id: number } } }>("add", { title: "Grant report", duration_min: 240, firmness: "hard", release: `${day}T04:00`, due: `${day}T23:00` })
    // planned first, and not by the quick plan shown meanwhile, which can run past its due: until then Friday can't say
    // which of its hours to keep, and clears nothing (25 Dec)
    const planned = () => friday.q<{ provisional: boolean; blocks: { item_id: number }[] }>("plan", { start: `${day}T00:00`, end: `${addDays(day, 1)}T00:00` })
    const report = { provisional: false, blocks: expect.arrayContaining([expect.objectContaining({ item_id: made.result.item.id })]) }
    // as long as a fresh server's plans take beside others on a busy machine (GitHub's took over a minute, 25 Dec)
    await waitFor(async () => expect(await planned()).toMatchObject(report), { timeout: 300_000, interval: 500 })
    const { user } = await startWhatIf()
    const shove = async () => {
      await user.click(await screen.findByRole("button", { name: "Plan" }))
      await user.click(await screen.findByRole("button", { name: /^Shove/ }))
      const pop = within(await screen.findByRole("group", { name: "Shove" }))
      await user.click(pop.getByRole("button", { name: "All day" }))
      await pop.findByText(/This time holds work that would then be late/, {}, { timeout: 60_000 })
      expect(pop.getByText(/Grant report/)).toBeTruthy()
      return pop
    }
    let pop = await shove()
    expect(whatIf.get().changes, "asked before anything is tried").toEqual([])
    await user.click(pop.getByRole("button", { name: "Back" }))
    expect(whatIf.get().changes).toEqual([])
    await user.click(pop.getByRole("button", { name: "All day" }))
    await user.click(await pop.findByRole("button", { name: "Keep must-dos" }, { timeout: 60_000 }))
    await waitFor(() => expect(whatIf.get().changes.map((c) => [c.command, (c.input as { decision: string }).decision])).toEqual([["shove", "keep_must_dos"]]), { timeout: 60_000 })
    expect(screen.queryByRole("group", { name: "Shove" })).toBeNull()
    act(() => whatIf.remove(0))
    pop = await shove()
    await user.click(pop.getByRole("button", { name: "Shove anyway" }))
    await waitFor(() => expect(whatIf.get().changes.map((c) => (c.input as { decision: string }).decision)).toEqual(["shove_anyway"]))
    expect(sent.some((s) => s.name === "shove"), "nothing is shoved").toBe(false)
    await friday.c("drop", { id: made.result.item.id })
  }, 480_000)

  it("Keep pressed twice keeps once, and says it's keeping", async () => {
    lands(async (asked) => {
      const { start, end } = asked as { start: string; end: string }
      return { plan: await friday.q("plan", { start, end }), changes: [{ said: "Add polish shoes", created: [990001], changed: [] }], verdict: "fits", said: "It fits" }
    })
    const { user } = await startWhatIf()
    await user.type(tryBox(), "polish shoes ~15m{Enter}")
    await waitFor(() => expect(within(bar()).getByText(/^(Fits|Tight|Late)$/)).toBeTruthy(), { timeout: 60_000 })
    const keep = screen.getByRole("button", { name: /Keep it/ }) as HTMLButtonElement
    await waitFor(() => expect(keep.disabled).toBe(false))
    const slow = holdCommand("whatif_keep")
    try {
      const above = within(bar()).getByRole("button", { name: "Keep" })
      await user.dblClick(keep)
      await user.click(above)
      const both = await screen.findAllByRole("button", { name: "Keeping…" })
      expect(both).toHaveLength(2)
      expect(both.every((b) => (b as HTMLButtonElement).disabled)).toBe(true)
      slow.release()
      await waitFor(() => expect(screen.queryByRole("group", { name: "What if" })).toBeNull(), { timeout: 20_000 })
    } finally {
      slow.restore()
    }
    const items = await friday.q<{ title: string }[]>("items")
    expect(items.filter((i) => i.title === "polish shoes")).toHaveLength(1)
  }, 90_000)

  it("a break isn't saved for real under “Nothing is saved”: it's held back, and says so", async () => {
    lands()
    const { client } = await startWhatIf()
    const said: string[] = []
    const out = await runCommand(client, (t) => said.push(t.message), "vacation_add", { start: "2027-03-01", end: "2027-03-03" } as never)
    expect(out).toBeUndefined()
    expect(said).toEqual([expect.stringMatching(/What if can’t try a break/)])
    expect(sent.some((s) => s.name === "vacation_add")).toBe(false)
  })

  it("a repeat it makes is said in words before the plan is ready", async () => {
    lands()
    await startWhatIf()
    whatIf.stage("repeat", { id: 12, every: "rrule:FREQ=WEEKLY;BYDAY=FR" })
    whatIf.stage("series_delete", { id: 4, from_id: 12 })
    whatIf.stage("series_edit", { id: 4, every: "tue" })
    expect(await screen.findByText("Make an event repeat")).toBeTruthy()
    expect(screen.getByText("Delete a repeat, from one time on")).toBeTruthy()
    expect(screen.getByText("Change a repeat")).toBeTruthy()
  })
})

// 24 Dec, the audit: a time of a repeat you're trying, clicked and saved, rewrote the whole change (its other times
// moved or gone, or "7 validation errors for RepeatInput"), and "Just this one" took out all of it. The drawer says
// "Saving asks: this time, or this and later.", so it asks.
describe("one time of a repeat you're trying", () => {
  const TIMES = [990001, 990002]
  type Fixed = Record<string, unknown> & { start: string }
  /** `command` tried, its answer a Yoga at 1pm yesterday and today; the drawer opened on today's by `open`. */
  async function yoga(command: string, input: Record<string, unknown>, open: "calendar" | "pencil" = "calendar") {
    lands(async (asked) => {
      const { start, end, changes } = asked as { start: string; end: string; changes: unknown[] }
      const real = await friday.q<{ fixed: Fixed[] }>("plan", { start, end })
      const day = (n: number) => addDays(start.slice(0, 10), n) // from yesterday on
      const times = TIMES.map((id, n) => ({ ...real.fixed[0], id, title: "Yoga", series_id: 77_777, start: `${day(n)}T13:00`, end: `${day(n)}T14:00`, calendar: null, calendar_repeat: false, saves_to_calendar: false, notes: "", location: null, color: null, status: "todo", event_kind: "other" }))
      return { plan: { ...real, fixed: [...real.fixed, ...times] }, changes: changes.map((_, n) => ({ said: "Yoga", created: n ? [] : TIMES, changed: [] })), verdict: "fits", said: "It fits" }
    })
    const view = await startWhatIf()
    act(() => void whatIf.stage(command, input))
    const shown = await waitFor(() => {
      const box = document.querySelector<HTMLElement>(`[data-block-key="F${TIMES[1]}"]`)
      if (!box) throw new Error("today's Yoga isn't on the calendar yet")
      return box
    }, { timeout: 60_000 }) // the sample may still be planning what the tests before this one kept
    await view.user.click(open === "calendar" ? shown : screen.getByRole("button", { name: "Edit" }))
    const title = (await screen.findByRole("textbox", { name: "Title" })) as HTMLInputElement
    expect(title.value).toBe("Yoga")
    return { ...view, title }
  }
  const tried = () => whatIf.get().changes.map((c) => [c.command, c.input])
  const WEEKLY = { title: "Yoga", when: "fixed", start: "2027-01-06T13:00", end: "2027-01-06T14:00", every: "rrule:FREQ=WEEKLY;BYDAY=WE,TH" }
  const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today

  it.each([
    ["a repeat you added", "add", WEEKLY],
    ["one said in words", "add", { text: "yoga every wed and thu 1pm" }],
    ["a repeat you changed from a day on", "series_edit", { id: 4, every: "wed,thu", from_date: "2026-10-21" }],
    ["an event you made repeat", "repeat", { id: 12, every: "rrule:FREQ=DAILY" }],
  ])("%s: saving asks which times, and this time only changes just that one", async (_, command, input) => {
    const { user, title } = await yoga(command, input)
    await user.type(title, " with Sam")
    await user.click(screen.getByRole("button", { name: "Save" }))
    const which = await screen.findByRole("group", { name: "Change which times" })
    expect(tried()).toEqual([[command, input]]) // nothing yet: it asks
    await user.click(within(which).getByRole("button", { name: "This time only" }))
    await waitFor(() => expect(tried()).toEqual([[command, input], ["edit", { id: placeholder(0, 1), title: "Yoga with Sam" }]]))
  }, 90_000)

  it("this and later times are changed from that one on, the change before it as it was", async () => {
    const { user, title } = await yoga("add", WEEKLY)
    await user.type(title, " with Sam")
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(await screen.findByRole("button", { name: "This and later times" }))
    const edit = { id: placeholder(0, 1), title: "Yoga with Sam", from_date: await today() }
    await waitFor(() => expect(tried()).toEqual([["add", WEEKLY], ["edit", edit]]))
  }, 90_000)

  it("deleted, it's just this one or the whole change, as you say", async () => {
    const { user } = await yoga("add", WEEKLY)
    await user.click(screen.getByRole("button", { name: "Delete" }))
    expect(tried()).toEqual([["add", WEEKLY]])
    expect(screen.queryByRole("button", { name: "From this one on" })).toBeNull() // the repeat isn't saved: it has no number to end it by
    await user.click(screen.getByRole("button", { name: "Just this one" }))
    await waitFor(() => expect(tried()).toEqual([["add", WEEKLY], ["skip", { id: placeholder(0, 1) }]]))
    act(() => void whatIf.undoLast())
    await user.click(document.querySelector<HTMLElement>(`[data-block-key="F${TIMES[1]}"]`) as HTMLElement)
    await user.click(await screen.findByRole("button", { name: "Delete" }))
    await user.click(screen.getByRole("button", { name: "The whole change" }))
    expect(tried()).toEqual([])
  }, 90_000)

  it("the panel's pencil opens the change itself: saved or taken out whole, with nothing asked", async () => {
    const { user, title } = await yoga("add", WEEKLY, "pencil")
    expect(screen.queryByText(/Saving asks/)).toBeNull()
    expect(screen.getByText("Changes every time of it.")).toBeTruthy()
    await user.type(title, " with Sam")
    await user.click(screen.getByRole("button", { name: "Update" }))
    expect(screen.queryByRole("group", { name: "Change which times" })).toBeNull()
    expect(tried()).toEqual([["add", expect.objectContaining({ title: "Yoga with Sam", every: WEEKLY.every, start: WEEKLY.start })]])
    await user.click(await screen.findByRole("button", { name: "Edit" }))
    await user.click(await screen.findByRole("button", { name: "Take out" }))
    expect(tried()).toEqual([])
  }, 90_000)
})
