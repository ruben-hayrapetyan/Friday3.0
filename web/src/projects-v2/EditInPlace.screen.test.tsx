// Black box: everything on the Projects & exams page changed where it is (6 Dec, the user: "when i click on an exam,
// after making it i can't change the date, and i can't delte it. fix this. i wnat everything to be customzieable if
// the user clicks on the space"; then "make sure this isn't an issue for other types of things on exams and projects as
// well"). An exam: its name, its day, start and length, and Delete with its prep, and Undo; a project: its name, a
// step's name, and Delete, and Undo; an ongoing project: its name. Each change shows at once, before the server
// answers, and is the server's after. Over Alex's sample, a real server behind it.
import { configure, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"

configure({ asyncUtilTimeout: 8000 })

type Exam = { item: Item; prep: { item: Item }[] }
const exams = () => friday.q<Exam[]>("exams")
const shelf = (name: string) => screen.getByRole("region", { name })

async function opened(route: string, title: string) {
  const f = await openFriday(route)
  return { ...f, panel: await screen.findByRole("dialog", { name: title }, { timeout: 15_000 }) }
}

/** The name at the top of a popup, renamed by a click on it: typed over, then Enter. */
async function rename(user: Awaited<ReturnType<typeof openFriday>>["user"], scope: HTMLElement, what: string, from: string, to: string) {
  // the one with this name: a project also has a "More on …" step for the rest of its length
  await user.click(within(scope).getAllByTitle(`Click to rename the ${what}`).find((b) => b.textContent === from)!)
  const box = within(scope).getByRole("textbox", { name: `Rename the ${what} ${from}` })
  await user.clear(box)
  await user.type(box, `${to}{Enter}`)
}

describe("an exam, changed where it is", () => {
  it("is renamed by a click on its name, at once; Escape keeps the old name", async () => {
    const exam = (await exams()).find((e) => e.item.title === "PHYS 1112 Prelim 2")!
    const { user, panel } = await opened(`/projects?exam=${exam.item.id}`, "PHYS 1112 Prelim 2")
    const held = holdCommand("edit") // the server's answer waits: what shows meanwhile is the page's own
    try {
      await rename(user, panel, "exam", "PHYS 1112 Prelim 2", "PHYS 1112 Prelim 2 (Rockefeller 201)")
      expect(await screen.findByRole("dialog", { name: "PHYS 1112 Prelim 2 (Rockefeller 201)" }, { timeout: 2000 })).toBeTruthy()
    } finally {
      held.release()
      held.restore()
    }
    await waitForSent("edit")
    await waitFor(async () => expect((await exams()).find((e) => e.item.id === exam.item.id)?.item.title).toBe("PHYS 1112 Prelim 2 (Rockefeller 201)"))
    const before = sent.length
    await user.click(within(panel).getByTitle("Click to rename the exam"))
    const box = within(panel).getByRole("textbox", { name: /^Rename the exam/ })
    await user.type(box, " typo{Escape}")
    expect(within(panel).getByTitle("Click to rename the exam").textContent).toBe("PHYS 1112 Prelim 2 (Rockefeller 201)")
    expect(sent.length).toBe(before) // nothing sent
  })

  it("changes its day by a click on its time, its prep due at it going along; then its start and length", async () => {
    const exam = (await exams()).find((e) => e.item.title === "MATH 1910 Prelim 2")!
    const start = exam.item.start!
    const atIt = exam.prep.filter((p) => p.item.status === "todo" && p.item.due === start).map((p) => p.item.id)
    const { user, panel } = await opened(`/projects?exam=${exam.item.id}`, "MATH 1910 Prelim 2")
    await user.click(within(panel).getByTitle("Click to change its day or time"))
    const when = within(panel).getByRole("group", { name: "When the exam is" })
    const later = new Date(Date.parse(`${start.slice(0, 10)}T00:00:00Z`) + 2 * 86_400_000).toISOString().slice(0, 10)
    const shown = (day: string) => new Date(`${day}T12:00:00`).toLocaleDateString("en-US", { weekday: "short" })
    const held = holdCommand("edit")
    try {
      fireEvent.change(within(when).getByLabelText("The exam's day"), { target: { value: later } })
      // before the server answers, the line under its name says the new day
      await waitFor(() => expect(within(panel).getByTitle("Click to change its day or time").textContent).toContain(shown(later)), { timeout: 2000 })
    } finally {
      held.release()
      held.restore()
    }
    await waitFor(async () => {
      const now = (await exams()).find((e) => e.item.id === exam.item.id)!
      expect(now.item.start).toBe(`${later}${start.slice(10)}`)
      for (const id of atIt) expect(now.prep.find((p) => p.item.id === id)?.item.due).toBe(now.item.start)
    })
    const starts = within(when).getByLabelText("When the exam starts")
    await user.clear(starts)
    await user.type(starts, "8:30a{Enter}")
    await waitFor(async () => expect((await exams()).find((e) => e.item.id === exam.item.id)?.item.start).toBe(`${later}T08:30`))
    // its length as the prep's are picked (todo/Pickers LengthField): opened, then an amount
    await user.click(within(when).getByRole("button", { name: /^How long the exam is: / }))
    const picker = (await screen.findAllByRole("dialog", { name: "How long the exam is" })).at(-1) as HTMLElement
    await user.click(within(picker).getByRole("button", { name: "3h" }))
    await waitFor(async () => expect((await exams()).find((e) => e.item.id === exam.item.id)?.item.end).toBe(`${later}T11:30`))
    await user.click(within(when).getByRole("button", { name: "Done" }))
    expect(within(panel).queryByRole("group", { name: "When the exam is" })).toBeNull()
  })

  it("is deleted with its prep, the popup closing; Undo brings it all back", async () => {
    const exam = (await exams()).find((e) => e.prep.some((p) => p.item.status === "todo"))!
    const prep = exam.prep.filter((p) => p.item.status === "todo").map((p) => p.item.id)
    const { user, panel } = await opened(`/projects?exam=${exam.item.id}`, exam.item.title)
    await user.click(within(panel).getByRole("button", { name: "Delete exam" }))
    await waitFor(() => expect(screen.queryByRole("dialog", { name: exam.item.title })).toBeNull())
    expect(within(shelf("With a deadline")).queryByRole("button", { name: new RegExp(`^${exam.item.title}, `) })).toBeNull()
    const toast = await screen.findByText(`${exam.item.title} deleted, with its prep`)
    await waitFor(async () => expect((await exams()).some((e) => e.item.id === exam.item.id)).toBe(false))
    for (const id of prep) expect((await friday.q<{ item: Item }>("item", { id: String(id) })).item.status).toBe("dropped")
    await user.click(within(toast.closest("[role=status], .fr-toast, div")!.parentElement!).getByRole("button", { name: "Undo" }))
    await waitFor(async () => {
      const back = (await exams()).find((e) => e.item.id === exam.item.id)
      expect(back?.prep.filter((p) => p.item.status === "todo").map((p) => p.item.id).sort()).toEqual([...prep].sort())
    })
  })
})

describe("a project, changed where it is", () => {
  it("is renamed by a click on its name, and a step by a click on the step's", async () => {
    const made = await friday.c<{ result: { item: Item } }>("add", { title: "Bridge model", preset: "Project", due: "2026-12-29T17:00", duration_min: 240 })
    const id = made.result.item.id
    const step = await friday.c<{ result: { item: Item } }>("add", { title: "Glue the trusses", parent_id: id, duration_min: 60 })
    const { user, panel } = await opened(`/projects?id=${id}`, "Bridge model")
    const held = holdCommand("edit") // 7 Dec: a step's new name waited for the server on a busy machine
    try {
      await rename(user, panel, "project", "Bridge model", "Balsa bridge")
      expect(await screen.findByRole("dialog", { name: "Balsa bridge" }, { timeout: 2000 })).toBeTruthy()
      await rename(user, panel, "step", "Glue the trusses", "Glue and clamp the trusses")
      // on its row (the timeline names it too), before the server answers
      await waitFor(() => expect(within(panel).getAllByTitle("Click to rename the step").some((b) => b.textContent === "Glue and clamp the trusses")).toBe(true), { timeout: 2000 })
    } finally {
      held.release()
      held.restore()
    }
    await waitFor(async () => {
      expect((await friday.q<{ item: Item }>("item", { id: String(id) })).item.title).toBe("Balsa bridge")
      expect((await friday.q<{ item: Item }>("item", { id: String(step.result.item.id) })).item.title).toBe("Glue and clamp the trusses")
    })
  })

  it("is deleted from its popup with its steps, not only once archived; Undo brings it back", async () => {
    const made = await friday.c<{ result: { item: Item } }>("add", { title: "Lab write-up", preset: "Project", due: "2026-12-20T17:00", duration_min: 120 })
    const id = made.result.item.id
    const step = await friday.c<{ result: { item: Item } }>("add", { title: "Plot the data", parent_id: id, duration_min: 60 })
    const { user, panel } = await opened(`/projects?id=${id}`, "Lab write-up")
    await user.click(within(panel).getByRole("button", { name: "Delete project" }))
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Lab write-up" })).toBeNull())
    const toast = await screen.findByText("Lab write-up deleted")
    await waitFor(async () => expect((await friday.q<{ item: Item }>("item", { id: String(step.result.item.id) })).item.status).toBe("dropped"))
    await user.click(within(toast.parentElement!).getByRole("button", { name: "Undo" }))
    await waitFor(async () => {
      expect((await friday.q<{ item: Item }>("item", { id: String(id) })).item.status).toBe("todo")
      expect((await friday.q<{ item: Item }>("item", { id: String(step.result.item.id) })).item.status).toBe("todo")
    })
  })
})

describe("an ongoing project, changed where it is", () => {
  it("is renamed by a click on its name", async () => {
    const steady = await friday.c<{ result: { id: number } }>("ongoing_add", { title: "Piano", hours_per_week: 3, area: null })
    const { user, panel } = await opened(`/projects?ongoing=${steady.result.id}`, "Piano")
    const held = holdCommand("ongoing_set")
    try {
      await rename(user, panel, "ongoing project", "Piano", "Piano practice")
      expect(await screen.findByRole("dialog", { name: "Piano practice" }, { timeout: 2000 })).toBeTruthy() // before the server answers
    } finally {
      held.release()
      held.restore()
    }
    await waitFor(async () => expect((await friday.q<{ id: number; title: string }[]>("ongoing_projects")).find((o) => o.id === steady.result.id)?.title).toBe("Piano practice"))
  })
})
