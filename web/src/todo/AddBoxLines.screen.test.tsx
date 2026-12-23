// Lines typed in the add box and the drawer's (23 Dec, the audit): one with a time of its own goes on the calendar and
// says so; one Friday refuses comes back with what you set for it, though the next is being typed; Escape closes what a
// chip opened. Over Alex's sample, a real server behind it.
import { configure, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { addDays } from "@/lib/time"
import { friday, openFriday, sent, waitForSent } from "@/test/friday"
import { later, stub } from "@/test/stub"

configure({ asyncUtilTimeout: 8000 })

const undo: (() => unknown)[] = []
const made: number[] = []
afterEach(async () => {
  for (const back of undo.splice(0).reverse()) await back()
  for (const id of made.splice(0)) await friday.c("drop", { id }).catch(() => {})
})
async function todo() {
  const f = await openFriday("/todo")
  await screen.findAllByRole("checkbox", { name: "Mark done" }, { timeout: 15_000 })
  return { ...f, line: screen.getByLabelText("Add anything else…") as HTMLInputElement }
}
async function drawer() {
  const f = await openFriday("/")
  await f.user.click(await screen.findByRole("button", { name: "To-do list" }))
  return { ...f, line: (await screen.findByPlaceholderText("Add a to-do")) as HTMLInputElement }
}
const refused = () => new Response(JSON.stringify({ field: "text", message: "Friday couldn't read that" }), { status: 422, headers: { "content-type": "application/json" } })
const chip = (tip: string) => screen.getByTitle(tip)
const standIns = () => document.querySelectorAll('[data-todo-row][aria-disabled="true"]').length

describe("a line with a time of its own", () => {
  it("shows the time on its chip, isn't asked for a due, and is said to be on your calendar", async () => {
    const { user, line } = await todo()
    await user.type(line, "call mom sat 3pm")
    await waitFor(() => expect(chip("When it's due").textContent).toBe("Sat 3pm, on your calendar"))
    let seen = 0
    const watch = new MutationObserver(() => (seen = Math.max(seen, standIns())))
    watch.observe(document.body, { childList: true, subtree: true })
    await user.keyboard("{Enter}")
    expect((await waitForSent("add")).body).toMatchObject({ text: "call mom sat 3pm" })
    expect(await screen.findByText("Added call mom to your calendar: Sat 3pm")).toBeTruthy()
    watch.disconnect()
    expect(screen.queryByRole("group", { name: "No due date" })).toBeNull()
    expect(seen).toBe(0) // no "Adding…" row in a list it won't be in
    const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
    const day = await friday.q<{ fixed: Item[] }>("plan", { start: `${today}T00:00`, end: `${addDays(today, 7)}T00:00` })
    made.push(day.fixed.find((i) => i.title === "call mom")!.id)
  })

  it("is asked when only the line before it had a time", async () => {
    const { user, line } = await todo()
    await user.type(line, "call mom sat 3pm")
    await waitFor(() => expect(chip("When it's due").textContent).toMatch(/on your calendar/))
    await user.type(line, "{Backspace}{Backspace}{Backspace}{Backspace}{Backspace}{Backspace}{Backspace}{Backspace}{Enter}") // "call mom", before it's read again
    expect(await screen.findByRole("group", { name: "No due date" })).toBeTruthy()
    expect(sent.filter((s) => s.name === "add")).toEqual([])
  })

  it("shows it in the drawer's line too", async () => {
    const { user, line } = await drawer()
    await user.type(line, "call mom sat 3pm")
    expect((await screen.findByText("On your calendar")).parentElement?.textContent).toBe("On your calendarSat 3pm")
    // at your day start it's still that day, not the end of the one before
    await user.clear(line)
    await user.type(line, "flight sat 4am")
    await waitFor(() => expect(screen.getByText("On your calendar").parentElement?.textContent).toBe("On your calendarSat 4am"))
  })
})

describe("a line Friday refuses", () => {
  it("comes back with the kind and due you had set", async () => {
    undo.push(stub("add", refused).restore)
    const { user, line } = await todo()
    await user.type(line, "feed the cat")
    await user.click(chip("What sort of work"))
    await user.click(screen.getByRole("button", { name: "Errand" }))
    await user.click(chip("When it's due"))
    await user.type(screen.getByRole("textbox", { name: "Due" }), "tomorrow{Enter}")
    const due = await waitFor(() => {
      const said = chip("When it's due").textContent ?? ""
      expect(said).toMatch(/^Due /)
      return said
    })
    await user.click(line)
    await user.keyboard("{Enter}")
    expect(await screen.findByText("Friday couldn't read that")).toBeTruthy()
    await waitFor(() => expect(line.value).toBe("feed the cat"))
    expect(chip("When it's due").textContent).toBe(due)
    expect(chip("What sort of work").textContent).toBe("Errand")
    expect(screen.queryByText(/wasn’t added/)).toBeNull() // it's there in the box
  })

  it("while the next is being typed, is named, and Put it back puts it before that one with its chips", async () => {
    const answer = later<Response>()
    undo.push(stub("add", () => answer.promise).restore)
    const { user, line } = await todo()
    await user.type(line, "feed the cat due tomorrow")
    await user.click(chip("What sort of work"))
    await user.click(screen.getByRole("button", { name: "Errand" }))
    await user.click(line)
    await user.keyboard("{Enter}")
    await waitFor(() => expect(line.value).toBe(""))
    await user.type(line, "buy milk")
    answer.give(refused())
    const said = await screen.findByText("“feed the cat due tomorrow” wasn’t added.")
    expect(line.value).toBe("buy milk")
    await user.click(within(said.parentElement as HTMLElement).getByRole("button", { name: "Put it back" }))
    await waitFor(() => expect(line.value).toBe("feed the cat due tomorrow buy milk"))
    expect(chip("What sort of work").textContent).toBe("Errand")
  })

  it("in the drawer is named and can be put back too", async () => {
    const answer = later<Response>()
    undo.push(stub("add", () => answer.promise).restore)
    const { user, line } = await drawer()
    await user.type(line, "feed the cat{Enter}")
    await waitFor(() => expect(line.value).toBe(""))
    await user.type(line, "buy milk")
    answer.give(refused())
    const said = await screen.findByText("“feed the cat” wasn’t added.")
    await user.clear(line)
    await user.click(within(said.parentElement as HTMLElement).getByRole("button", { name: "Put it back" }))
    await waitFor(() => expect(line.value).toBe("feed the cat"))
  })
})

describe("Escape in the add box", () => {
  it("closes what a chip opened and keeps the line, from the due's empty box or from the line", async () => {
    const { user, line } = await todo()
    await user.type(line, "water plants")
    await user.click(chip("When it's due"))
    await user.click(screen.getByRole("textbox", { name: "Due" }))
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Due" })).toBeNull())
    expect(document.activeElement).toBe(line)
    await user.click(chip("What sort of work"))
    expect(screen.getByText("What sort of work")).toBeTruthy() // the picker's heading; its chip may say Errand itself
    await user.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByText("What sort of work")).toBeNull())
    expect(line.value).toBe("water plants")
    await user.keyboard("{Escape}")
    expect(line.value).toBe("")
  })
})
