// @vitest-environment happy-dom
// The Projects & exams page with no server (24 Dec, the audit): why a project is behind, an exam's popup read as New
// exam reads and keeping what was typed, choices Friday would refuse not offered, your own week, and a narrow window.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { never, onePage, refused } from "@/test/onePage"
import { flagAt, FLAG_CLEAR } from "./Deadlines"
import { Finished } from "./Finished"
import { ProjectsV2Page } from "./ProjectsV2Page"

const TODAY = "2026-12-23" // a Wednesday
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 23, 15, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  window.localStorage.clear()
  window.innerWidth = 1440
})

type Project = Schemas["ProjectOut"]
type Exam = Schemas["ExamOut"]
type Ongoing = Schemas["OngoingOut"]
type Answers = NonNullable<Parameters<typeof onePage>[2]>

const item = (id: number, title: string, more: Partial<Item> = {}) =>
  ({ id, title, status: "todo", when: "window", preset: "Project", area: null, amount: "fixed", duration_min: 60, remaining_min: 60, done_min: 0, due: null, start: null, end: null, firmness: "soft", long_term: false, series_id: null, parent_id: null, tags: [], ...more }) as unknown as Item
const step = (id: number, title: string, more: Partial<Item> = {}) => item(id, title, { parent_id: 1, preset: "Assignment", ...more })
const project = (more: Partial<Project> = {}, own: Partial<Item> = {}): Project =>
  ({ item: item(1, "Kiln", { due: "2026-12-28T23:00", ...own }), children: [step(2, "Draft"), step(3, "Revise")], done_min: 0, remaining_min: 120, planned_finish: null, status: "on_track", step_finish: {}, step_note: {}, waits: {}, waits_for: {}, any_time: [], ...more }) as Project
const exam = (more: Partial<Exam> = {}, prep: Item[] = []): Exam =>
  ({ item: item(9, "CHEM final", { preset: "Exam", event_kind: "exam", start: "2026-12-30T09:00", end: "2026-12-30T11:00" }), prep: prep.map((i) => ({ item: i, planned_finish: null })), done_min: 0, remaining_min: 0, planned_finish: null, status: "no_prep", focus_from: null, focus_days: null, focus_own: false, rule_days: null, unfit_min: 0, unplanned_min: 0, cut_share: null, cut_from_min: 0, cut_to_min: 0, ...more }) as Exam
const week = { start: "2026-12-21T04:00", end: "2026-12-28T04:00", target_min: 180, carried_min: 0, done_min: 60, planned_min: 60, item_id: 70 }
const ongoing = (more: Partial<Ongoing> = {}): Ongoing =>
  ({ id: 7, title: "Guitar", area: null, active: true, hours_per_week: 3, carry: 0.5, week, past: [], touched: [], rhythm_days: null, priority: 3, aim_min: 180, paused_until: null, as_before: false, ...more }) as Ongoing
const done = (id: number): Schemas["FinishedProject"] => ({ id, title: `Old ${id}`, area: null, finished: "2026-12-01T10:00", steps: 1, estimate_min: 60, actual_min: 60 })

function page(answers: Answers = {}) {
  const shown = onePage(TODAY, <ProjectsV2Page />, {
    projects: [],
    exams: [],
    ongoing_projects: [],
    project_options: [],
    projects_finished: [],
    project_templates: {},
    plan: { plan_id: 1, blocks: [], fixed: [] },
    items: [],
    areas: [],
    rules: [],
    series_list: [],
    settings: { time: { week_start: "mon" }, presets: {} },
    status: { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1, late_items: [], slipping: [] },
    now: {},
    parse: { fields: {}, spans: [], warnings: [] },
    vacations: { vacations: [] },
    edit: { command_id: 1, generation: 2, result: { item: item(9, "CHEM final") } },
    ongoing_set: { command_id: 1, generation: 2, result: { message: "saved" } },
    "*": {},
    ...answers,
  })
  return { ...shown, user: userEvent.setup(), sent: (name: string) => shown.asked.filter((a) => a.name === name).map((a) => a.body.input ?? a.body) }
}
async function opened(name: string | RegExp, answers: Answers) {
  const p = page(answers)
  await p.user.click(await screen.findByRole("button", { name }))
  return { ...p, popup: await screen.findByRole("dialog") }
}
const wait = (ms: number) => act(() => new Promise((go) => setTimeout(go, ms)))

