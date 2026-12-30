// The dialogs any page can open: the morning brief, what the last replan changed, what gives when it can't all fit,
// and Ask (the demo's AI is a stand-in that proposes nothing, so what it proposes is given here, in its answer's
// place; the changes it proposes then run on the real Friday).
import { act, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { friday, openFriday, waitForSent } from "@/test/friday"

const HELLO = /^Good (morning|afternoon|evening)$/ // by the hour it is (lib/format.test.ts)
type User = Awaited<ReturnType<typeof openFriday>>["user"]

/** A row of the Plan page's Plan menu. */
async function fromPlanMenu(user: User, row: RegExp) {
  await user.click(await screen.findByRole("button", { name: "Plan", expanded: false }))
  await user.click(await screen.findByRole("button", { name: row }))
}

function dayOn(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

describe("the morning brief", () => {
  it("shows what matters today, what's fixed and what's pressing", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Morning brief/)
    expect(await screen.findByText(HELLO)).toBeTruthy()
    const brief = await friday.q<{ summary: string; rocks: { title: string }[]; fixed: unknown[]; alerts: unknown[] }>("brief")
    const dialog = screen.getByRole("dialog")
    expect(await within(dialog).findByText("What matters today")).toBeTruthy() // with the brief, not before it (23 Dec)
    expect(within(dialog).getByText("Fixed today")).toBeTruthy()
    expect(within(dialog).getByText("Heads up")).toBeTruthy()
    if (brief.summary) await within(dialog).findByText(brief.summary)
    for (const r of brief.rocks) expect(within(dialog).getAllByText(r.title).length).toBeGreaterThan(0)
    if (!brief.rocks.length) expect(within(dialog).getByText("Nothing big today.")).toBeTruthy()
    if (!brief.alerts.length) expect(within(dialog).getByText("Nothing pressing.")).toBeTruthy()
  })

  // 23 Dec, the audit: "start by" a time already gone by, for work with more hours in it than are left before its due
  it("says work that can't be finished in time doesn't fit, not when to start it", async () => {
    const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
    const made = await friday.c<{ result: { item: { id: number } } }>("add", { title: "Ten-hour essay", duration_min: 600, due: `${today}T16:00`, firmness: "hard" })
    try {
      await friday.planned()
      const { user } = await openFriday("/")
      await fromPlanMenu(user, /^Morning brief/)
      const dialog = await screen.findByRole("dialog", { name: "Morning brief" })
      expect(await within(dialog).findByText("Ten-hour essay: doesn't fit before its due")).toBeTruthy()
      expect(within(dialog).queryByText(/Ten-hour essay: start by/)).toBeNull()
    } finally {
      await friday.c("drop", { id: made.result.item.id })
    }
  }, 90_000) // it waits for a plan (15 s or more on a busy machine)

  it("sets today's pace, and remembers whether to show itself each morning", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Morning brief/)
    await screen.findByText(HELLO)
    const paces = await friday.q<{ paces: Record<string, unknown>; now_label: string }>("paces")
    const other = Object.keys(paces.paces).find((p) => p !== paces.now_label)!
    await user.click(await screen.findByRole("button", { name: other }))
    expect((await waitForSent("pace")).body).toEqual({ name: other, for_days: 1 })
    const box = screen.getByRole("checkbox", { name: "Show this when I open Friday each morning" }) as HTMLInputElement
    const was = box.checked
    await user.click(box)
    const sent = await waitForSent("settings_set")
    expect(sent.body).toMatchObject({ key: "notify", value: { morning_brief: !was } })
    try {
      await waitFor(async () => expect((await friday.q<{ notify: Record<string, unknown> }>("settings")).notify.morning_brief).toBe(!was))
    } finally {
      // back as it was: on, it would open by itself over the tests after, in a morning
      const { notify } = await friday.q<{ notify: Record<string, unknown> }>("settings")
      await friday.c("settings_set", { key: "notify", value: { ...notify, morning_brief: was } })
    }
    await user.click(screen.getByRole("button", { name: "See the plan" }))
    await waitFor(() => expect(screen.queryByText(HELLO)).toBeNull())
  })

  it("starts the first thing planned today, when there is one", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Morning brief/)
    await screen.findByText(HELLO)
    const start = await screen.findByRole("button", { name: /^Start / }, { timeout: 3000 }).catch(() => null)
    if (!start) return // nothing of today's left to start at this hour
    await user.click(start)
    expect((await waitForSent("start")).body).toHaveProperty("id")
    await waitFor(() => expect(screen.queryByText(HELLO)).toBeNull())
  })

  it("closes with its × and with Escape", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Morning brief/)
    await screen.findByText(HELLO)
    // named, as a dialog must be for a screen reader (the audit, 12 Nov: the brief, what changed and triage had none)
    await user.click(within(screen.getByRole("dialog", { name: "Morning brief" })).getByRole("button", { name: "Close" }))
    await waitFor(() => expect(screen.queryByText(HELLO)).toBeNull())
    await fromPlanMenu(user, /^Morning brief/)
    await screen.findByText(HELLO)
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByText(HELLO)).toBeNull())
  })
})

