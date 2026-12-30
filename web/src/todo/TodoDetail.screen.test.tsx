// One task's detail beside the To-do list: its tag, kind and due from their pickers, how firm the deadline is,
// whether it's pointless late or runs by itself, the estimate, time to get there, how much is done, time logged
// without the timer, Start, Done, See on plan, and Delete (one of a repeat, or every one).
import { configure, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { dur } from "@/lib/format"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"

// A real server, replanning after each change: a moment longer than the default second to answer.
configure({ asyncUtilTimeout: 5000 })

const items = () => friday.q<Item[]>("items", { status: "all" })
const itemNamed = async (title: string) => (await items()).find((i) => i.title === title && i.status === "todo") as Item

/** Open assignments in Short term with a tag, soonest due first, each its own title: which the sample's three weeks
 * finish early moves with the planner (17 Nov: with work going in as soon as there's time, HW 10 and WebWork 10 and
 * 11 were done). `fresh`: none of it done yet, so its detail says Start now rather than Resume. */
async function openAssignments(fresh = false) {
  const open = (await items()).filter((i) => i.status === "todo" && i.preset === "Assignment" && !i.long_term && i.area && (!fresh || !i.done_min))
  return open.filter((i) => open.filter((o) => o.title === i.title).length === 1).sort((a, b) => (a.due ?? "~").localeCompare(b.due ?? "~") || a.id - b.id)
}

/** A day as the API writes it, `days` from today on the page's clock (the server's): "2026-11-13". */
const ymd = (days: number) => {
  const d = new Date(Date.now() + days * 86_400_000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

let spares = 0
/** The `n`th of the open assignments above, soonest due first; when the sample has finished all but a few, spares
 * are added through the API, so no test here waits on which homework the simulation happened to leave open. */
async function assignment(n: number): Promise<Item> {
  let open = await openAssignments()
  if (open.length > n) return open[n]
  for (let k = open.length; k <= n; k++) await friday.c("add", { title: `Spare problem set ${++spares}`, preset: "Assignment", area: "MATH 1910", due: `${ymd(4 + spares)}T23:59`, duration_min: 120 })
  open = await openAssignments()
  return open[n]
}

/** An open assignment with a session planned from now on, by its title. */
async function plannedAssignment(): Promise<string> {
  const { now, today } = await friday.q<{ now: string; today: string }>("calendar", { start: "2026-01-01", days: "1" })
  let id: number | undefined
  await waitFor(
    async () => {
      // the plan Friday has saved, not the quick placement it shows while replanning after an earlier test's change:
      // a task's detail lists the saved plan's sessions (17 Nov: one picked mid-replan had none there yet)
      const s = await friday.q<{ generation: number; plan_generation: number | null }>("status")
      expect(s.plan_generation).toBe(s.generation)
      const plan = await friday.q<{ blocks: { item_id: number; key: string; preset?: string | null; start: string }[] }>("plan", { start: `${today}T00:00`, end: `${ymd(14)}T00:00` })
      const open = new Set((await openAssignments()).map((i) => i.id))
      id = plan.blocks.find((b) => b.key.startsWith("T") && b.start >= now && open.has(b.item_id))?.item_id
      expect(id).toBeTruthy()
    },
    { timeout: 30_000, interval: 500 },
  )
  return (await items()).find((i) => i.id === id)?.title as string
}

/** The To-do page with task `title` open beside the list. */
async function detailOf(title: string) {
  const item = await itemNamed(title)
  const f = await openFriday(`/todo?item=${item.id}`)
  await screen.findByText("Planned sessions", {}, { timeout: 10_000 })
  const aside = screen.getByText("Planned sessions").closest("aside") as HTMLElement
  return { ...f, item, aside }
}

/** The details' line under the length: whose it is, and why. */
const lengthLine = (aside: HTMLElement) => aside.querySelector("[data-length-by]") as HTMLElement
describe("a task's detail", () => {
  it("shows the task, what's left and its planned sessions, and Close puts it away", async () => {
    // how much the sample did depends on the day it's lived to: none of it, so all of it is left
    const task = await assignment(0)
    await friday.c("progress", { id: task.id, share: 0 })
    const { user, aside } = await detailOf(task.title)
    expect(within(aside).getByText(task.title)).toBeTruthy()
    expect(within(aside).getByText(`${dur(task.duration_min as number)} to do`)).toBeTruthy()
    expect(within(aside).getByText(`${dur(task.duration_min as number)} left`)).toBeTruthy()
    expect(within(aside).getByRole("slider", { name: "How much is done" }).getAttribute("aria-valuenow")).toBe("0")
    await user.click(within(aside).getByRole("button", { name: "Close" }))
    await waitFor(() => expect(screen.queryByText("Planned sessions")).toBeNull())
    expect(window.location.hash).not.toContain("item=")
  })

  // 22 Nov: "make it such that I can edit the name of a task in the to-do sidebar when I click the big title"
  it("renames the task from its big title: Enter saves, Escape leaves it as it was", async () => {
    const task = await assignment(2)
    const { user, aside, item } = await detailOf(task.title)
    await user.click(within(aside).getByRole("button", { name: task.title }))
    const field = within(aside).getByRole("textbox", { name: "Title" })
    await user.clear(field)
    await user.type(field, "Renamed problem set{Escape}")
    expect(within(aside).queryByRole("textbox", { name: "Title" })).toBeNull()
    expect(within(aside).getByRole("button", { name: task.title })).toBeTruthy()
    await user.click(within(aside).getByRole("button", { name: task.title }))
    await user.clear(within(aside).getByRole("textbox", { name: "Title" }))
    await user.type(within(aside).getByRole("textbox", { name: "Title" }), "  Renamed problem set {Enter}")
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, title: "Renamed problem set" })
    expect(await within(aside).findByRole("button", { name: "Renamed problem set" })).toBeTruthy()
    await friday.c("edit", { id: item.id, title: task.title }) // as it was, for the tests after
  })

  it("changes the tag and the kind from their pickers", async () => {
    await assignment(1)
    const [task] = (await openAssignments()).filter((i) => i.area !== "Rocketry").slice(-1)
    const { user, aside, item } = await detailOf(task.title)
    await user.click(within(aside).getByRole("button", { name: task.area as string }))
    await user.click(within(aside).getByRole("button", { name: "Rocketry" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, area: "Rocketry" })
    await user.click(await within(aside).findByRole("button", { name: "Assignment" }))
    await user.click(within(aside).getByRole("button", { name: "Errand" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, preset: "Errand" })
    await waitFor(async () => expect(await itemNamed(task.title)).toMatchObject({ area: "Rocketry", preset: "Errand" }))
    await friday.c("edit", { id: item.id, area: task.area, preset: task.preset }) // as it was, for the tests after
  })

  it("moves the due with a quick pick, keeping its time of day", async () => {
    // one due at the end of a day still to come (one gone by says "(in -1 days)": see dueSummary)
    await assignment(2)
    const task = (await openAssignments()).find((i) => i.due?.endsWith("T23:59") && i.due >= `${ymd(0)}T23:59`) as Item
    const { user, aside, item } = await detailOf(task.title)
    await user.click(within(aside).getByRole("button", { name: /11:59pm/ }))
    expect(within(aside).getByText(/^Due \w{3}, \w{3} \d+, .* \((today|tomorrow|in \d+ days)\)$/)).toBeTruthy()
    await user.click(within(aside).getByRole("button", { name: "In a week" }))
    const sent = await waitForSent("edit")
    expect(sent.body).toEqual({ id: item.id, due: expect.stringMatching(/T23:59$/) })
    await user.click(within(aside).getByRole("button", { name: "No due date" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, due: null })
    await waitFor(async () => expect((await items()).find((i) => i.id === item.id)?.due).toBeNull())
    await friday.c("edit", { id: item.id, due: task.due }) // its own due again, for the tests after
  })

  it("sets how firm the deadline is, whether it's pointless late, and whether it runs by itself", async () => {
    // an assignment of its own, with a hard deadline: this one ends up soft, pointless late and running by itself
    const made = await friday.c<{ result: { item: Item } }>("add", { title: "Firm worksheet", preset: "Assignment", area: "PHYS 1112", due: `${ymd(6)}T08:00`, duration_min: 60, firmness: "hard" })
    const { user, aside, item } = await detailOf(made.result.item.title)
    await user.click(within(aside).getByRole("button", { name: "Soft" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, firmness: "soft" })
    expect(within(aside).getByText(/Planned late if it can't be on time\.|later it's done/)).toBeTruthy()
    await user.click(within(aside).getByRole("button", { name: "⏳ Pointless" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, expires: true })
    expect(await within(aside).findByText(/Your choice for this one\. Never planned after it's due\./)).toBeTruthy()
    await user.click(within(aside).getByRole("button", { name: "Still worth doing" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, expires: false })
    expect(within(aside).getByText("Off: you work on it the whole time.")).toBeTruthy()
    await user.click(within(aside).getByRole("switch", { name: "Runs by itself" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, background: true })
    expect(await within(aside).findByText(/Friday holds 15 minutes to start it/)).toBeTruthy()
    await friday.c("drop", { id: item.id })
  })

  it("says exam prep is pointless late by default", async () => {
    // the sample's open exam prep, or some of its own if all of it is done
    const prep =
      (await items()).find((i) => i.status === "todo" && i.preset === "Exam prep" && i.expires === null) ??
      (await friday.c<{ result: { item: Item } }>("add", { title: "Prep: practice quiz", preset: "Exam prep", due: `${ymd(5)}T19:00`, duration_min: 60 })).result.item
    const { aside } = await detailOf(prep.title)
    // 24 Dec, the user's answer: prep due before its exam stays open until the exam starts
    expect(within(aside).getByText(/As for all exam prep\. Never planned once it's due, or once its exam starts if that's later\./)).toBeTruthy()
    expect(within(aside).getByRole("button", { name: "⏳ Pointless" }).getAttribute("aria-pressed")).toBe("true")
  })

  // 30 Nov, the user: "cuts the prep off of all exams evenly (but this is custom so it should be a rule)"
  it("says how far your rule cut exam prep that doesn't all fit", async () => {
    const made: number[] = []
    for (const [n, day] of [[1, 2], [2, 3]] as const) {
      const add = await friday.c<{ result: { item: Item } }>("add", { title: `Prep: huge final ${n}`, preset: "Exam prep", due: `${ymd(day)}T09:00`, duration_min: 80 * 60 })
      made.push(add.result.item.id)
    }
    const rule = await friday.c<{ result: { message: string } }>("rule_add", { text: "If exam prep doesn't all fit, cut every exam's prep evenly" })
    expect(rule.result.message).toBe("Added: If exam prep doesn't all fit, every exam's prep is cut by the same share")
    await waitFor(
      async () => {
        const s = await friday.q<{ generation: number; plan_generation: number | null }>("status")
        expect(s.plan_generation).toBe(s.generation)
      },
      { timeout: 30_000, interval: 500 },
    )
    // the server's words for it: one share for every exam where they share their days, else this exam's own (13 Dec)
    const said = (await friday.q<{ cut: string | null }>("item", { id: String(made[0]) })).cut ?? ""
    expect(said).toMatch(/^Cut to .+ of 80 h(: your rule cuts every exam's prep to \d+%| \(\d+%\): your rule cuts exam prep to what fits before each exam, the same share where exams share their days)$/)
    const { aside } = await detailOf("Prep: huge final 1")
    expect(await within(aside).findByText(`${said}.`)).toBeTruthy()
    const mine = (await friday.q<{ name: string; type: string }[]>("rules")).find((r) => r.type === "even_cut") as { name: string }
    await friday.c("rule_remove", { name: mine.name })
    for (const id of made) await friday.c("drop", { id })
  }, 90_000)

  it("steps the estimate up and down, saved once the presses stop, or sets it from the picker", async () => {
    // an hour and a half to start from, whatever its own estimate is
    const [task] = (await openAssignments()).slice(-1)
    await friday.c("edit", { id: task.id, duration_min: 90 })
    sent.length = 0 // that edit was the test's, not the page's
    const { user, aside, item } = await detailOf(task.title)
    await user.click(within(aside).getByRole("button", { name: "More: 1h 45m" }))
    await user.click(within(aside).getByRole("button", { name: "More: 2h" }))
    const saved = await waitForSent("edit")
    expect(saved.body).toEqual({ id: item.id, duration_min: 120 })
    await waitFor(() => expect(within(aside).getByRole("button", { name: "Less: 1h 45m" })).toBeTruthy(), { timeout: 5000 })
    await user.click(within(aside).getByRole("button", { name: "Less: 1h 45m" }))
    await waitFor(async () => expect((await itemNamed(task.title)).duration_min).toBe(105), { timeout: 5000 })
    await user.click(within(aside).getByRole("button", { name: "Set" }))
    await user.click(within(aside).getByRole("button", { name: "3h" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, duration_min: 180 })
    await waitFor(async () => expect((await itemNamed(task.title)).duration_min).toBe(180))
    await friday.c("edit", { id: item.id, duration_min: task.duration_min }) // its own estimate again
  })

  // 22 Dec, the user: "the 'friday decides' button doesn't actually do anything". Three an hour and three quarters long.
  async function timedAlike(title: string) {
    for (const minutes of [105, 105, 105]) {
      const { result } = await friday.c<{ result: { item: Item } }>("add", { title, preset: "Errand", duration_min: 30 })
      await friday.c("done", { id: result.item.id, actual_min: minutes })
    }
  }

  it("Friday decides: the length it says, at once, and it's saved as Friday's", async () => {
    await timedAlike("Rocket glue run")
    await friday.c("add", { title: "Rocket glue run", preset: "Errand", duration_min: 30 })
    sent.length = 0 // those were the test's, not the page's
    const { user, aside, item } = await detailOf("Rocket glue run")
    const { minutes: would, detail } = (await friday.q<{ guess: { minutes: number; detail: { range: [number, number] } } }>("item", { id: String(item.id) })).guess
    expect(would).not.toBe(30)
    const range = `${dur(detail.range[0])} to ${dur(detail.range[1])}, most likely ${dur(would)}` // 24 Dec, change 7: how sure
    expect(lengthLine(aside).textContent).toBe(`Your length. Friday would say ${range}.`)
    await user.click(within(aside).getByRole("button", { name: "Set" }))
    const decides = within(aside).getByRole("button", { name: "Friday decides" })
    expect(decides.getAttribute("aria-pressed")).toBe("false")
    const slow = holdCommand("edit")
    try {
      await user.click(decides)
      // before the server has answered: the new length, whose it is, and the button lit
      expect(lengthLine(aside).textContent).toContain(`${range}: 3 like it took you 1h 45m each`)
      expect(within(aside).getByRole("button", { name: `Less: ${dur(would - 15)}` })).toBeTruthy()
      expect(within(aside).getByRole("button", { name: "Friday decides" }).getAttribute("aria-pressed")).toBe("true")
    } finally {
      slow.release()
      slow.restore()
    }
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, duration_min: null })
    await waitFor(async () => {
      const now = await itemNamed("Rocket glue run")
      expect([now.duration_min, now.length_by]).toEqual([would, "friday"])
    })
    expect(within(aside).getByRole("button", { name: "Friday decides" })).toBeTruthy() // the panel stays open
    // a size of yours again: the button goes out, and it says what Friday would
    await user.click(within(aside).getByRole("button", { name: "30m" }))
    expect(lengthLine(aside).textContent).toBe(`Your length. Friday would say ${range}.`)
    expect(within(aside).getByRole("button", { name: "Friday decides" }).getAttribute("aria-pressed")).toBe("false")
    await waitFor(async () => expect((await itemNamed("Rocket glue run")).length_by).toBe("you"))
  })

  it("Friday decides with nothing like it: the kind's usual length, and it says so", async () => {
    await friday.c("add", { title: "Zeppelin varnish", preset: "Chore", duration_min: 240 })
    sent.length = 0 // that was the test's, not the page's
    const { user, aside } = await detailOf("Zeppelin varnish")
    await user.click(within(aside).getByRole("button", { name: "Set" }))
    await user.click(within(aside).getByRole("button", { name: "Friday decides" }))
    expect(lengthLine(aside).textContent).toMatch(/^[\dhm ]+ to [\dhm ]+, most likely [\dhm ]+: nothing like it yet, so (what a Chore usually takes you|a Chore’s usual length(, and not sure)?)\.$/)
    await waitFor(async () => expect((await itemNamed("Zeppelin varnish")).length_by).toBe("friday"))
    expect((await itemNamed("Zeppelin varnish")).duration_min).toBeLessThan(240)
  })

  it("the length you step to is yours, and says so at once", async () => {
    await friday.c("add", { title: "Zeppelin polish", preset: "Chore" })
    sent.length = 0 // that was the test's, not the page's
    const { user, aside, item } = await detailOf("Zeppelin polish")
    expect(lengthLine(aside).textContent).toMatch(/^[\dhm ]+ to [\dhm ]+, most likely /)
    await user.click(within(aside).getByRole("button", { name: /^More: / }))
    const saved = await waitForSent("edit")
    expect(saved.body).toEqual({ id: item.id, duration_min: (item.duration_min as number) + 15 })
    await waitFor(() => expect(lengthLine(aside).textContent).toMatch(/^Your length\. Friday would say /))
  })

  it("keeps time free around it to get there and back", async () => {
    const task = await assignment(0)
    const { user, aside, item } = await detailOf(task.title)
    expect(within(aside).getByText("Work can sit right up against it.")).toBeTruthy()
    await user.click(within(aside).getByRole("button", { name: "15 min" }))
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, buffer_before_min: 15, buffer_after_min: 15 })
    expect(await within(aside).findByText("15 min kept free before and after, to get there and back.")).toBeTruthy()
    await user.click(within(aside).getAllByRole("button", { name: "None" }).at(-1) as HTMLElement) // the deadline has a None too
    expect((await waitForSent("edit")).body).toEqual({ id: item.id, buffer_before_min: null, buffer_after_min: null })
  })

  it("says how much is done with the keyboard, and Start over counts none of it", async () => {
    // how long it is and how much the sample did depend on the day it's lived to: set to 1h 15m of 4h
    const task = await assignment(1)
    await friday.c("edit", { id: task.id, duration_min: 240 })
    await friday.c("progress", { id: task.id, share: 0.3125 })
    sent.length = 0 // those were the test's, not the page's
    const { user, aside, item } = await detailOf(task.title)
    expect(within(aside).getByText("Done so far: 31%")).toBeTruthy() // as you said it (24 Dec, change 7)
    expect(within(aside).getByText("2h 45m left.")).toBeTruthy() // of 4 hours of yours: no "about"
    expect(within(aside).getByRole("button", { name: /Resume/ })).toBeTruthy()
    const slider = within(aside).getByRole("slider", { name: "How much is done" })
    slider.focus()
    await user.keyboard("{ArrowLeft}")
    const moved = await waitForSent("progress")
    expect(moved.body).toEqual({ id: item.id, share: 0.25 })
    await user.keyboard("{ArrowRight}")
    expect((await waitForSent("progress")).body).toMatchObject({ id: item.id })
    await user.keyboard("{Home}")
    expect((await waitForSent("progress")).body).toEqual({ id: item.id, share: 0 })
    await user.keyboard("x") // not a key it takes
    await friday.c("edit", { id: item.id, duration_min: task.duration_min }) // its own length again
  })

  it("says how much is done with a click along the bar", async () => {
    // a task of its own, open whatever day the sample was lived to
    await friday.c("add", { title: "Bar reading", preset: "Reading", duration_min: 120 })
    const { user, aside, item } = await detailOf("Bar reading")
    const slider = within(aside).getByRole("slider", { name: "How much is done" })
    // happy-dom lays nothing out: the bar is given a width, as a browser would.
    slider.getBoundingClientRect = () => ({ left: 100, width: 200, top: 0, height: 10, right: 300, bottom: 10, x: 100, y: 0, toJSON: () => ({}) })
    await user.pointer({ keys: "[MouseLeft]", target: slider, coords: { clientX: 150 } })
    expect((await waitForSent("progress")).body).toEqual({ id: item.id, share: 0.25 })
  })

  it("starts the task over from its detail", async () => {
    const task = await assignment(1)
    await friday.c("progress", { id: task.id, share: 0.5 })
    sent.length = 0 // that was the test's, not the page's
    const { user, aside, item } = await detailOf(task.title)
    await user.click(await within(aside).findByRole("button", { name: "Start over" }))
    expect((await waitForSent("progress")).body).toEqual({ id: item.id, share: 0 })
  })

  // 6 Dec: the bar waited for the item to be read again, and on a busy Mac Start over left it full over ten seconds
  it("shows Start over and the bar's keys at once, before the server answers", async () => {
    await friday.c("add", { title: "Bar at once", preset: "Reading", duration_min: 120 })
    const task = await itemNamed("Bar at once")
    await friday.c("progress", { id: task.id, share: 0.5 })
    const { user, aside } = await detailOf("Bar at once")
    const bar = () => within(aside).getByRole("slider", { name: "How much is done" }).getAttribute("aria-valuenow")
    await waitFor(() => expect(bar()).toBe("50"))
    const held = holdCommand("progress")
    try {
      await user.click(within(aside).getByRole("button", { name: "Start over" }))
      await waitForSent("progress")
      expect(bar()).toBe("0")
      expect(within(aside).getByText("2h to do")).toBeTruthy()
      within(aside).getByRole("slider", { name: "How much is done" }).focus()
      await user.keyboard("{End}")
      expect(bar()).toBe("100")
    } finally {
      held.release()
      held.restore()
    }
    await waitFor(async () => expect((await friday.q<{ item: Item }>("item", { id: String(task.id) })).item.remaining_min).toBe(0))
    expect(bar()).toBe("100")
  })

  it("logs time worked without the timer, and Cancel closes it", async () => {
    const { user, aside, item } = await detailOf((await assignment(2)).title)
    await user.click(within(aside).getByRole("button", { name: "Log time" }))
    let group = within(aside).getByRole("group", { name: "Time you worked" })
    await user.click(within(group).getByRole("button", { name: "Cancel" }))
    expect(within(aside).queryByRole("group", { name: "Time you worked" })).toBeNull()
    await user.click(within(aside).getByRole("button", { name: "Log time" }))
    group = within(aside).getByRole("group", { name: "Time you worked" })
    await user.click(within(group).getByRole("button", { name: "Day" }))
    await user.click(within(group).getByRole("option", { name: "Yesterday" }))
    expect(within(group).getByText("1h")).toBeTruthy()
    await user.click(within(group).getByRole("button", { name: "Log it" }))
    const sent = await waitForSent("log")
    expect(sent.body).toEqual({ id: item.id, start: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/), end: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/) })
    await waitFor(() => expect(within(aside).queryByRole("group", { name: "Time you worked" })).toBeNull())
  })

  it("logs the times typed, saved with Enter", async () => {
    const { user, aside, item } = await detailOf((await assignment(2)).title)
    await user.click(within(aside).getByRole("button", { name: "Log time" }))
    const group = within(aside).getByRole("group", { name: "Time you worked" })
    await user.clear(within(group).getByRole("textbox", { name: "Started" }))
    await user.keyboard("2pm")
    await user.tab()
    await user.clear(within(group).getByRole("textbox", { name: "Stopped" }))
    await user.keyboard("3:30pm{Enter}")
    const sent = await waitForSent("log")
    expect(sent.body).toEqual({ id: item.id, start: expect.stringMatching(/T14:00$/), end: expect.stringMatching(/T15:30$/) })
  })

  it("logs it once with Enter on Log it, and Enter on Cancel logs nothing", async () => {
    const { user, aside } = await detailOf((await assignment(3)).title)
    await user.click(within(aside).getByRole("button", { name: "Log time" }))
    let group = within(aside).getByRole("group", { name: "Time you worked" })
    within(group).getByRole("button", { name: "Cancel" }).focus()
    await user.keyboard("{Enter}")
    expect(within(aside).queryByRole("group", { name: "Time you worked" })).toBeNull()
    await user.click(within(aside).getByRole("button", { name: "Log time" }))
    group = within(aside).getByRole("group", { name: "Time you worked" })
    within(group).getByRole("button", { name: "Log it" }).focus()
    await user.keyboard("{Enter}")
    await waitForSent("log")
    await waitFor(() => expect(within(aside).queryByRole("group", { name: "Time you worked" })).toBeNull())
    expect(sent.filter((s) => s.name === "log")).toHaveLength(1)
  })

  it("starts the timer on it, then times another alongside", async () => {
    // two with nothing done yet (their detail says Start now, not Resume), neither what's on now
    await assignment(2)
    const now = await friday.q<{ current: { item_id: number } | null }>("now")
    const [a, b] = (await openAssignments()).filter((i) => i.id !== now.current?.item_id)
    for (const i of [a, b]) if (i.done_min) await friday.c("progress", { id: i.id, share: 0 })
    sent.length = 0 // those were the test's, not the page's
    const first = await detailOf(a.title)
    await first.user.click(within(first.aside).getByRole("button", { name: /Start now/ }))
    expect((await waitForSent("start")).body).toEqual({ id: first.item.id })
    await waitFor(() => expect(within(first.aside).queryByRole("button", { name: /Start now/ })).toBeNull(), { timeout: 5000 })
    first.unmount()
    const second = await detailOf(b.title)
    // 24 Nov, a user: "Start now" here stopped what was timed with no word; now it's a Switch that says so, as the
    // plan's block is, with Alongside beside it
    const switching = await within(second.aside).findByRole("button", { name: /^Switch/ }, { timeout: 5000 })
    expect(switching.getAttribute("title")).toMatch(/^Times this instead: .+ stops$/)
    expect(within(second.aside).queryByRole("button", { name: /Start now/ })).toBeNull()
    await second.user.click(within(second.aside).getByRole("button", { name: /^Alongside/ }))
    expect((await waitForSent("start")).body).toEqual({ id: second.item.id, alongside: true })
    await friday.c("stop", {})
  })

  it("marks it done and opens it again", async () => {
    const { user, aside, item } = await detailOf((await assignment(0)).title)
    await user.click(within(aside).getByRole("button", { name: "Mark done" }))
    expect((await waitForSent("done")).body).toEqual({ id: item.id })
    await user.click(await within(aside).findByRole("button", { name: "Open again" }, { timeout: 5000 }))
    expect((await waitForSent("reopen")).body).toEqual({ id: item.id })
  })

  it("shows a planned session on the plan", async () => {
    const { user, aside } = await detailOf(await plannedAssignment())
    await user.click(await within(aside).findByRole("button", { name: "See on plan" }, { timeout: 10_000 }))
    await waitFor(() => expect(window.location.hash).toBe("#/"))
  })

  it("opens a session's own day on the plan from its line", async () => {
    const { user, aside } = await detailOf(await plannedAssignment())
    const line = /Planned · Friday decides|Pinned|Locked|Tentative/
    const session = await waitFor(
      () => {
        const found = within(aside).getAllByRole("button").find((b) => line.test(b.textContent ?? ""))
        if (!found) throw new Error("no session line yet")
        return found
      },
      { timeout: 10_000 },
    )
    expect(session).toBeTruthy()
    await user.click(session as HTMLElement)
    await waitFor(() => expect(window.location.hash).toBe("#/"))
  })

  it("deletes a task that doesn't repeat at once", async () => {
    const { user, aside, item } = await detailOf((await assignment(0)).title)
    await user.click(within(aside).getByRole("button", { name: "Delete" }))
    expect((await waitForSent("drop")).body).toEqual({ id: item.id })
    await waitFor(() => expect(screen.queryByText("Planned sessions")).toBeNull())
  })

  it("asks of a repeating task whether to delete this one or this one and every one after it", async () => {
    const one = await detailOf("Laundry")
    expect(await within(one.aside).findByRole("button", { name: /^Days between Laundry/ }, { timeout: 5000 })).toBeTruthy()
    await one.user.click(within(one.aside).getByRole("button", { name: "Delete" }))
    await one.user.click(within(one.aside).getByRole("button", { name: "Just this one" }))
    expect((await waitForSent("drop")).body).toEqual({ id: one.item.id })
    one.unmount()
    const all = await detailOf("gym")
    await all.user.click(within(all.aside).getByRole("button", { name: "Delete" }))
    await all.user.click(within(all.aside).getByRole("button", { name: "From this one on" }))
    expect((await waitForSent("series_delete")).body).toEqual({ id: all.item.series_id, from_id: all.item.id }) // 1 Dec
  })

  it("keeps a repeating task's times apart", async () => {
    const { user, aside } = await detailOf("Laundry")
    const menu = await within(aside).findByRole("button", { name: "Days between Laundry" }, { timeout: 5000 })
    await user.click(menu)
    const options = within(aside).getAllByRole("option")
    await user.click(options.find((o) => /at least/.test(o.textContent ?? "")) as HTMLElement)
    expect((await waitForSent("series_spacing")).body).toMatchObject({ days: expect.any(Number) })
  })

  // 24 Dec, the user's answer: whether a change goes for this one or every later one was asked nowhere
  it("changes one time of a repeat at once, and From this one on changes the later ones; Undo takes them back", async () => {
    const { user, aside, item } = await detailOf("Laundry")
    const laundry = async () => (await items()).filter((i) => i.series_id === item.series_id && i.status === "todo").sort((a, b) => (a.occurrence_date ?? "").localeCompare(b.occurrence_date ?? ""))
    const firm = async () => (await laundry()).map((i) => i.firmness)
    const before = await firm()
    const [to, name] = item.firmness === "hard" ? (["soft", "Soft"] as const) : (["hard", "Hard"] as const)
    await user.click(await within(aside).findByRole("button", { name }))
    const row = () => within(aside.querySelector('[data-how-far="firmness"]') as HTMLElement)
    expect(row().getByRole("status").textContent).toMatch(/^Laundry, /)
    expect(row().getByRole("button", { name: "Just this one" }).getAttribute("aria-pressed")).toBe("true")
    const at = (await laundry()).findIndex((i) => i.id === item.id)
    const with_ = (n: (i: number) => boolean) => before.map((f, i) => (n(i) ? to : f))
    await waitFor(async () => expect(await firm()).toEqual(with_((i) => i === at)))
    await user.click(row().getByRole("button", { name: "From this one on" }))
    expect(row().getByRole("status").textContent).toMatch(/^Every Laundry from /)
    await waitFor(async () => expect(await firm()).toEqual(with_((i) => i >= at)))
    await user.click(row().getByRole("button", { name: "Just this one" }))
    await waitFor(async () => expect(await firm()).toEqual(with_((i) => i === at)))
    expect(row().getByRole("status").textContent).toMatch(/^Laundry, /)
  })
})

// 27 Nov, a user's notes ("Friday Notes-3", reported in 0.6.4 too): a step with no due of its own read "Mon 14 Dec
// 23:59, with its project" on its Due button and "No due date yet." in the picker under it, "No due date" picked.
describe("a step's due when it has none of its own", () => {
  async function project(stepDue: string | null) {
    const due = `${ymd(17)}T23:59`
    const made = (await friday.c<{ result: { item: Item } }>("add", { title: `Essay ${++spares}`, preset: "Project", due, duration_min: 60 })).result.item
    const step = (await friday.c<{ result: { item: Item } }>("add", { title: `Final Draft ${spares}`, parent_id: made.id, duration_min: 120, ...(stepDue ? { due: stepDue } : {}) })).result.item
    return { due, step }
  }

  it("is its project's in the picker too, and the empty choice keeps it so", async () => {
    const { step } = await project(null)
    const { user, aside } = await detailOf(step.title)
    await user.click(await within(aside).findByRole("button", { name: /with its project/ })) // once its project is read
    expect(within(aside).queryByText("No due date yet.")).toBeNull()
    expect(within(aside).getByText(/, with its project\. A date here gives it its own\.$/)).toBeTruthy()
    const keep = within(aside).getByRole("button", { name: "With its project" })
    expect(keep.getAttribute("aria-pressed") ?? keep.className).toMatch(/true|on/)
    expect(within(aside).queryByRole("button", { name: "No due date" })).toBeNull()
  })

  it("is its own once it has one, with No due date to take it off", async () => {
    const { step } = await project(`${ymd(5)}T17:00`)
    // a session of it has a button too, with its times: one at 5pm, or till 5:45pm, isn't the due's (28 Dec)
    await friday.c("pin", { id: step.id, start: `${ymd(2)}T17:00`, end: `${ymd(2)}T19:00`, kind: "locked" })
    await friday.planned()
    const { user, aside } = await detailOf(step.title)
    await within(aside).findByRole("button", { name: /5pm–/ })
    await user.click(within(aside).getByRole("button", { name: /^[^–]*\b5pm$/ }))
    expect(within(aside).queryByText(/with its project\. A date/)).toBeNull()
    expect(within(aside).getByRole("button", { name: "No due date" })).toBeTruthy()
  })

  it("says No due date yet for a to-do outside any project", async () => {
    const own = (await friday.c<{ result: { item: Item } }>("add", { title: `Loose ${++spares}`, duration_min: 30 })).result.item
    const { user, aside } = await detailOf(own.title)
    await user.click(within(aside).getByRole("button", { name: /No due date/ }))
    expect(within(aside).getByText("No due date yet.")).toBeTruthy()
    expect(within(aside).queryByRole("button", { name: "With its project" })).toBeNull()
  })
})