describe("the line under a project's timeline", () => {
  const line = async (p: Project) => {
    const { popup } = await opened(/^Kiln/, { projects: [p] })
    const at = popup.querySelector("[data-finish]")
    return at?.textContent ?? ""
  }

  // a step just added has no time until the replan is in: "Some steps don't fit before the due: free up time, or move
  // the due." of every project, one with no due too
  it("says steps aren't planned yet, not that they don't fit, while nothing says there's no room", async () => {
    expect(await line(project({ status: "unplanned" }))).toBe("Some steps aren't planned yet.")
    cleanup()
    expect(await line(project({ status: "unplanned" }, { due: null }))).toBe("Some steps aren't planned yet.")
  })

  it("still says they don't fit when one has no room before the due", async () => {
    const note = { "2": "No room before its due", "3": "Waits for “Draft”, which has no room before its due" }
    expect(await line(project({ status: "unplanned", step_note: note }))).toBe("Some steps don't fit before the due: free up time, or move the due.")
  })

  // "Behind" in red, over "Planned to finish Sat 11:15am, 2 days before it's due."
  it("names the step planned past its own due when the project itself ends in time", async () => {
    const children = [step(2, "Draft", { due: "2026-12-24T12:00" }), step(3, "Revise", { due: "2026-12-28T23:00" })]
    const said = await line(project({ status: "late", planned_finish: "2026-12-26T11:15", children, step_finish: { "2": "2026-12-25T15:30", "3": "2026-12-26T11:15" } }))
    expect(said).toBe("Planned to finish Sat 11:15am, 2 days before it's due, but “Draft” is planned past its own due.")
  })

  it("names the steps with no room, and one whose own due has gone by", async () => {
    const children = [step(2, "Draft", { due: "2026-12-24T12:00" }), step(3, "Revise")]
    expect(await line(project({ status: "late", planned_finish: "2026-12-26T11:15", children, step_note: { "2": "No room before its due" } }))).toBe("Planned to finish Sat 11:15am, 2 days before it's due, but “Draft” has no room before its due.")
    cleanup()
    const over = [step(2, "Draft", { due: "2026-12-22T12:00", remaining_min: 0 }), step(3, "Revise")]
    expect(await line(project({ status: "late", planned_finish: "2026-12-26T11:15", children: over, step_finish: { "3": "2026-12-26T11:15" } }))).toBe("Planned to finish Sat 11:15am, 2 days before it's due, but “Draft” is past its own due.")
  })

  it("names two, and says so of a project with no due of its own", async () => {
    const children = [step(2, "Draft", { due: "2026-12-24T12:00" }), step(3, "Revise", { due: "2026-12-24T13:00" })]
    const said = await line(project({ status: "late", planned_finish: "2026-12-26T11:15", children, step_finish: { "2": "2026-12-25T15:30", "3": "2026-12-26T11:15" } }, { due: null }))
    expect(said).toBe("“Draft” and “Revise” are planned past their own dues.")
  })

  it("keeps a finish past the project's own due, and one on track, as they were", async () => {
    expect(await line(project({ status: "late", planned_finish: "2026-12-30T11:15", step_finish: { "2": "2026-12-30T11:15" } }))).toBe("Planned to finish Wed, Dec 30, 11:15am, after it's due.")
    cleanup()
    expect(await line(project({ status: "on_track", planned_finish: "2026-12-26T11:15" }))).toBe("Planned to finish Sat 11:15am, 2 days before it's due.")
  })
})

