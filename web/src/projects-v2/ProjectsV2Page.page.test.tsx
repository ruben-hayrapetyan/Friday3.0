// @vitest-environment happy-dom
// The Projects & exams page with no server (24 Dec, the audit): why a project is behind, an exam's popup read as New
// exam reads and keeping what was typed, choices Friday would refuse not offered, your own week, and a narrow window.
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { never, onePage, refused } from "@/test/onePage"
import { flagAt, FLAG_CLEAR } from "./Deadlines"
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

