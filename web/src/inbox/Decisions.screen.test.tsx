// The Inbox's questions over Alex's sample: planned time Friday can't account for, what only you can decide (late
// work, what Friday learned against a rule), sleep taps you missed, and Friday's own questions (a new weighing of the
// rules, which of two days, your meals and your sleep). Each answered sends its command and leaves the list.
import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, holdCommand, openFriday, waitForSent } from "@/test/friday"
import { inboxRows } from "@/test/inboxRows"

type Decision = { key: string; kind: string; title: string; items?: { item_id: number; waiting?: { id: number; title: string; why?: string }[] }[] }
const decisions = async () => ((await friday.q("status")) as { decisions: Decision[] }).decisions
const day = (offset: number) => {
  const d = new Date(Date.now() + offset * 86_400_000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

const rows = inboxRows
const row = (text: string | RegExp) => {
  const found = rows().find((r) => (typeof text === "string" ? r.textContent?.includes(text) : text.test(r.textContent ?? "")))
  if (!found) throw new Error(`no message says ${text}; the list: ${rows().map((r) => r.textContent).join(" | ")}`)
  return found
}
const findRow = (text: string | RegExp, timeout = 10_000) => waitFor(() => row(text), { timeout })
const gone = (text: string | RegExp) => waitFor(() => expect(rows().some((r) => (typeof text === "string" ? r.textContent?.includes(text) : text.test(r.textContent ?? "")))).toBe(false))


/** The Inbox, reached from the sidebar once Friday's status is in, the way a user comes to it. */
async function openInbox() {
  const view = await openFriday("/")
  await waitFor(() => expect(view.client.getQueryData(["status"])).toBeTruthy(), { timeout: 20_000 })
  const link = screen.queryAllByRole("link", { name: /^Inbox/ })[0]
  if (link) await view.user.click(link)
  else window.location.hash = "#/inbox" // a narrow window keeps the sidebar folded away
  await screen.findByRole("list", { name: "Waiting for you" })
  return view
}

describe("planned time Friday can't account for", () => {
  it("asks how much of a task's planned time you did, and saves some of it", async () => {
    const { user } = await openInbox()
    // only while a planned block has gone by unanswered: early in the day there may be none (as the others here)
    if (!rows().some((r) => /did you do it\?/.test(r.textContent ?? ""))) return
    await user.click(await findRow(/did you do it\?/))
    expect(await screen.findByText(/No timer ran and it isn't checked off/)).toBeTruthy()
    expect(screen.getByRole("button", { name: /^All of it \(/ })).toBeTruthy()
    expect(screen.getByRole("button", { name: /^Finished it/ })).toBeTruthy()
    await user.click(screen.getByRole("button", { name: /^Some/ }))
    expect(screen.getByText("How much did you do?")).toBeTruthy()
    // the minutes done sit between Less and More, starting from half
    const shown = () => screen.getByRole("button", { name: "Less" }).nextElementSibling?.textContent
    const half = shown()
    await user.click(screen.getByRole("button", { name: "Less" }))
    expect(shown()).not.toBe(half)
    await user.click(screen.getByRole("button", { name: "More" }))
    expect(shown()).toBe(half)
    // Back, and the four answers again; 2 is Some from the keyboard
    await user.click(screen.getByRole("button", { name: "Back" }))
    expect(screen.getByRole("button", { name: /^None/ })).toBeTruthy()
    await user.keyboard("2")
    expect(await screen.findByText("How much did you do?")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Save" }))
    const sent = await waitForSent("review_task")
    expect(sent.body).toMatchObject({ status: "partial", minutes: expect.any(Number) })
    const { date, item_id } = sent.body as { date: string; item_id: number }
    type Gap = { item_id: number; answer: unknown; done_min: number | null }
    await waitFor(async () => {
      const gap = ((await friday.q("review", { date })) as { gaps: Gap[] }).gaps.find((g) => g.item_id === item_id)
      expect(gap?.answer ?? gap?.done_min ?? "no longer asked").toBeTruthy()
    })

  })

  it("answers a gap with a button or its number", async () => {
    const { user } = await openInbox()
    const waiting = await waitFor(() => rows().filter((r) => r.textContent?.includes("did you do it?")))
    if (!waiting.length) return // every gap of today and yesterday is answered: nothing more to ask at this hour
    await user.click(waiting[0])
    await screen.findByRole("button", { name: /^None/ })
    await user.keyboard("3")
    expect((await waitForSent("review_task")).body).toMatchObject({ status: "not_done" })
    if (waiting.length < 2) return
    await screen.findByRole("button", { name: /^All of it/ })
    await user.click(screen.getByRole("button", { name: /^All of it/ }))
    expect((await waitForSent("review_task")).body).toMatchObject({ status: "done" })
  })
})

// The report is late by itself or beside what the plan leaves late with it (25 Dec: the sample's homework due Friday, with
// the new planner): one message, which names it either way.
const REPORT = /Huge report will be late|things will be late.*Huge report/

describe("what only you can decide", () => {
  it("says what will be late, and offers what can be done", { timeout: 90_000 }, async () => {
    await friday.c("add", { title: "Huge report", preset: "Assignment", duration_min: 1500, due: `${day(1)}T09:00` })
    await waitFor(async () => expect((await decisions()).some((d) => d.kind === "late")).toBe(true), { timeout: 60_000, interval: 500 })
    const { user } = await openInbox()
    const late = await findRow(REPORT)
    expect(late.textContent).toContain("Decide")
    // what only you can decide comes first
    expect(rows()[0]).toBe(late)
    await user.click(late)
    expect(await screen.findByText(/To decide · Will be late/)).toBeTruthy()
    expect(screen.getByText(/Friday can make room/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "See options" }))
    expect(await screen.findByRole("dialog")).toBeTruthy()
  })

  it("leaves late work late", async () => {
    const { user } = await openInbox()
    const asked = (await decisions()).find((d) => d.kind === "late")?.items?.map((i) => i.item_id)
    expect(asked?.length).toBeGreaterThan(0)
    await user.click(await findRow(REPORT))
    await user.click(await screen.findByRole("button", { name: "Leave it late" }))
    const sent = await waitForSent("late_accept")
    expect((sent.body as { item_ids: number[] }).item_ids).toEqual(asked) // each it names, no other
    await gone(REPORT)
    await waitFor(async () => expect((await decisions()).some((d) => d.kind === "late")).toBe(false))
  })

  it("opens a late task from its decision", { timeout: 90_000 }, async () => {
    const made = await friday.c<{ result: { item: { id: number } } }>("add", { title: "Another huge report", preset: "Assignment", duration_min: 1800, due: `${day(1)}T10:00` })
    const { id } = made.result.item // its own lateness, whatever else is late already
    await waitFor(async () => expect((await decisions()).some((d) => d.kind === "late" && d.items?.some((i) => i.item_id === id))).toBe(true), { timeout: 60_000, interval: 500 })
    const { user } = await openInbox()
    await user.click(await findRow(/will be late/))
    const inIt = () => screen.queryAllByRole("button", { name: /Another huge report/ }).find((b) => !rows().includes(b)) // its row may name it too
    await waitFor(() => expect(inIt()).toBeTruthy())
    await user.click(inIt() as HTMLElement)
    await waitFor(() => expect(window.location.hash).toMatch(/\/todo\?item=\d+/))
  })
})

// 19 Nov, a user's notes: "'no room before it's due' - other tasks in the project are dependent on it"; your answer:
// "keep them waiting, both ask in inbox and also say why", asked as late work is
describe("steps waiting for one that has no room", () => {
  it("names them under it, and lets them go on without it", { timeout: 90_000 }, async () => {
    type Made = { result: { item: { id: number } } }
    const made = (await friday.c<Made>("add", { title: "Thesis", preset: "Project", due: `${day(10)}T17:00` })).result
    const add = async (title: string, minutes: number, more: Record<string, unknown> = {}) =>
      (await friday.c<Made>("add", { title, preset: "Assignment", duration_min: minutes, parent_id: made.item.id, ...more })).result.item.id
    await add("Gather sources", 60)
    // pointless once late, two hours due in 20 minutes: no room before its due, so never planned, never late. Not a due
    // already gone (21 Nov): such work is archived within a minute (server/jobs.py), and the test failed when it was
    const soon = new Date(Date.now() + 20 * 60_000)
    const due = `${day(0)}T${String(soon.getHours()).padStart(2, "0")}:${String(soon.getMinutes()).padStart(2, "0")}`
    const cram = await add("Cram the whole thing", 120, { due, expires: true })
    await friday.c("step_any_time", { id: cram, any_time: true })
    const write = await add("Write it up", 120)
    // planned now, as Replan does, rather than waiting on the replan its changes asked for: under the whole suite's
    // load that one's search took 8-12 s against 1 s alone, and now and then past the 60 s this waited (20 Nov)
    await friday.c("replan")
    await waitFor(async () => {
      const late = (await decisions()).find((d) => d.kind === "late")
      expect(late?.items?.find((i) => i.item_id === cram)?.waiting?.map((w) => w.title)).toEqual(["Write it up"])
    }, { timeout: 10_000, interval: 500 })
    const { user } = await openInbox()
    await user.click(await findRow(/will be late/))
    expect(await screen.findByText("Write it up waits for it: it has no room before its due, so it isn't planned.")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Drop Cram the whole thing" })).toBeTruthy()
    // at once, before Friday answers (20 Dec, goal 3: "every action shows at once")
    const held = holdCommand("go_on_without")
    try {
      await user.click(screen.getByRole("button", { name: "Let it go on without it" }))
      await waitFor(() => expect(screen.queryByText(/^Write it up waits for it/)).toBeNull(), { timeout: 1500 })
    } finally {
      held.release()
      held.restore()
    }
    // said of the one they wait for, so each of several goes (23 Dec, the audit: only the first did)
    expect((await waitForSent("go_on_without")).body).toEqual({ id: cram })
    await waitFor(async () => {
      const [project] = (await friday.q<{ item: { id: number }; waits: Record<string, number[]> }[]>("projects")).filter((p) => p.item.id === made.item.id)
      expect(project.waits[write]).toEqual([])
    })
    await friday.c("drop", { id: made.item.id })
  })

  // 4 Dec, the user's screenshot: long-term readings with no due were said as "wait for it" under exam prep, with "Let
  // them go on without it" (a project step's button, refused for them): "those are long term things with no due date.
  // why do they have anything to do with a project"; "this is very poorly worded"
  it("says long-term work waits because of Short term before long term, not as its steps", { timeout: 90_000 }, async () => {
    type Made = { result: { item: { id: number } } }
    await friday.c("settings_set", { key: "short_term_first", value: true })
    const soon = new Date(Date.now() + 20 * 60_000)
    const due = `${day(0)}T${String(soon.getHours()).padStart(2, "0")}:${String(soon.getMinutes()).padStart(2, "0")}`
    const prep = (await friday.c<Made>("add", { title: "Prep: Optiver", preset: "Exam prep", duration_min: 120, due, expires: true, firmness: "hard" })).result.item.id
    const read = (await friday.c<Made>("add", { title: "Read the deep learning book", preset: "Reading", duration_min: 60, long_term: true })).result.item.id
    await friday.c("replan")
    // it waits behind this week's short-term work with no room: the prep, or the sample's own
    await waitFor(async () => {
      const late = (await decisions()).find((d) => d.kind === "late")
      expect(late?.items?.flatMap((i) => i.waiting ?? []).find((w) => w.id === read)?.why).toBe("short_term")
    }, { timeout: 10_000, interval: 500 })
    const { user } = await openInbox()
    await user.click(await findRow(/will be late|isn't planned/))
    expect(await screen.findByText(/^Your long-term work \(.+\) waits until this week’s short-term work is done, as “Short term before long term” says\./)).toBeTruthy()
    expect(screen.queryByText(/Read the deep learning book.* waits? for it: it has no room/)).toBeNull()
    await user.click(screen.getAllByRole("button", { name: "Change it in Settings" })[0])
    await waitFor(() => expect(window.location.hash).toBe("#/settings/tags"))
    await friday.c("settings_set", { key: "short_term_first", value: false })
    await friday.c("drop", { id: prep })
  })

  // 1 Dec, the user: "scheduling issues when stuff is late ... subparts of a project depending on certain other ones
  // but those subparts themselves were late"; your choice, "Ask in the Inbox". Soft work isn't late work, so a soft
  // step with no room was never asked about, and the step waiting for it was left out of the question too
  it("asks about a soft step with no room, not planned, with the step it holds up", { timeout: 90_000 }, async () => {
    type Made = { result: { item: { id: number } } }
    const made = (await friday.c<Made>("add", { title: "Portfolio", preset: "Project", due: `${day(10)}T17:00` })).result
    const add = async (title: string, minutes: number, more: Record<string, unknown> = {}) =>
      (await friday.c<Made>("add", { title, preset: "Assignment", duration_min: minutes, parent_id: made.item.id, ...more })).result.item.id
    const soon = new Date(Date.now() + 20 * 60_000)
    const due = `${day(0)}T${String(soon.getHours()).padStart(2, "0")}:${String(soon.getMinutes()).padStart(2, "0")}`
    const reflect = await add("Reflection", 120, { due, expires: true, firmness: "soft" })
    await add("Final cut", 120)
    await friday.c("replan")
    await waitFor(async () => {
      const late = (await decisions()).find((d) => d.kind === "late")
      expect(late?.items?.find((i) => i.item_id === reflect)?.waiting?.map((w) => w.title)).toEqual(["Final cut"])
    }, { timeout: 10_000, interval: 500 })
    const { user } = await openInbox()
    await user.click(await findRow(/Reflection isn't planned|things will be late/))
    expect(await screen.findByText("Final cut waits for it: it has no room before its due, so it isn't planned.")).toBeTruthy()
    expect(screen.getByRole("button", { name: /^Reflection/ }).textContent).toMatch(/not planned$/)
    await user.click(screen.getByRole("button", { name: "Leave it late" }))
    const sent = await waitForSent("late_accept")
    expect((sent.body as { item_ids: number[] }).item_ids).toContain(reflect)
    await friday.c("drop", { id: made.item.id })
  })
})

describe("sleep and what Friday learned from it", () => {
  it("asks whether to follow what Friday learned when it disagrees with a rule", { timeout: 60_000 }, async () => {
    await friday.c("settings_set", { key: "sleep_tracking", value: { on: true, min_nights: 4, morning_hours: 4 } })
    for (let n = 1; n <= 6; n++) {
      await friday.c("sleep_mark", { kind: "done", at: `${day(-n - 1)}T22:30` })
      await friday.c("sleep_mark", { kind: "bed", at: `${day(-n)}T01:30` })
      await friday.c("sleep_mark", { kind: "up", at: `${day(-n)}T09:45` })
      await friday.c("sleep_mark", { kind: "ready", at: `${day(-n)}T10:30` })
    }
    await waitFor(async () => expect((await decisions()).some((d) => d.kind === "learned")).toBe(true), { timeout: 30_000, interval: 500 })
    const { user } = await openInbox()
    await user.click(await findRow(/Wind down before bed/))
    expect(await screen.findByText(/What Friday learned, against a rule of yours/)).toBeTruthy()
    expect(screen.getByText("Friday would update the rule.")).toBeTruthy()
    expect(screen.getByText("Nothing waits on your answer: the plan goes on meanwhile.")).toBeTruthy()
    const options = screen.getAllByRole("button").filter((b) => /^Start winding down|^Keep /.test(b.textContent ?? ""))
    expect(options).toHaveLength(2)
    await user.click(options[0])
    expect((await waitForSent("conflict_resolve")).body).toEqual({ key: "wind_down", option: "rule" })
  })

  it("asks about a meal you skip once, weekdays and weekends together, with where it comes from", { timeout: 60_000 }, async () => {
    // 23 Nov, a user's screenshot: breakfast asked twice (weekdays, then weekends) about a rule they didn't recognize;
    // "include evidence (like in emails) of the two rules that conflict and when"
    await friday.c("settings_set", { key: "meal_tracking", value: { on: true } })
    await friday.c("rule_add", { text: "Meals are never skipped for work", strength: "Always" })
    for (let n = 1; n <= 14; n++) await friday.c("meal_skip", { kind: "breakfast", date: day(-n) })
    await waitFor(async () => expect((await decisions()).some((d) => d.title.startsWith("You skip breakfast"))).toBe(true), { timeout: 30_000, interval: 500 })
    expect((await decisions()).filter((d) => d.title.startsWith("You skip breakfast"))).toHaveLength(1)
    const { user } = await openInbox()
    await user.click(await findRow("You skip breakfast on most days, but your rule says it's never skipped"))
    const lines = (await screen.findAllByText("Your rule")).map((el) => el.closest("[data-evidence]") as HTMLElement).filter(Boolean)
    const box = lines[lines.length - 1]
    expect(within(box).getByText(/^“Meals are never skipped for work”, which you added on /)).toBeTruthy()
    expect(within(box).getByText("What Friday saw")).toBeTruthy()
    expect(within(box).getByText(/^Breakfast skipped on \d+ of \d+ weekdays and \d+ of \d+ weekend days, /)).toBeTruthy()
  })

  it("asks to use your real bedtimes and wake times", async () => {
    const { user } = await openInbox()
    await user.click(await findRow("Your real times differ from your schedule"))
    expect((await screen.findAllByText(/to bed around 1:30am/)).length).toBeGreaterThan(1)
    await user.click(screen.getByRole("button", { name: "Use these times" }))
    const sent = await waitForSent("settings_set")
    expect(sent.body).toMatchObject({ key: "sleep", value: { mon: { bedtime: "01:30", wake: "09:45" } } })
    await gone("Your real times differ from your schedule")
  })

  it("asks for a sleep tap you missed, starting from your usual time", async () => {
    const { user } = await openInbox()
    const missed = await waitFor(() => rows().filter((r) => r.textContent?.includes("A sleep tap you missed")))
    if (!missed.length) return // every tap of today and yesterday is in: nothing to ask at this hour
    await user.click(missed[0])
    expect(await screen.findByText(/Friday learns your real bedtime, wake time and routines from these/)).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Add it" }))
    const sent = await waitForSent("sleep_mark")
    expect(sent.body).toMatchObject({ kind: expect.any(String), at: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/) })
    if (missed.length < 2) return
    await screen.findByRole("button", { name: "I don't remember" })
    await user.click(screen.getByRole("button", { name: "I don't remember" }))
    expect((await waitForSent("sleep_skip")).body).toMatchObject({ kind: expect.any(String), date: expect.any(String) })
  })
})

describe("Friday's questions", () => {
  it("shows a new weighing of the rules, each rule on its line, and approves it", async () => {
    const { user, client } = await openInbox()
    // Which rules move, and which way, depends on the days the sample's three weeks compared: some runs move only one
    // way (17 Nov: chunk cost alone, counting more). A rule the weighing leaves alone is told to the page as moving the
    // other way too, so both sides show; what's approved is still the server's own version.
    type Change = { rule: string; from: number; to: number }
    type Learning = { suggested: { version: number; changes: Change[] } | null }
    await waitFor(() => expect(client.getQueryData<Learning>(["learning"])?.suggested).toBeTruthy(), { timeout: 10_000 })
    await waitFor(() => expect(client.isFetching()).toBe(0))
    const rules = await friday.q<{ name: string; sentence: string }[]>("rules")
    const server = (client.getQueryData<Learning>(["learning"])?.suggested as NonNullable<Learning["suggested"]>).changes
    const spare = rules.filter((r) => !server.some((c) => c.rule === r.name))
    const changes = [...server]
    if (!changes.some((c) => c.to > c.from)) changes.push({ rule: spare[0].name, from: 1, to: 1.4 })
    if (!changes.some((c) => c.to < c.from)) changes.push({ rule: spare[1].name, from: 1, to: 0.7 })
    client.setQueryData<Learning>(["learning"], (was) => was && { ...was, suggested: was.suggested && { ...was.suggested, changes } })
    await user.click(await findRow("Weigh your rules the way you plan"))
    const more = changes.filter((c) => c.to > c.from).length
    const less = changes.filter((c) => c.to < c.from).length
    expect(await screen.findByText(`Counts more · ${more}`)).toBeTruthy()
    expect(screen.getByText(`Counts less · ${less}`)).toBeTruthy()
    // each rule on its line, in its own words (the biggest four of each side show before "Show all")
    const said = (rule: string) => rules.find((r) => r.name === rule)?.sentence ?? rule.replace(/^you:/, "").replaceAll(/[-_]/g, " ")
    if (more <= 4 && less <= 4) for (const c of changes) expect(screen.getByText(said(c.rule))).toBeTruthy()
    // which rules move depends on the days the sample was lived to: each says from how many days
    expect(screen.getAllByText(/days? you compared/).length).toBeGreaterThan(1)
    await user.click(screen.getByRole("button", { name: "Approve" }))
    expect((await waitForSent("learn_apply")).body).toEqual({ version: expect.any(Number) })
    await gone("Weigh your rules the way you plan")
  })

  /** Answered: the next day asked about is up, if there is one (23 Dec, the audit: it stayed hidden until you left the
   * Inbox, and these waited for no question at all). */
  const answeredDay = async (id: number) => {
    const left = await waitFor(async () => {
      const { comparisons } = await friday.q<{ comparisons: { id: number }[] }>("questions")
      expect(comparisons.some((c) => c.id === id)).toBe(false)
      return comparisons.length
    })
    await waitFor(() => expect(rows().filter((r) => r.textContent?.includes("Which version of the day looks better?"))).toHaveLength(Math.min(1, left)))
  }

  it("asks which of two versions of a day looks better, and skips it", async () => {
    const { user } = await openInbox()
    await user.click(await findRow("Which version of the day looks better?"))
    expect(await screen.findByText("Version A")).toBeTruthy()
    expect(screen.getByText("Version B")).toBeTruthy()
    expect(screen.getByText("Work, in its area's color")).toBeTruthy()
    expect(screen.getAllByText(/moved$/)).toHaveLength(2)
    // each piece says where it is, and whether the other version has it elsewhere
    expect(document.querySelector('[title*=", fixed"]')).toBeTruthy()
    // the same in both, or where it is in the other (which the sample's two versions have depends on its plan)
    expect([...document.querySelectorAll("[title]")].some((e) => /the same in both|in the other version\)$/.test(e.getAttribute("title") ?? ""))).toBe(true)
    await user.click(screen.getByRole("button", { name: "Skip" }))
    const skipped = (await waitForSent("compare_answer")).body as { id: number }
    expect(skipped).toMatchObject({ answer: "skip" })
    await answeredDay(skipped.id)
  })

  it("picks the version of a day you'd rather have", async () => {
    const { user } = await openInbox()
    await findRow("Weigh your rules the way you plan").catch(() => null)
    const compare = rows().find((r) => r.textContent?.includes("Which version of the day looks better?"))
    if (!compare) return // Friday had one day to ask about, answered above
    await user.click(compare)
    await user.click(await screen.findByRole("button", { name: "Pick B" }))
    const picked = (await waitForSent("compare_answer")).body as { id: number }
    expect(picked).toMatchObject({ answer: "b" })
    await answeredDay(picked.id)
  })

  it("asks about your meals: a length, a time, and one you skip", { timeout: 60_000 }, async () => {
    await friday.c("settings_set", { key: "meal_tracking", value: { on: true, min_days: 4 } })
    for (let n = 1; n <= 6; n++) {
      await friday.c("meal_log", { kind: "lunch", start: `${day(-n)}T13:30`, end: `${day(-n)}T14:30` })
      await friday.c("meal_log", { kind: "breakfast", start: `${day(-n)}T10:00`, end: `${day(-n)}T10:20` })
      await friday.c("meal_skip", { kind: "dinner", date: day(-n) })
    }
    const { user } = await openInbox()
    await user.click(await findRow("Lunch takes you about 1h"))
    expect((await screen.findAllByText(/Friday plans 45m/)).length).toBeGreaterThan(1)
    await user.click(screen.getByRole("button", { name: /^Plan 1h/ }))
    expect((await waitForSent("meal_use_length")).body).toEqual({ kind: "lunch" })
    await gone("Lunch takes you about 1h")
    await user.click(await findRow("You usually have breakfast around 10am"))
    await user.click(await screen.findByRole("button", { name: /^Plan \d/ }))
    expect((await waitForSent("meal_use_time")).body).toEqual({ kind: "breakfast" })
    await user.click(await findRow("You usually skip dinner"))
    await user.click(await screen.findByRole("button", { name: "Stop planning it" }))
    expect((await waitForSent("meal_plan")).body).toEqual({ kind: "dinner", plan: false })
  })

  it("sets a question aside with Not now, until Friday has more to go on", async () => {
    const { user } = await openInbox()
    await user.click(await findRow("You usually have lunch around"))
    await user.click(await screen.findByRole("button", { name: "Not now" }))
    const sent = await waitForSent("ask_later")
    expect(sent.body).toMatchObject({ key: "meal-time:lunch", evidence: "13:30" })
    await gone("You usually have lunch around")
    await waitFor(async () => expect(((await friday.q("asks_later")) as { later: Record<string, string> }).later["meal-time:lunch"]).toBe("13:30"))
  })
})

describe("the count of what waits", () => {
  // 19 Nov: the plan's tray became the Breaks button ("instead of the yellow inbox in the top right corner can we
  // make that a 'breaks' clickable square"); the count stays beside the sidebar's Inbox and in the window's title
  it("shows beside the sidebar's Inbox and in the window's title, not as a tray on the plan", async () => {
    const { user } = await openFriday("/")
    const sidebar = within((await screen.findAllByRole("complementary"))[0])
    const inbox = sidebar.getByRole("link", { name: /^Inbox/ })
    await waitFor(() => {
      const n = inbox.textContent?.match(/\d+/)?.[0] // as more comes in, both follow: the same count
      expect(n).toBeTruthy()
      expect(document.title.startsWith(`(${n})`)).toBe(true)
    }, { timeout: 15_000 })
    expect(screen.queryByRole("button", { name: /waiting in your Inbox$/ })).toBeNull()
    await user.click(inbox)
    expect(await screen.findByRole("list", { name: "Waiting for you" })).toBeTruthy()
  })
})