describe("an exam's popup", () => {
  // 5:30 typed over 9am was saved as 5:30am, its prep due by then; New exam reads it as 5:30pm
  it("reads a start typed without am or pm as New exam does", async () => {
    const { user, popup, sent } = await opened(/^CHEM final/, { exams: [exam()] })
    await user.click(within(popup).getByRole("button", { name: /^When: / }))
    const box = within(popup).getByLabelText("When the exam starts")
    await user.clear(box)
    await user.type(box, "5:30{Enter}")
    await waitFor(() => expect(sent("edit")).toMatchObject([{ id: 9, start: "2026-12-30T17:30", end: "2026-12-30T19:30" }]))
  })

  async function adding(add: unknown) {
    const p = await opened(/^CHEM final/, { exams: [exam()], add })
    await p.user.click(within(p.popup).getByRole("button", { name: "Add prep" }))
    const box = () => within(p.popup).getByLabelText("New prep") as HTMLInputElement
    await p.user.type(box(), "Practice exam 2{Enter}")
    return { ...p, box }
  }

  it("puts a prep's name back when adding it is refused", async () => {
    const { box } = await adding(() => refused("Friday is starting"))
    await waitFor(() => expect(box().value).toBe("Practice exam 2"))
    expect(screen.queryByRole("listitem", { name: "Practice exam 2" })).toBeNull()
  })

  it("keeps the next one being typed, and offers the refused one", async () => {
    let refuse = () => {}
    const { user, box } = await adding(() => new Promise((go) => (refuse = () => go(refused("Friday is starting")))))
    await user.type(box(), "Flash cards")
    await act(async () => refuse())
    await user.click(await screen.findByRole("button", { name: "Put it back" }))
    expect(box().value).toContain("Practice exam 2")
    expect(box().value).toContain("Flash cards")
  })

  it("says so of one refused after you've closed the popup, as nothing else would", async () => {
    let refuse = () => {}
    const { user } = await adding(() => new Promise((go) => (refuse = () => go(refused("Friday is starting")))))
    await user.keyboard("{Escape}{Escape}")
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    await act(async () => refuse())
    expect(await screen.findByText("“Practice exam 2” wasn’t added.")).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Put it back" })).toBeNull()
  })

  // ticked before Friday had it, `done` went for an id the page made up, and was refused
  it("a prep still being added can't be ticked, changed or deleted yet", async () => {
    await adding(never)
    const row = await screen.findByRole("listitem", { name: "Practice exam 2" })
    expect(row.textContent).toContain("Adding…")
    expect(within(row).queryByRole("checkbox")).toBeNull()
    expect(within(row).queryAllByRole("button")).toEqual([])
  })

  // on a phone the name stood as a column of letters, its length, due and two buttons beside it
  it("puts a prep's length, due and buttons under its name in a narrow window", async () => {
    const read = async () => {
      const { popup } = await opened(/^CHEM final/, { exams: [exam({}, [item(12, "Practice exam", { preset: "Exam prep", due: "2026-12-30T09:00" })])] })
      const row = within(popup).getByRole("listitem", { name: "Practice exam" })
      return { row, tools: row.querySelector("[data-tools]") as HTMLElement }
    }
    window.innerWidth = 390
    const narrow = await read()
    expect(narrow.row.style.gridTemplateColumns).toBe("20px minmax(0,1fr)")
    expect(narrow.tools.style.gridColumn).toContain("2")
    expect(within(narrow.tools).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(expect.arrayContaining(["Open Practice exam on To-do", "Delete Practice exam"]))
    cleanup()
    window.innerWidth = 1440
    expect((await read()).tools.style.display).toBe("contents")
  })
})

describe("a project's Finish early", () => {
  const choices = async (due: string, early = 0) => {
    const { user, popup } = await opened(/^Kiln/, { projects: [project({}, { due })], project_options: [{ id: 1, pacing: null, early_days: early }] })
    await user.click(within(popup).getByRole("button", { name: /^Finish early/ }))
    const group = within(popup).getByRole("radiogroup", { name: "Finish early" })
    return { labels: within(group).getAllByRole("radio").map((r) => r.firstElementChild?.nextElementSibling?.firstElementChild?.textContent), text: group.parentElement?.textContent ?? "" }
  }
  it("offers only the days there are before its due, as Friday takes them", async () => {
    expect((await choices("2026-12-26T08:00")).labels).toEqual(["No", "1 day early", "2 days early"]) // 2 days 17 hours off
  })
  it("offers every one while there's time, and exactly that many days off isn't fewer", async () => {
    expect((await choices("2027-01-20T23:00")).labels).toHaveLength(6)
    cleanup()
    expect((await choices("2026-12-26T15:00")).labels).toEqual(["No", "1 day early", "2 days early"])
  })
  it("says there isn't time, of one due today or overdue, and keeps the one it's set to", async () => {
    const none = await choices("2026-12-22T12:00")
    expect(none.labels).toEqual(["No"])
    expect(none.text).toContain("There isn't time to finish it a day early.")
    cleanup()
    expect((await choices("2026-12-24T08:00", 3)).labels).toEqual(["No", "3 days early"])
  })
})

describe("an ongoing project paused until next week", () => {
  const until = async (o: Ongoing, week_start = "mon") => {
    const p = await opened("Guitar", { ongoing_projects: [o], settings: { time: { week_start }, presets: {} } })
    await p.user.click(within(p.popup).getByRole("button", { name: /^Paused/ }))
    await p.user.click(within(p.popup).getByRole("radio", { name: /^Until next week/ }))
    await waitFor(() => expect(p.sent("ongoing_set")).toHaveLength(1))
    return (p.sent("ongoing_set")[0] as { paused_until: string }).paused_until
  }
  // weeks starting on Sunday: "Until next week" was the Monday, a day into the week that had begun
  it("comes back on the first day of its own next week, whichever day your weeks start", async () => {
    expect(await until(ongoing())).toBe("2026-12-28")
    cleanup()
    expect(await until(ongoing({ week: { ...week, start: "2026-12-20T04:00", end: "2026-12-27T04:00" } }), "sun")).toBe("2026-12-27")
  })
  it("with no week open, goes by the week start you set", async () => {
    expect(await until(ongoing({ week: null, active: false }), "sun")).toBe("2026-12-27")
    cleanup()
    expect(await until(ongoing({ week: null, active: false }), "mon")).toBe("2026-12-28")
  })
  it("its eight weeks of days start on that day too, and say so", async () => {
    page({ ongoing_projects: [ongoing()], settings: { time: { week_start: "sun" }, presets: {} } })
    await screen.findByRole("button", { name: "Guitar" })
    await waitFor(() => expect(document.querySelector('[title="The last eight weeks, Sunday on top"]')).toBeTruthy())
    cleanup()
    page({ ongoing_projects: [ongoing()] })
    await screen.findByRole("button", { name: "Guitar" })
    await waitFor(() => expect(document.querySelector('[title="The last eight weeks, Monday on top"]')).toBeTruthy())
  })
})

describe("hours a week over the most Friday takes", () => {
  // 80h typed became 60h with no word why in New ongoing; in the popup it was sent, and refused
  it("aren't taken in New ongoing project, and the box says the most", async () => {
    const { user } = page()
    await user.click(await screen.findByRole("button", { name: "New ongoing project" }))
    const dialog = screen.getByRole("dialog", { name: "New ongoing project" })
    await user.click(within(dialog).getByRole("button", { name: /^Hours a week/ }))
    await user.type(screen.getByLabelText("Hours a week, typed"), "80h")
    expect(screen.getByText(/At most 60h/)).toBeTruthy()
    await user.keyboard("{Enter}")
    expect(within(dialog).queryByText(/60h a week/)).toBeNull()
  })
  it("aren't sent from an ongoing project's popup", async () => {
    const { user, popup, sent } = await opened("Guitar", { ongoing_projects: [ongoing()] })
    await user.click(within(popup).getByRole("button", { name: /^Hours a week/ }))
    await user.type(within(popup).getByLabelText("Hours a week, typed"), "80h{Enter}")
    expect(within(popup).getByText(/At most 60h/)).toBeTruthy()
    await wait(50)
    expect(sent("ongoing_set")).toEqual([])
  })
})

describe("the Finished shelf", () => {
  const some = (n: number) => Array.from({ length: n }, (_, i) => done(i + 100)) // the last one first: Old 100
  const heading = () => screen.findByRole("button", { name: /^Finished/ })
  const rows = () => screen.queryAllByRole("button", { name: /^Delete Old/ }).length
  const shelf = async (n: number) => {
    page({ projects_finished: some(n) })
    return (await heading()).textContent
  }
  const older = () => screen.queryByRole("button", { name: "Show older" })
  // "30 projects" was said however many there were; and Friday sent the last 30, with no way to the ones before them
  // (24 Dec, the user's answer)
  it("says the last 30 of how many", async () => {
    expect(await shelf(47)).toContain("the last 30 of 47 projects")
    cleanup()
    expect(await shelf(31)).toContain("the last 30 of 31 projects")
    cleanup()
    expect(await shelf(30)).toContain("Finished30 projects")
    cleanup()
    expect(await shelf(1)).toContain("1 project ·")
  })
  it("opens with the last 30, and Show older adds 30 more until all are there", async () => {
    const { user } = page({ projects_finished: some(71) })
    expect(older()).toBeNull()
    await user.click(await heading())
    expect(rows()).toBe(30)
    expect(screen.queryByText("Old 130")).toBeNull()
    await user.click(older() as HTMLElement)
    expect(rows()).toBe(60)
    expect((await heading()).textContent).toContain("the last 60 of 71 projects")
    // the keyboard goes on at the first of those it brought, though the button moved or went
    expect(document.activeElement?.closest("[data-finished]")?.textContent).toContain("Old 130")
    await user.click(older() as HTMLElement)
    expect(rows()).toBe(71)
    expect((await heading()).textContent).toContain("Finished71 projects")
    expect(older()).toBeNull()
    expect(document.activeElement?.closest("[data-finished]")?.textContent).toContain("Old 160")
    await user.click(await heading()) // folded, and opened again: the last 30, as it opens
    await user.click(await heading())
    expect(rows()).toBe(30)
  })
  it("one opened again or deleted lets the next one in", async () => {
    const { user, sent } = page({ projects_finished: some(32), project_unarchive: never, project_delete: never })
    await user.click(await heading())
    await user.click(within(screen.getByText("Old 100").closest("[data-finished]") as HTMLElement).getByRole("button", { name: /Open again/ }))
    await waitFor(() => expect(screen.queryByText("Old 100")).toBeNull())
    expect(sent("project_unarchive")).toEqual([{ id: 100 }])
    expect((await heading()).textContent).toContain("the last 30 of 31 projects")
    expect(screen.getByText("Old 130")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Delete Old 130" }))
    await user.click(screen.getByRole("button", { name: "Delete it" }))
    await waitFor(() => expect((screen.queryByText("Old 130"))).toBeNull())
    expect(rows()).toBe(30)
    expect(older()).toBeNull()
  })
  it("a link to an old one unfolds as far as it", async () => {
    onePage(TODAY, <Finished today={TODAY} asked={165} />, { projects_finished: some(90) })
    expect((await screen.findByText("Old 165")).closest("[aria-current]")).toBeTruthy()
    expect(rows()).toBe(90)
    cleanup()
    onePage(TODAY, <Finished today={TODAY} asked={130} />, { projects_finished: some(90) })
    expect((await screen.findByText("Old 130")).closest("[aria-current]")).toBeTruthy()
    expect(rows()).toBe(60) // as far as it, no further
    expect(older()).toBeTruthy()
  })
})

describe("the deadlines in a narrow window", () => {
  const soon = project({ status: "on_track", remaining_min: 180 }, { due: "2027-01-13T17:00" }) // three weeks off
  const row = async (answers: Answers = { projects: [soon] }) => {
    page(answers)
    return screen.findByRole("button", { name: /^(Kiln|CHEM final), / })
  }
  // "Due Wed 13" ran off the right edge of a phone, and the row said the date nowhere else
  it("says the due in the row's words, not beside a bar with no room for it", async () => {
    window.innerWidth = 390
    const at = await row()
    expect(at.textContent).toContain("On track · due Wed 13 · 3h left")
    expect(at.querySelector("[data-flag]")).toBeNull()
    cleanup()
    expect((await row({ exams: [exam()] })).textContent).toContain("No prep yet · exam Wed 30 · 0m left")
  })
  it("gives the weeks at least half the row", async () => {
    window.innerWidth = 390
    expect((await row()).style.gridTemplateColumns).toBe("minmax(0,45%) minmax(0,1fr)")
  })
  it("keeps the due beside its bar on a wide one", async () => {
    const at = await row()
    expect(at.querySelector("[data-flag]")?.textContent).toBe("Due Wed 13")
    expect(at.textContent).not.toContain("due Wed 13")
  })
  it("stands before its day when what's left of the weeks is narrower than the words", () => {
    // 620px of page: the weeks get 268px, and a due 70% along has 80px after it, less than "Exam Wed 16" and its gap
    expect(flagAt(70, 268)).toEqual({ right: `calc(30% + ${FLAG_CLEAR}px)` })
    expect(flagAt(40, 268)).toEqual({ left: `calc(40% + ${FLAG_CLEAR}px)` })
    expect(flagAt(70, 840)).toEqual({ left: `calc(70% + ${FLAG_CLEAR}px)` })
  })
})

