// A break's own edits (23 Dec, the audit): a typed date is saved once it's whole, a name isn't lost to Escape, one press
// adds one break, and a list that hasn't come says so.
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { addDays } from "@/lib/time"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { later, noAnswer, stub } from "@/test/stub"

type Vacations = { vacations: { id: number; name: string; start: string; end: string }[] }
const today = async () => (await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today
const breaks = async () => (await friday.q<Vacations>("vacations")).vacations
const clear = async () => {
  for (const v of await breaks()) await friday.c("vacation_delete", { id: v.id })
}
const edits = () => sent.filter((s) => s.name === "vacation_edit").map((s) => s.body)

/** A saved break of `days` days from `from` days ahead, open in its dialog. */
async function open(name: string, days = 3, from = 1) {
  await clear()
  const start = addDays(await today(), from)
  await friday.c("vacation_add", { name, start, end: addDays(start, days - 1), mode: "light" })
  const view = await openFriday("/")
  await view.user.click(await screen.findByRole("button", { name: "Breaks, 1 break planned" }, { timeout: 15_000 }))
  await view.user.click(within(await screen.findByRole("dialog", { name: "Breaks" })).getByRole("button", { name: new RegExp(`^${name}`) }))
  const dialog = await screen.findByRole("dialog", { name })
  return { ...view, dialog, start, end: addDays(start, days - 1) }
}

describe("a saved break's days", () => {
  it("typing a date saves the whole date, once, not each half of its year", async () => {
    const { user, dialog, start, end } = await open("Ski week")
    await user.click(within(dialog).getByRole("button", { name: /3 days/ }))
    const last = within(dialog).getByLabelText("Last day") as HTMLInputElement
    last.focus()
    for (const half of ["0002-12-31", "0020-12-31", "0202-12-31"]) {
      fireEvent.keyDown(last, { key: "2" })
      fireEvent.change(last, { target: { value: half } })
      expect(last.value).toBe(half)
    }
    const whole = addDays(end, 2)
    fireEvent.keyDown(last, { key: "6" })
    fireEvent.change(last, { target: { value: whole } })
    await new Promise((r) => setTimeout(r, 200))
    expect(edits()).toEqual([])
    fireEvent.keyDown(last, { key: "Enter" })
    await waitForSent("vacation_edit")
    fireEvent.blur(last)
    await new Promise((r) => setTimeout(r, 200))
    expect(edits()).toEqual([{ id: (await breaks())[0].id, end: whole }])
    await waitFor(async () => expect((await breaks())[0]).toMatchObject({ start, end: whole }))
  })

  it("leaving the box saves it, and a day picked from the box's calendar is saved at once", async () => {
    const { user, dialog, start } = await open("Reading week")
    await user.click(within(dialog).getByRole("button", { name: /3 days/ }))
    const first = within(dialog).getByLabelText("First day") as HTMLInputElement
    fireEvent.keyDown(first, { key: "1" })
    fireEvent.change(first, { target: { value: addDays(start, 1) } })
    fireEvent.blur(first)
    expect((await waitForSent("vacation_edit")).body).toMatchObject({ start: addDays(start, 1) })
    await waitFor(async () => expect((await breaks())[0].start).toBe(addDays(start, 1)))
    fireEvent.pointerDown(first)
    fireEvent.change(first, { target: { value: start } }) // the calendar popup sends a change and no key
    expect((await waitForSent("vacation_edit")).body).toMatchObject({ start })
  })

  it("one day is 1 day", async () => {
    const { dialog } = await open("Day off", 1)
    expect(within(dialog).getByRole("button", { name: /· 1 day$/ })).toBeTruthy()
  })
})

describe("a break's name", () => {
  it("typed, then Escape: it's kept", async () => {
    const { user, dialog } = await open("Winter")
    const name = within(dialog).getByRole("textbox", { name: "Name" })
    await user.clear(name)
    await user.type(name, "Winter in Vienna")
    await user.keyboard("{Escape}")
    expect((await waitForSent("vacation_edit")).body).toMatchObject({ name: "Winter in Vienna" })
    await waitFor(async () => expect((await breaks())[0].name).toBe("Winter in Vienna"))
    expect(edits()).toHaveLength(1)
  })

  it("is sent once, however it's left, and not at all when it's as it was or blank", async () => {
    const { user, dialog, unmount } = await open("Spring")
    const name = within(dialog).getByRole("textbox", { name: "Name" })
    await user.type(name, " trip")
    await user.click(within(dialog).getByRole("button", { name: "Done" }))
    await waitForSent("vacation_edit")
    await waitFor(async () => expect((await breaks())[0].name).toBe("Spring trip"))
    expect(edits()).toHaveLength(1)
    unmount()
    const again = await open("Autumn")
    const box = within(again.dialog).getByRole("textbox", { name: "Name" })
    sent.length = 0
    await again.user.clear(box)
    await again.user.keyboard("{Escape}")
    await new Promise((r) => setTimeout(r, 200))
    expect(edits()).toEqual([])
  })

  // 24 Dec, the audit: cleared and left, the box said "Name this break" over "Changes are saved as you make them",
  // while the break kept its name everywhere else
  it("cleared and left, comes back in the box: the break still has it", async () => {
    const { user, dialog } = await open("Summer")
    const name = within(dialog).getByRole("textbox", { name: "Name" }) as HTMLInputElement
    await user.clear(name)
    await user.tab()
    expect(name.value).toBe("Summer")
    await user.clear(name)
    await user.type(name, "  ")
    await user.tab()
    expect(name.value).toBe("Summer")
    expect(edits()).toEqual([])
    await user.clear(name)
    await user.type(name, "Summer away")
    await user.tab()
    await waitForSent("vacation_edit")
    expect(name.value).toBe("Summer away")
    await user.clear(name)
    await user.tab()
    expect(name.value).toBe("Summer away") // the name it has now, not the one it opened with
    expect(edits()).toHaveLength(1)
  })
})

describe("adding a break", () => {
  it("two presses add one", async () => {
    await clear()
    const { user } = await openFriday("/")
    await user.click(await screen.findByRole("button", { name: /^Breaks/ }, { timeout: 15_000 }))
    await user.click(within(await screen.findByRole("dialog", { name: "Breaks" })).getByRole("button", { name: "New break, starting today" }))
    const dialog = await screen.findByRole("dialog", { name: "Add a break" })
    const slow = holdCommand("vacation_add")
    try {
      const add = within(dialog).getByRole("button", { name: "Add break" }) as HTMLButtonElement
      await user.dblClick(add)
      await waitFor(() => expect(add.disabled).toBe(true))
      slow.release()
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Add a break" })).toBeNull())
    } finally {
      slow.restore()
    }
    expect(sent.filter((s) => s.name === "vacation_add")).toHaveLength(1)
    expect(await breaks()).toHaveLength(1)
    expect(screen.queryByText(/already on/)).toBeNull()
    await clear()
  })
})

describe("what a break pauses", () => {
  it("pressing the choice that's on keeps what you picked", async () => {
    const { user, dialog } = await open("Finals")
    await user.click(within(dialog).getByRole("button", { name: /^Every repeating event/ }))
    await user.click(await within(dialog).findByRole("button", { name: "Only what I pick" }))
    await waitForSent("vacation_edit")
    const row = within(dialog).getAllByRole("button", { pressed: false }).find((b) => /repeating$/.test(b.textContent ?? "")) as HTMLElement
    await user.click(row)
    await waitForSent("vacation_edit")
    await waitFor(() => expect(row.getAttribute("aria-pressed")).toBe("true"))
    sent.length = 0
    await user.click(within(dialog).getByRole("button", { name: "Only what I pick" }))
    await new Promise((r) => setTimeout(r, 200))
    expect(edits()).toEqual([])
    expect(row.getAttribute("aria-pressed")).toBe("true")
  })

  it("while you search, there's no Pause all: it would change what isn't shown", async () => {
    const { user, dialog } = await open("Finals")
    await user.click(within(dialog).getByRole("button", { name: /^Every repeating event/ }))
    const find = await within(dialog).findByRole("textbox", { name: "Find a calendar, tag or event" })
    expect(within(dialog).getAllByRole("button", { name: "Pause all" }).length).toBeGreaterThan(0)
    await user.type(find, "e")
    expect(within(dialog).queryByRole("button", { name: "Pause all" })).toBeNull()
    expect(within(dialog).queryByRole("button", { name: "Keep all" })).toBeNull()
  })

  it("calendars that can't be read say so, with Try again", async () => {
    let up = false
    const read = stub("break_choices", () => (up ? undefined : noAnswer()))
    try {
      const { user, dialog } = await open("Finals")
      await user.click(within(dialog).getByRole("button", { name: /^Every repeating event/ }))
      expect(await within(dialog).findByText(/Your calendars couldn’t be read/)).toBeTruthy()
      up = true
      await user.click(within(dialog).getByRole("button", { name: "Try again" }))
      expect(await within(dialog).findByRole("button", { name: "Only what I pick" })).toBeTruthy()
    } finally {
      read.restore()
    }
  })
})

describe("a break day's list", () => {
  it("says it's reading, then that it couldn't, never “Not on a break”", async () => {
    await clear()
    const day = await today()
    await friday.c("vacation_add", { name: "At home", start: day, end: addDays(day, 2), mode: "light" })
    const answer = later<void>()
    let up = false
    const read = stub("vacation_day", () => (up ? undefined : answer.promise.then(noAnswer)))
    try {
      const { user } = await openFriday(`/?view=day&date=${day}`)
      await user.click(await screen.findByRole("button", { name: "Day" }).catch(() => screen.getByRole("radio", { name: "Day" })))
      expect(await screen.findByText("Reading the day’s list…")).toBeTruthy()
      expect(screen.queryByText("Not on a break")).toBeNull()
      answer.give()
      expect(await screen.findByText(/The day’s list couldn’t be read/)).toBeTruthy()
      expect(screen.queryByText("Not on a break")).toBeNull()
      up = true
      await user.click(screen.getByRole("button", { name: "Try again" }))
      expect(await screen.findByText(/^At home · day 1 of 3$/)).toBeTruthy()
    } finally {
      read.restore()
      await clear()
    }
  })
})