// Friday Notes-3 (26 Nov, on the Thanksgiving break, Light): "remove the scheduled times to complete tasks
// ("14:15-14:45" and other instances) bc friday doesn't plan when u do them on break", "Push pace doesn't exist on
// break, neither do any of the other paces", and four things in the brief where the day's list had three.
describe("the morning brief on a break day", () => {
  type Brief = { summary: string; pace: string | null; rocks: { title: string }[]; vacation: { name: string } | null }
  const times = /\d{1,2}(:\d{2})?\s*(am|pm)?\s*–\s*\d{1,2}(:\d{2})?/i // "5pm–6pm", "17:00–18:00"

  it("lists the day's things by name, with no times and no pace", async () => {
    const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
    await friday.c("pace", { name: "Push", for_days: 3 })
    const made = await friday.c<{ result: { vacation: { id: number } } }>("vacation_add", { name: "Long weekend", start: today, end: dayOn(2), mode: "light", work_min: 240 })
    try {
      const reading = await friday.c<{ result: { item: { id: number } } }>("add", { title: "Break reading", duration_min: 60, due: `${dayOn(2)}T23:00` })
      // a time the plan holds for it later today (the screens' clock is 2pm), as the tester's "14:15–14:45"
      await friday.c("pin", { id: reading.result.item.id, start: `${today}T17:00`, kind: "locked" })
      await friday.planned()
      const brief = await friday.q<Brief>("brief")
      const day = await friday.q<{ items: { title: string }[] }>("vacation_day", { date: today })
      // one list: the brief's things are the day's, in its order
      expect(brief.rocks.map((r) => r.title)).toEqual(day.items.map((t) => t.title))
      expect(brief.vacation?.name).toBe("Long weekend")
      const { user } = await openFriday("/")
      await fromPlanMenu(user, /^Morning brief/)
      const dialog = await screen.findByRole("dialog", { name: "Morning brief" })
      await within(dialog).findByText(brief.summary)
      for (const r of brief.rocks) expect((await within(dialog).findAllByText(r.title)).length).toBeGreaterThan(0)
      await waitFor(() => expect(within(dialog).queryAllByText(times).map((e) => e.textContent)).toEqual([]))
      expect(within(dialog).queryByText("Pace today")).toBeNull()
      expect(within(dialog).queryByText(/pace/i)).toBeNull()
      for (const p of ["Normal", "Easy", "Push"]) expect(within(dialog).queryByRole("button", { name: p })).toBeNull()
      // where the pace was, why there are no times
      expect(within(dialog).getByText("Long weekend · day 1 of 3 · whenever suits, no set times")).toBeTruthy()
    } finally {
      await friday.c("vacation_delete", { id: made.result.vacation.id })
      await friday.c("pace", { name: "Normal", for_days: 1 })
    }
  })

  it("is an ordinary brief again off the break: times and the pace", async () => {
    await friday.planned()
    const brief = await friday.q<Brief>("brief")
    expect(brief.vacation).toBeNull()
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Morning brief/)
    const dialog = await screen.findByRole("dialog", { name: "Morning brief" })
    expect(await within(dialog).findByText("Pace today")).toBeTruthy()
    for (const p of ["Normal", "Easy", "Push"]) expect(await within(dialog).findByRole("button", { name: p })).toBeTruthy()
  })
})

