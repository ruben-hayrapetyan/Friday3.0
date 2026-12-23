// What the Projects page says (23 Dec, the audit): a project finished by its last step, a finished one a link asks for,
// a deadline's month, dates with their capitals, a second step typed while the first is on its way, and nothing said to
// be empty before it's read, or when it couldn't be. Over Alex's sample, a real server behind it.
import { configure, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { addDays } from "@/lib/time"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { later, noAnswer, stub } from "@/test/stub"

configure({ asyncUtilTimeout: 8000 })

const undo: (() => unknown)[] = []
afterEach(async () => {
  for (const back of undo.splice(0).reverse()) await back()
})
const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
const add = async (fields: object) => (await friday.c<{ result: { item: Item } }>("add", fields)).result.item
async function project(title: string, steps: string[], days = 20) {
  // as long as its steps together: a longer one has a step for the rest, "More on Kiln"
  const top = await add({ title, preset: "Project", due: `${addDays(await today(), days)}T17:00`, duration_min: 60 * steps.length })
  undo.push(() => friday.c("project_delete", { id: top.id }).catch(() => {}))
  const children = []
  for (const s of steps) children.push(await add({ title: s, parent_id: top.id, duration_min: 60 }))
  return { top, children }
}
const shelf = (name: string) => screen.getByRole("region", { name })
const rowNamed = (title: RegExp) => within(shelf("With a deadline")).getByRole("button", { name: title })

describe("a project's last step", () => {
  it("ticked in its popup says the project is finished and where it went", async () => {
    const { top } = await project("Kiln finish", ["Fire it"])
    const { user } = await openFriday(`/projects?id=${top.id}`)
    const popup = await screen.findByRole("dialog", { name: "Kiln finish" }, { timeout: 15_000 })
    await user.click(within(popup).getByRole("checkbox", { name: "Mark done" }))
    expect(await screen.findByText(/^Kiln finish is finished; it's under Finished/)).toBeTruthy()
  })

  it("ticked on the shelf says so too; one before it says only the step", async () => {
    await project("Loom finish", ["Warp it", "Weave it"])
    const { user, client } = await openFriday("/projects")
    const tick = async () => user.click(within(await waitFor(() => rowNamed(/^Loom finish, /))).getByRole("checkbox"))
    await tick()
    expect(await screen.findByText(/^Warp it: done/)).toBeTruthy()
    await client.invalidateQueries()
    await waitFor(() => expect(within(rowNamed(/^Loom finish, /)).getByText("Weave it")).toBeTruthy())
    await tick()
    expect(await screen.findByText(/^Loom finish is finished; it's under Finished/)).toBeTruthy()
  })
})

describe("a link to a finished project", () => {
  it("unfolds Finished at its row, marked", async () => {
    const { top, children } = await project("Done kiln", ["Fire it once"])
    await friday.c("done", { id: children[0].id })
    await openFriday(`/projects?id=${top.id}`)
    const row = await waitFor(() => {
      const at = shelf("Finished").querySelector("[aria-current]")
      expect(at?.textContent).toContain("Done kiln")
      return at as HTMLElement
    }, { timeout: 15_000 })
    expect(within(shelf("Finished")).getByRole("button", { name: /^Finished/ }).getAttribute("aria-expanded")).toBe("true")
    expect(shelf("Finished").querySelectorAll("[aria-current]")).toHaveLength(1)
    expect(row.textContent).toMatch(/1 step/)
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("isn't unfolded for an open one, which opens in its popup", async () => {
    const { top } = await project("Open kiln", ["Fire it later"])
    await openFriday(`/projects?id=${top.id}`)
    expect(await screen.findByRole("dialog", { name: "Open kiln" }, { timeout: 15_000 })).toBeTruthy()
    expect(document.querySelector('[aria-label="Finished"] [aria-current]')).toBeNull()
  })
})

describe("dates on the page", () => {
  it("name the month past the six weeks, in the flag and in Finish early", async () => {
    const { top } = await project("Far kiln", ["Fire it far"], 90)
    const { user } = await openFriday("/projects")
    const flag = (await waitFor(() => rowNamed(/^Far kiln, /), { timeout: 15_000 })).querySelector("[data-flag]")
    expect(flag?.textContent).toBe("Due Wed, Feb 10") // Thursday Nov 12 and ninety days
    await user.click(rowNamed(/^Far kiln, /))
    const popup = await screen.findByRole("dialog", { name: "Far kiln" })
    await user.click(within(popup).getByRole("button", { name: /^Finish early: / }))
    await user.click(within(popup).getByRole("radio", { name: /^3 days early/ }))
    expect(await within(popup).findByRole("button", { name: /^Finish early: 3 days early, by Sun, Feb 7/ })).toBeTruthy()
    expect((await waitForSent("project_set")).body).toMatchObject({ id: top.id, early_days: 3 })
  })

  it("keep their capitals on a paused project and in Finished", async () => {
    const made = await friday.c<{ result: { id: number } }>("ongoing_add", { title: "Paused kiln", hours_per_week: 3 })
    const id = made.result.id
    undo.push(() => friday.c("ongoing_delete", { id }))
    await friday.c("ongoing_set", { id, paused_until: addDays(await today(), 30) })
    const finished = await friday.q<object[]>("projects_finished")
    undo.push(stub("projects_finished", () => [...finished, { id: 99_999, title: "Old kiln", area: null, steps: 2, finished: "2026-11-03T17:00", actual_min: 60, estimate_min: 60 }]).restore)
    const { user } = await openFriday(`/projects?ongoing=${id}`)
    const popup = await screen.findByRole("dialog", { name: "Paused kiln" }, { timeout: 15_000 })
    expect(within(popup).getByText(/^Paused until Sat, Dec 12: no time is planned for it\.$/)).toBeTruthy()
    await user.click(within(popup).getByRole("button", { name: "Close" }))
    await user.click(await screen.findByRole("button", { name: /^Finished/ }))
    expect(within(shelf("Finished")).getByText(/^2 steps · finished Tue, Nov 3, 5pm$/)).toBeTruthy()
  })
})

describe("steps typed one after another", () => {
  it("are both added, in order, though the first is still on its way", async () => {
    const { top } = await project("Quick kiln", ["Start it"])
    const held = holdCommand("add")
    try {
      const { user } = await openFriday(`/projects?id=${top.id}`)
      const box = (await screen.findByRole("textbox", { name: "Add a step" }, { timeout: 15_000 })) as HTMLInputElement
      await user.type(box, "Lay bricks{Enter}")
      await user.type(box, "Fire bricks{Enter}")
      expect(box.value).toBe("")
      held.release()
      await waitFor(async () => {
        const mine = (await friday.q<{ item: Item; children: Item[] }[]>("projects")).find((p) => p.item.id === top.id)!
        expect(mine.children.map((c) => c.title)).toEqual(["Start it", "Lay bricks", "Fire bricks"])
      })
    } finally {
      held.restore()
    }
  })

  it("keep what you're typing when the first is refused, which is a click away", async () => {
    const { top } = await project("Refused kiln", ["Start that"])
    const answer = later<Response>()
    undo.push(stub("add", () => answer.promise).restore)
    const { user } = await openFriday(`/projects?id=${top.id}`)
    const box = (await screen.findByRole("textbox", { name: "Add a step" }, { timeout: 15_000 })) as HTMLInputElement
    await user.type(box, "Lay bricks{Enter}")
    await user.type(box, "Fire")
    answer.give(new Response(JSON.stringify({ field: "text", message: "Not now" }), { status: 422, headers: { "content-type": "application/json" } }))
    const said = await screen.findByText("“Lay bricks” wasn’t added.")
    expect(box.value).toBe("Fire")
    await user.clear(box)
    await user.click(within(said.parentElement as HTMLElement).getByRole("button", { name: "Put it back" }))
    await waitFor(() => expect(box.value).toBe("Lay bricks"))
    expect(sent.filter((s) => s.name === "add" && "text" in (s.body as object))).toEqual([]) // nothing was added meanwhile
  })
})

describe("before the page has been read", () => {
  it("nothing is counted or said to be missing; then it is", async () => {
    const answer = later<void>()
    for (const name of ["projects", "exams", "ongoing_projects"]) undo.push(stub(name, async () => (await answer.promise, undefined)).restore)
    await openFriday("/projects")
    expect(await screen.findByRole("region", { name: "With a deadline" })).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/\d+ with a deadline|\d+ ongoing|Nothing with a deadline|No ongoing projects|soonest first/)
    answer.give()
    expect(await screen.findByText(/^\d+ with a deadline · \d+ ongoing/)).toBeTruthy()
    expect(screen.getByText(/^\d+ · soonest first$/)).toBeTruthy()
  })

  it("one that can't be read says so, not that there's none", async () => {
    undo.push(stub("projects", noAnswer).restore)
    await openFriday("/projects")
    expect((await screen.findByRole("alert")).textContent).toMatch(/^Couldn’t read your projects: Friday's server didn't answer/)
    expect(document.body.textContent).not.toMatch(/0 with a deadline|Nothing with a deadline/)
  })

  it.each([["/insights?tab=trends", "insights", /^Couldn’t read your insights: /], ["/insights?tab=week", "week_review", /^Couldn’t read the week's review: /]])("%s says so too", async (route, name, words) => {
    undo.push(stub(name, noAnswer).restore)
    await openFriday(route)
    expect((await screen.findByRole("alert")).textContent).toMatch(words)
  })
})
