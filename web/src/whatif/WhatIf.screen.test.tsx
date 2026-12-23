// What if over Alex's sample: started from the Plan menu, it's a mode the header says you're in; what you try is kept
// beside the week rather than sent, planned with your week to say how it lands, and made real only on Keep.
import { act, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, onTestFinished } from "vitest"
import { runCommand } from "@/hooks/useCommand"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { stub } from "@/test/stub"
import { whatIf } from "./store"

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