describe("what changed", () => {
  it("says what led to the last replan and what it moved, and closes", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^What changed/)
    expect(await screen.findByText("What changed")).toBeTruthy()
    const dialog = screen.getByRole("dialog", { name: "What changed" })
    await waitFor(() => expect(within(dialog).queryByText("Working out what would move…")).toBeNull())
    await user.click(within(dialog).getByRole("button", { name: "Close" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
  })
})

// How long the dialog may take to say what gives. 6 Dec: on a Linux server the two tests that wait for it took 13 s
// each with nothing else running, and in a full run the dialog hadn't answered in the 20 s they gave it (both
// failed). They wait for the plan first, as a page does (friday.planned), then this long for the dialog's answer.
const ANSWERED = 60_000
/** Waits until it has said what gives: what's late, what's past a due that can slip, or neither. In the dialog itself:
 * the Plan page under it says what's past its due in the same words. */
async function told() {
  const dialog = await screen.findByRole("dialog", { name: "What gives when it can't all fit" })
  await waitFor(() => expect(within(dialog).queryByText(/^(Working|Couldn’t work) out what could give$/)).toBeNull(), { timeout: ANSWERED })
}

describe("what gives when it can't all fit", () => {
  it("says everything fits when nothing is late", async () => {
    const { user, client } = await openFriday("/?triage")
    await told()
    client.setQueryData(["triage"], { late: {}, late_ids: [], late_items: [], slipping: [], options: [], events: [] }) // at whatever hour it runs
    expect(await screen.findByText("Everything fits")).toBeTruthy()
    expect(screen.getByText("Nothing is going late.")).toBeTruthy()
    expect(screen.getByRole("button", { name: /^Apply/ }).hasAttribute("disabled")).toBe(true)
    await user.click(screen.getByRole("button", { name: "Close" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
  }, 90_000)

  it("with work going late, offers options best first, and applies the one you pick with an Undo", async () => {
    // a long piece of work, in as many sittings as it takes, due in two days: too much to fit, at any hour the test runs
    const due = `${dayOn(2)}T12:00`
    const made = await friday.c<{ result: { item: { id: number } } }>("add", { title: "Capstone report", duration_min: 1500, due, shape: "split" })
    const id = made.result.item.id
    await friday.planned() // late now is the plan's (24 Nov), as the Plan page says it
    let triage = await friday.q<{ late: Record<string, number>; options: { action: string; skip_title: string | null; late_hours_saved: number }[] }>("triage")
    for (const minutes of [2200, 3000, 4000, 5000]) {
      if (triage.options.some((o) => !o.skip_title && o.late_hours_saved > 0)) break
      await friday.c("edit", { id, duration_min: minutes })
      await friday.planned()
      triage = await friday.q("triage")
    }
    const option = triage.options.find((o) => !o.skip_title && o.late_hours_saved > 0)
    expect(option, JSON.stringify(triage).slice(0, 400)).toBeTruthy()
    const { user } = await openFriday("/?triage")
    expect(await screen.findByText(/ won’t make it$/, {}, { timeout: 20_000 })).toBeTruthy()
    expect(screen.getByText(/^Late now: .*Capstone report/)).toBeTruthy()
    expect(screen.getByText("Best options first. Pick one or combine them.")).toBeTruthy()
    expect(screen.getByText("Pick what gives")).toBeTruthy()
    expect(screen.getByText("Best fit")).toBeTruthy()
    const row = screen.getByRole("button", { name: new RegExp(option!.action.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) })
    await user.click(row)
    expect(screen.getByText(/late after these$|^On time after these$/)).toBeTruthy()
    await user.click(row) // picked again: not picked
    expect(screen.getByText("Pick what gives")).toBeTruthy()
    await user.click(row)
    await user.click(screen.getByRole("button", { name: /^Apply/ }))
    await waitForSent("edit")
    await waitFor(() => expect(screen.queryByText(/ won’t make it$/)).toBeNull())
    expect(await screen.findByText(option!.action)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Undo" }))
    await waitForSent("undo")
    expect(await screen.findByText("Undone")).toBeTruthy()
    await waitFor(async () => expect((await friday.q<{ id: number; due: string }[]>("items")).find((i) => i.id === id)?.due).toBe(due), { timeout: 10_000 })
  }, 120_000)

  // 30 Nov, a tester's list of what late work should offer, and your answers: an event worked through before, to work
  // through; any event before the due, picked; and leaving it late, always there
  it("offers to work through an event, to pick one, and to leave it late", async () => {
    const report = (await friday.c<{ result: { item: { id: number } } }>("add", { title: "Late report", duration_min: 60, due: `${dayOn(1)}T09:00` })).result.item.id
    const club = (await friday.c<{ result: { item: { id: number } } }>("add", { title: "Club meeting", when: "fixed", start: `${dayOn(1)}T07:00`, end: `${dayOn(1)}T08:00` })).result.item.id
    await friday.planned()
    const { user, client } = await openFriday("/?triage")
    await told()
    client.setQueryData(["triage"], {
      late: { "Late report": 2 },
      late_ids: [report],
      late_items: [{ item_id: report, title: "Late report", hours: 2, due: `${dayOn(1)}T09:00`, planned: true, waiting: [], waits_for: null }],
      options: [{ action: "Work through Club meeting (Tue 7am)", steps: [{ command: "event_choice", input: { id: club, choice: "through" } }], late_hours_saved: 1, side_effects: ["You've worked through it before"], skip_title: "Club meeting" }],
      events: [{ id: club, title: "Club meeting", start: `${dayOn(1)}T07:00`, end: `${dayOn(1)}T08:00` }],
    })
    expect(await screen.findByText("Work through Club meeting (Tue 7am)")).toBeTruthy()
    expect(screen.getByRole("group", { name: "Going to Club meeting?" }).textContent).toContain("Work through")
    await user.click(screen.getByRole("button", { name: "Pick an event to work through…" }))
    const picker = screen.getAllByText("Club meeting").map((e) => e.closest("div")).find((d) => d?.textContent?.includes("Work through") && !d.textContent.includes("Going")) as HTMLElement
    await user.click(within(picker).getByRole("button", { name: "Work through" }))
    expect((await waitForSent("event_choice")).body).toEqual({ id: club, choice: "through" })
    await user.click(screen.getByRole("button", { name: "Leave it late" }))
    expect((await waitForSent("late_accept")).body).toEqual({ item_ids: [report] })
    await friday.c("event_choice", { id: club, choice: "going" })
  }, 150_000)

  // 20 Nov, a user's notes: "2.0 h of work won't make it ... Pick what gives" with nothing to pick
  it("says so when nothing it tried would help, and where to go from there", async () => {
    await friday.planned()
    const { client } = await openFriday("/?triage")
    await told()
    client.setQueryData(["triage"], { late: { "brain dump study": 2 }, late_items: [{ item_id: 1, title: "brain dump study", hours: 2, due: null, planned: true, waiting: [], waits_for: null }], options: [] }) // the answer the notes saw
    expect(await screen.findByText("brain dump study won’t make it")).toBeTruthy()
    expect(screen.queryByText("Pick what gives")).toBeNull()
    expect(screen.getByText("Nothing to pick")).toBeTruthy()
    expect(screen.getAllByRole("status").find((e) => e.textContent?.startsWith("Nothing Friday tried"))?.textContent).toMatch(/^Nothing Friday tried gets this done in time: .* In the Inbox, leave it late, move its due or drop it\.$/)
  }, 150_000)
})

// The AI's answer, given in the stand-in's place: the request still goes to Friday, and its answer is replaced.
type Action = { sentence: string; command: string; input: Record<string, unknown>; error?: string | null; event?: boolean }
let realFetch: typeof fetch | null = null // the page's own (setup.ts notes what it sends), taken when first replaced
function answerAs(answer: { reply: string; actions: Action[] } | { status: number; message: string }, delay = 0) {
  realFetch ??= window.fetch
  const real = realFetch
  const stand = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    if (!url.includes("/api/c/ask_claude")) return real(input, init)
    await real(input, { ...init, signal: undefined })
    if (delay)
      await new Promise<void>((done, fail) => {
        const timer = setTimeout(done, delay)
        init?.signal?.addEventListener("abort", () => (clearTimeout(timer), fail(new DOMException("Stopped", "AbortError"))))
      })
    if ("status" in answer) return new Response(JSON.stringify({ message: answer.message }), { status: answer.status, headers: { "content-type": "application/json" } })
    return new Response(JSON.stringify({ command_id: null, result: answer }), { headers: { "content-type": "application/json" } })
  }) as typeof fetch
  window.fetch = stand
  globalThis.fetch = stand
}
afterEach(() => {
  if (!realFetch) return
  window.fetch = realFetch
  globalThis.fetch = realFetch
})

/** What you want, typed in a box that may still hold a question stopped earlier (it comes back with the window). */
async function typeAsk(user: User, text: string) {
  const box = await screen.findByRole("textbox", { name: "What you want" })
  await user.clear(box)
  await user.type(box, text)
}

const movieNight = (): Action => {
  const day = dayOn(4)
  return { sentence: "Add Movie night on the calendar", command: "add", input: { title: "Movie night", when: "fixed", start: `${day}T20:00`, end: `${day}T22:00` }, event: true }
}

describe("Ask", () => {
  it("opens from the Plan menu with the box focused; Ask waits for words", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    const box = await screen.findByRole("textbox", { name: "What you want" })
    await waitFor(() => expect(document.activeElement).toBe(box))
    expect(screen.getByRole("button", { name: "Ask" }).hasAttribute("disabled")).toBe(true)
    expect(screen.getByText(/only proposes; nothing changes until you apply it/)).toBeTruthy()
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "What you want" })).toBeNull())
  })

  it("sends what you typed, and says so when the AI has nothing to change", async () => {
    answerAs({ reply: "", actions: [] })
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    await typeAsk(user, "Move my gym to Thursday")
    await user.click(screen.getByRole("button", { name: "Ask" }))
    expect((await waitForSent("ask_claude")).body).toEqual({ text: "Move my gym to Thursday", purpose: "anything" })
    expect(await screen.findByText(/had no changes to suggest for this. Try saying it another way./, {}, { timeout: 10_000 })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Ask again" }))
    expect(screen.getByRole("button", { name: "Ask" })).toBeTruthy()
  })

  it("in the demo, says the stand-in AI can't answer (24 Dec, the audit: \"Try saying it another way\", whatever you asked)", async () => {
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    await typeAsk(user, "Move my gym to Thursday")
    await user.click(screen.getByRole("button", { name: "Ask" }))
    expect(await screen.findByText(/The demo's stand-in AI can't answer questions./, {}, { timeout: 10_000 })).toBeTruthy()
    expect(screen.queryByText(/Try saying it another way/)).toBeNull()
  })

  it("lists what it would change, ticked, with what can't run unticked; Apply runs the ticked ones as one change", async () => {
    answerAs({
      reply: "Here's a movie night, and the moon stays where it is.",
      actions: [movieNight(), { sentence: "Move the moon", command: "edit", input: { id: 0 }, error: "Nothing is called the moon" }],
    })
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    await typeAsk(user, "Plan a movie night")
    await user.keyboard("{Meta>}{Enter}{/Meta}")
    expect(await screen.findByText("Here's a movie night, and the moon stays where it is.", {}, { timeout: 10_000 })).toBeTruthy()
    expect(screen.getByText(/wants to$/)).toBeTruthy()
    const movie = screen.getByRole("button", { name: /Add Movie night on the calendar/ })
    const moon = screen.getByRole("button", { name: /Move the moon/ })
    expect(movie.getAttribute("aria-pressed")).toBe("true")
    expect(moon.hasAttribute("disabled")).toBe(true)
    expect(screen.getByText("Nothing is called the moon")).toBeTruthy()
    expect((await screen.findAllByText(/Checking whether you have time…|you have time|late/)).length).toBeGreaterThan(0)
    await user.click(movie) // unticked: nothing to apply
    expect(screen.getByRole("button", { name: /^Apply/ }).hasAttribute("disabled")).toBe(true)
    await user.click(movie)
    await user.click(screen.getByRole("button", { name: /^Apply 1/ }))
    expect((await waitForSent("add")).body).toMatchObject({ title: "Movie night", when: "fixed" })
    expect(await screen.findByText("Applied 1 change")).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "What you want" })).toBeNull())
    await waitFor(async () => expect((await friday.q<{ title: string }[]>("events", { text: "Movie night" })).some((i) => i.title === "Movie night")).toBe(true))
    await user.click(screen.getByRole("button", { name: "Undo" }))
    await waitForSent("undo")
    await waitFor(async () => expect((await friday.q<{ title: string }[]>("events", { text: "Movie night" })).some((i) => i.title === "Movie night")).toBe(false))
  })

  it("with events changed without asking, applies an event at once, with its own Undo", async () => {
    answerAs({ reply: "", actions: [movieNight()] })
    const { user, client } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    const auto = await screen.findByRole("switch", { name: "Change calendar events without asking" })
    await user.click(auto)
    expect((await waitForSent("settings_set")).body).toMatchObject({ key: "claude", value: { events_without_asking: true } })
    await waitFor(async () => expect((await friday.q<{ claude: { events_without_asking: boolean } }>("settings")).claude.events_without_asking).toBe(true))
    await client.invalidateQueries({ queryKey: ["settings"] }) // what Friday's live updates do in a browser
    await waitFor(() => expect(screen.getByRole("switch", { name: "Change calendar events without asking" }).getAttribute("aria-checked")).toBe("true"))
    expect(screen.getByText(/Changes to calendar events apply at once; the rest wait for you./)).toBeTruthy()
    await typeAsk(user, "Movie night on Saturday")
    await user.click(screen.getByRole("button", { name: "Ask" }))
    expect(await screen.findByText("Done: a change to your calendar", {}, { timeout: 10_000 })).toBeTruthy()
    expect(await screen.findByText("Changed an event without asking")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Undo the change made" }))
    await waitForSent("undo")
    await waitFor(() => expect(screen.queryByText("Done: a change to your calendar")).toBeNull())
    expect(screen.getByRole("button", { name: /^Apply 1/ })).toBeTruthy() // taken back: yours to apply again
    await user.click(screen.getByRole("switch", { name: "Change calendar events without asking" }))
    expect((await waitForSent("settings_set")).body).toMatchObject({ key: "claude", value: { events_without_asking: false } })
    await waitFor(async () => expect((await friday.q<{ claude: { events_without_asking: boolean } }>("settings")).claude.events_without_asking).toBe(false))
    await client.invalidateQueries({ queryKey: ["settings"] })
    await user.click(screen.getByRole("button", { name: "Discard" }))
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "What you want" })).toBeNull())
  })

  it("counts the seconds while it thinks, and stops waiting when you say", async () => {
    answerAs({ reply: "Too late", actions: [] }, 10_000)
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    await typeAsk(user, "Something slow")
    await user.click(screen.getByRole("button", { name: "Ask" }))
    expect(await screen.findByText(/^Asking .*… \d+s$/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Stop" }))
    expect(await screen.findByRole("button", { name: "Ask" })).toBeTruthy()
    expect(screen.queryByText("Too late")).toBeNull()
  })

  it("closed while it thinks, says when the answer comes and opens on it", async () => {
    answerAs({ reply: "A quiet week ahead.", actions: [] }, 800)
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    await typeAsk(user, "How does my week look")
    await user.click(screen.getByRole("button", { name: "Ask" }))
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }))
    expect(await screen.findByText(/answered “How does my week look”/, {}, { timeout: 15_000 })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "See it" }))
    expect(await screen.findByText("A quiet week ahead.", {}, { timeout: 5000 })).toBeTruthy()
  })

  it("says what went wrong when the AI couldn't answer", async () => {
    answerAs({ status: 400, message: "The AI isn't set up yet" })
    const { user } = await openFriday("/")
    await fromPlanMenu(user, /^Ask /)
    await typeAsk(user, "Anything")
    await user.click(screen.getByRole("button", { name: "Ask" }))
    expect(await screen.findByText("The AI isn't set up yet", {}, { timeout: 10_000 })).toBeTruthy()
  })

  // 25 Dec: the row was made anew when the AI's name came, and a click at that moment did nothing
  it("opens from the row you pressed, though the AI's name comes as you press it", async () => {
    const { user, client } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: "Plan", expanded: false }))
    const row = await screen.findByRole("button", { name: /^Ask / })
    await waitFor(() => expect(client.getQueryData(["inbox"])).toBeTruthy())
    act(() => void client.setQueryData<{ llm: object }>(["inbox"], (was) => was && { ...was, llm: { ...was.llm, name: "Somebody" } }))
    expect(await screen.findByRole("button", { name: /^Ask Somebody/ })).toBe(row)
    await user.click(row)
    expect(await screen.findByRole("textbox", { name: "What you want" })).toBeTruthy()
  })

  it("asks from search, with what you typed there", async () => {
    const { user } = await openFriday("/")
    await user.keyboard("{Meta>}k{/Meta}")
    await user.type(await screen.findByRole("textbox", { name: "Search" }), "free up friday")
    await user.click(await screen.findByRole("button", { name: /^Ask .*: free up friday/ }))
    expect(((await screen.findByRole("textbox", { name: "What you want" })) as HTMLTextAreaElement).value).toBe("free up friday")
  })
})
