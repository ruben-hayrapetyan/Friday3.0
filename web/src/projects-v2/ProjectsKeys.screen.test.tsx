// The Projects page's popups and New dialogs, by hand (23 Dec, the audit): Escape closes the list that's open and only
// then what it's in, wherever the focus is; what you typed is what's saved; what you tick shows at once and comes back
// with Undo. Over Alex's sample, a real server behind it.
import { configure, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { addDays } from "@/lib/time"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"

configure({ asyncUtilTimeout: 8000 })

type Exam = { item: Item; prep: { item: Item }[] }
type Added = { result: { item: Item } }
const add = async (fields: object) => (await friday.c<Added>("add", fields)).result.item
const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
const edits = () => sent.filter((s) => s.name === "edit").map((s) => s.body)
const made: number[] = []
afterEach(async () => {
  for (const id of made.splice(0)) await friday.c("drop", { id }).catch(() => {})
})

async function popup(route: string, title: string) {
  const f = await openFriday(route)
  return { ...f, panel: await screen.findByRole("dialog", { name: title }, { timeout: 15_000 }) }
}

/** Escape with the focus on nothing, as in the Mac app after a click: a click there doesn't focus a button. */
const escapeFromNowhere = () => {
  ;(document.activeElement as HTMLElement | null)?.blur()
  fireEvent.keyDown(document.body, { key: "Escape" })
}

describe("an exam's day, typed", () => {
  it("is saved once, whole: its prep keeps its own dues, and no half-typed day is sent", async () => {
    const day = addDays(await today(), 30)
    const exam = await add({ title: "Typed exam", preset: "Exam", start: `${day}T09:00`, end: `${day}T10:30` })
    const due = `${addDays(day, -9)}T17:00`
    const prep = await add({ title: "Chapters 1-3", preset: "Exam prep", due, duration_min: 60, before: [exam.id] })
    made.push(prep.id, exam.id)
    const { user, panel } = await popup(`/projects?exam=${exam.id}`, "Typed exam")
    await user.click(within(panel).getByTitle("Click to change its day or time"))
    const box = within(panel).getByLabelText("The exam's day") as HTMLInputElement
    const whole = addDays(day, 7)
    for (const half of [`0002-${day.slice(5)}`, addDays(day, -20), whole]) {
      fireEvent.keyDown(box, { key: "2" })
      fireEvent.change(box, { target: { value: half } })
    }
    expect(edits()).toEqual([])
    fireEvent.keyDown(box, { key: "Enter" })
    fireEvent.blur(box)
    await waitForSent("edit")
    await waitFor(async () => {
      const now = (await friday.q<Exam[]>("exams")).find((e) => e.item.id === exam.id)!
      expect(now.item.start).toBe(`${whole}T09:00`)
      expect(now.prep.find((p) => p.item.id === prep.id)?.item.due).toBe(due)
    })
    expect(edits()).toEqual([{ id: exam.id, start: `${whole}T09:00`, end: `${whole}T10:30` }])
    // a day that's over isn't an exam's: back as it was
    fireEvent.keyDown(box, { key: "1" })
    fireEvent.change(box, { target: { value: addDays(await today(), -1) } })
    fireEvent.blur(box)
    expect(box.value).toBe(whole)
    expect(edits()).toHaveLength(1)
  })
})

describe("Escape with a list open, the focus on nothing", () => {
  it("closes the list, then the popup: a project's row, what a step waits for, its due", async () => {
    const project = await add({ title: "Kiln build", preset: "Project", due: `${addDays(await today(), 20)}T17:00`, duration_min: 240 })
    made.push(project.id)
    for (const title of ["Draw it", "Lay the bricks"]) await add({ title, parent_id: project.id, duration_min: 60 })
    const { user, panel } = await popup(`/projects?id=${project.id}`, "Kiln build")
    const open = () => screen.queryByRole("dialog", { name: "Kiln build" })
    const lists: [HTMLElement, () => HTMLElement | null][] = [
      [within(panel).getByRole("button", { name: /^Pace: / }), () => within(panel).queryByRole("group", { name: "Pace" })],
      [within(panel).getByRole("button", { name: /^Lay the bricks waits: / }), () => screen.queryByRole("dialog", { name: "What Lay the bricks waits for" })],
    ]
    for (const [button, list] of lists) {
      await user.click(button)
      expect(list()).toBeTruthy()
      escapeFromNowhere()
      await waitFor(() => expect(list()).toBeNull())
      expect(open()).toBeTruthy()
    }
    // from the empty due box itself too, where Escape did nothing
    await user.click(within(panel).getByRole("button", { name: /^Due: / }))
    await user.click(within(panel).getByRole("textbox", { name: "Due" }))
    await user.keyboard("fri{Escape}")
    expect((within(panel).getByRole("textbox", { name: "Due" }) as HTMLInputElement).value).toBe("") // the words first
    await user.keyboard("{Escape}")
    await waitFor(() => expect(within(panel).queryByRole("textbox", { name: "Due" })).toBeNull())
    expect(open()).toBeTruthy()
    escapeFromNowhere()
    await waitFor(() => expect(open()).toBeNull())
  })

  it("in an exam's prep, closes its due list from the empty box", async () => {
    const exam = (await friday.q<Exam[]>("exams")).find((e) => e.prep.some((p) => p.item.status === "todo"))!
    const { user, panel } = await popup(`/projects?exam=${exam.item.id}`, exam.item.title)
    await user.click(within(panel).getAllByRole("button", { name: /^When .* is due: / })[0])
    await user.click(within(panel).getByRole("textbox", { name: "Due" }))
    await user.keyboard("{Escape}")
    await waitFor(() => expect(within(panel).queryByRole("textbox", { name: "Due" })).toBeNull())
    expect(screen.getByRole("dialog", { name: exam.item.title })).toBeTruthy()
  })

  it("in New exam, New project and New ongoing, closes the list and keeps what you typed; then the dialog", async () => {
    const { user } = await openFriday("/projects")
    for (const [name, field, list] of [
      ["New exam", "Name, e.g. MATH 2940 Prelim 2", /^Prep it needs: /],
      ["New exam", "Name, e.g. MATH 2940 Prelim 2", /^Before this exam: /],
      ["New project", "Name, e.g. History essay", /^About how long, in all: /],
      ["New ongoing project", "Name, e.g. Guitar practice", /^Hours a week: /],
    ] as const) {
      const opener = (await screen.findAllByRole("button", { name }))[0]
      await user.click(opener)
      const dialog = await screen.findByRole("dialog", { name })
      await user.type(within(dialog).getByPlaceholderText(field), "Typed")
      const button = within(dialog).getByRole("button", { name: list })
      for (const nowhere of [false, true]) {
        await user.click(button)
        expect(button.getAttribute("aria-expanded")).toBe("true")
        if (nowhere) escapeFromNowhere()
        else await user.keyboard("{Escape}")
        await waitFor(() => expect(button.getAttribute("aria-expanded")).toBe("false"))
        expect((within(dialog).getByPlaceholderText(field) as HTMLInputElement).value).toBe("Typed")
      }
      escapeFromNowhere()
      await waitFor(() => expect(screen.queryByRole("dialog", { name })).toBeNull())
      expect(document.activeElement).toBe(opener) // the focus back where it was
    }
  })

  it("in New project's due box, clears what's typed, then closes the dialog", async () => {
    const { user } = await openFriday("/projects")
    await user.click((await screen.findAllByRole("button", { name: "New project" }))[0])
    const dialog = await screen.findByRole("dialog", { name: "New project" })
    await user.type(within(dialog).getByRole("textbox", { name: "Due" }), "nov 20")
    await user.keyboard("{Escape}")
    expect((within(dialog).getByRole("textbox", { name: "Due" }) as HTMLInputElement).value).toBe("")
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New project" })).toBeNull())
  })
})

describe("a new project's due, typed", () => {
  const open = async (name: string) => {
    const { user } = await openFriday("/projects")
    await user.click((await screen.findAllByRole("button", { name: "New project" }))[0])
    const dialog = await screen.findByRole("dialog", { name: "New project" })
    await user.type(within(dialog).getByPlaceholderText("Name, e.g. History essay"), name)
    return { user, dialog, create: within(dialog).getByRole("button", { name: "Create project" }) }
  }
  it("is the one the project is made with, without Enter, even while the server is still reading it", async () => {
    const { user, dialog, create } = await open("Typed due")
    await user.type(within(dialog).getByRole("textbox", { name: "Due" }), "dec 3 5pm")
    await user.click(create)
    const body = (await waitForSent("template_apply")).body as { due: string }
    expect(body.due).toBe("2026-12-03T17:00")
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New project" })).toBeNull())
    const p = (await friday.q<{ item: Item }[]>("projects")).find((x) => x.item.title === "Typed due")!
    made.push(p.item.id)
  })
  it("that can't be read makes nothing, and says so", async () => {
    const { user, dialog, create } = await open("Unread due")
    await user.type(within(dialog).getByRole("textbox", { name: "Due" }), "flurbday")
    await user.click(create)
    expect(await screen.findByText(/^“flurbday” isn’t a day Friday can read/)).toBeTruthy()
    expect(sent.some((s) => s.name === "template_apply")).toBe(false)
    expect(screen.getByRole("dialog", { name: "New project" })).toBeTruthy()
  })
})

describe("on the deadline shelf", () => {
  it("a prep ticked goes at once, and is back after Undo", async () => {
    const exam = (await friday.q<Exam[]>("exams")).find((e) => e.prep.filter((p) => p.item.status === "todo").length > 0)!
    const next = exam.prep.find((p) => p.item.status === "todo")!.item
    const f = await openFriday("/projects")
    const row = await within(await screen.findByRole("region", { name: "With a deadline" })).findByRole("button", { name: new RegExp(`^${exam.item.title}, `) })
    await within(row).findByText(next.title)
    const held = holdCommand("done")
    try {
      await f.user.click(within(row).getByRole("checkbox", { name: "Mark done" }))
      await waitFor(() => expect(within(row).queryByText(next.title)).toBeNull(), { timeout: 1500 }) // before the answer
    } finally {
      held.release()
      held.restore()
    }
    const toast = await screen.findByText(`${next.title}: done`)
    await f.user.click(within(toast.parentElement!).getByRole("button", { name: "Undo" }))
    await waitFor(async () => {
      await f.client.invalidateQueries({ queryKey: ["exams"] })
      expect(within(row).getByText(next.title)).toBeTruthy()
    })
  })
})

describe("in a project's popup", () => {
  it("a step ticked, and one given another length, show it before the server answers", async () => {
    const project = await add({ title: "Loom repair", preset: "Project", due: `${addDays(await today(), 20)}T17:00`, duration_min: 240 })
    made.push(project.id)
    for (const title of ["Restring it", "Oil the frame"]) await add({ title, parent_id: project.id, duration_min: 60 })
    const { user, panel } = await popup(`/projects?id=${project.id}`, "Loom repair")
    const row = (name: string) => within(panel).getAllByText(name).map((x) => x.closest("[data-step-row]")).find(Boolean) as HTMLElement
    for (const name of ["done", "edit"]) {
      const held = holdCommand(name)
      try {
        if (name === "done") {
          await user.click(within(row("Restring it")).getByRole("checkbox"))
          await waitFor(() => expect(within(row("Restring it")).getByRole("checkbox").getAttribute("aria-checked")).toBe("true"), { timeout: 1500 })
        } else {
          await user.click(within(row("Oil the frame")).getByRole("button", { name: "Length of Oil the frame: 1h" }))
          await user.click(within(await screen.findByRole("dialog", { name: "Length of Oil the frame" })).getByRole("button", { name: "2h" }))
          await waitFor(() => expect(within(row("Oil the frame")).getByRole("button", { name: "Length of Oil the frame: 2h" })).toBeTruthy(), { timeout: 1500 })
        }
      } finally {
        held.release()
        held.restore()
      }
      await waitForSent(name)
    }
  })
})

describe("an ongoing project's pause", () => {
  it("until a date becomes until you resume it, and a date typed is one pause", async () => {
    const steady = await friday.c<{ result: { id: number } }>("ongoing_add", { title: "Cello", hours_per_week: 3, area: null })
    const id = steady.result.id
    const now = async () => (await friday.q<{ id: number; active: boolean; paused_until: string | null }[]>("ongoing_projects")).find((o) => o.id === id)!
    try {
      const { user, panel } = await popup(`/projects?ongoing=${id}`, "Cello")
      await user.click(within(panel).getByRole("button", { name: /^Paused: / }))
      const box = within(panel).getByLabelText("Paused until a date") as HTMLInputElement
      const day = await today()
      for (const half of [`0002-12-02`, addDays(day, 3), addDays(day, 30)]) {
        fireEvent.keyDown(box, { key: "2" })
        fireEvent.change(box, { target: { value: half } })
      }
      expect(sent.filter((s) => s.name === "ongoing_set")).toEqual([])
      fireEvent.keyDown(box, { key: "Enter" })
      expect((await waitForSent("ongoing_set")).body).toEqual({ id, paused_until: addDays(day, 30) })
      await waitFor(async () => expect((await now()).paused_until).toBe(addDays(day, 30)))
      const paused = await within(panel).findByRole("button", { name: /^Paused: Until / })
      await user.click(paused)
      await user.click(within(panel).getByRole("radio", { name: /^Until I resume it/ }))
      expect((await waitForSent("ongoing_set")).body).toEqual({ id, paused_until: "resume" })
      await waitFor(async () => expect(await now()).toMatchObject({ active: false, paused_until: null }))
      expect(await within(panel).findByRole("button", { name: "Paused: Until you resume it" })).toBeTruthy()
      // pressed again while it's on: nothing to send
      const before = sent.length
      await user.click(within(panel).getByRole("button", { name: /^Paused: / }))
      await user.click(within(panel).getByRole("radio", { name: /^Until I resume it/ }))
      expect(sent).toHaveLength(before)
    } finally {
      await friday.c("ongoing_delete", { id })
    }
  })
})
