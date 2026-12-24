// @vitest-environment happy-dom
// Setup's answers as you give them (23 Dec, the audit): a value typed or dragged counts once it's finished, one answer
// never changes another on the way, the weekend keeps its own times, and what you've answered isn't lost by closing.
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Count } from "./onboard/Visuals"
import { type Answers, SetupDialog } from "./Setup"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

const ANSWERS: Answers = {
  wake: "07:00",
  bedtime: "23:00",
  weekend_wake: "09:00",
  weekend_bedtime: "23:00",
  normal_hours: 6,
  most_hours: 10,
  focus_hours: 3,
  evening_free: 2,
  evening_from: "18:00",
  weekend_free: 4,
  finish_early_days: 1,
  brief: true,
  school: true,
  calendars: [],
}

/** Setup on a page: one question alone (`only`), or all of it; `done` false is the first time Friday opens. */
function setup({ only = null, done = true, answers = {} }: { only?: string | null; done?: boolean; answers?: Partial<Answers> } = {}) {
  const closed = vi.fn()
  const page = onePage("2026-12-23", <SetupDialog only={only} onClose={closed} />, {
    setup: { done, toured: true, answers: { ...ANSWERS, ...answers }, events: {} },
    setup_save: { result: { message: "Saved" }, command_id: 1 },
  })
  const saved = () => page.asked.filter((a) => a.name === "setup_save").map((a) => a.body as unknown as Answers)
  return { ...page, user: userEvent.setup(), closed, saved }
}
const title = (name: string | RegExp) => screen.findByRole("heading", { name })
const press = (user: ReturnType<typeof userEvent.setup>, name: string | RegExp) => user.click(screen.getByRole("button", { name }))
const on = (user: ReturnType<typeof userEvent.setup>) => press(user, /^(Start walking|Next stop|Continue)$/)
const slider = (name: string) => screen.getByRole("slider", { name })
const amount = (name: string) => Number(slider(name).getAttribute("aria-valuenow"))
const radio = (group: string, name: RegExp | string) => within(screen.getByRole("radiogroup", { name: group })).getByRole("radio", { name })

describe("a heavy day's limit and a normal day", () => {
  it("typing 10.5h one key at a time leaves the normal day alone", async () => {
    const { user, saved } = setup({ only: "heavy" })
    await title("And when deadlines pile up?")
    await press(user, "Type an amount")
    await user.type(screen.getByRole("textbox", { name: "At most, typed" }), "10.5h") // "1" was taken as an answer
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ normal_hours: 6, most_hours: 10.5 })
  })

  it("the bar moved below the normal day and back leaves it alone too", async () => {
    const { user, saved } = setup({ only: "heavy" })
    await title("And when deadlines pile up?")
    slider("At most, on a heavy day").focus()
    await user.keyboard("{PageDown>6/}")
    expect(amount("At most, on a heavy day")).toBe(4)
    await user.keyboard("{PageUp>6/}")
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ normal_hours: 6, most_hours: 10 })
  })

  it("left below the normal day, the normal day is no more than it", async () => {
    const { user, saved } = setup({ only: "heavy" })
    await title("And when deadlines pile up?")
    slider("At most, on a heavy day").focus()
    await user.keyboard("{PageDown>6/}")
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ normal_hours: 4, most_hours: 4 })
  })

  it("a normal day moved past the limit and back leaves the limit", async () => {
    const { user, saved } = setup({ only: "work" })
    await title("How much work fits in a normal day?")
    slider("On a normal day").focus()
    await user.keyboard("{End}")
    expect(amount("On a normal day")).toBe(12)
    await user.keyboard("{PageDown>5/}")
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ normal_hours: 7, most_hours: 10 })
  })

  it("a normal day left past the limit raises it, on the way to the next question", async () => {
    const { user } = setup()
    await title("Fit Friday to your week again.")
    await on(user)
    await on(user)
    await on(user)
    await title("How much work fits in a normal day?")
    slider("On a normal day").focus()
    await user.keyboard("{End}")
    await on(user)
    await title("And when deadlines pile up?")
    expect(amount("At most, on a heavy day")).toBe(12)
  })
})

describe("an amount past the end of its bar", () => {
  // 24 Dec, the audit: 14h typed for a normal day, and the right arrow lowered it to 12
  it.each([["{ArrowRight}", 14], ["{PageUp}", 14], ["{End}", 14], ["{ArrowLeft}", 13.5], ["{PageDown}", 13], ["{Home}", 1]])("%s: %s", async (key, to) => {
    const { user } = setup({ only: "work", answers: { normal_hours: 14, most_hours: 14 } })
    await title("How much work fits in a normal day?")
    slider("On a normal day").focus()
    await user.keyboard(key)
    expect(amount("On a normal day")).toBe(to)
  })
})

describe("an amount you type counts when it's finished", () => {
  const box = (name: string) => screen.getByRole("textbox", { name }) as HTMLInputElement
  /** Typed over what's in the box. */
  const over = (user: ReturnType<typeof setup>["user"], name: string, text: string) => user.type(box(name), text, { initialSelectionStart: 0, initialSelectionEnd: box(name).value.length })

  it("changes nothing until Return, or leaving the box", async () => {
    const { user } = setup({ only: "work" })
    await title("How much work fits in a normal day?")
    await press(user, "Type an amount")
    await user.type(box("A normal day, typed"), "9")
    expect(amount("On a normal day")).toBe(6)
    await user.keyboard("{Enter}")
    expect(amount("On a normal day")).toBe(9)
    expect(box("A normal day, typed").value).toBe("9h") // the box keeps the one you gave it
    await over(user, "A normal day, typed", "7.5h")
    await user.tab()
    expect(amount("On a normal day")).toBe(7.5)
  })

  it("one that can't be read or is too much says so as it's typed, and leaves what was there", async () => {
    const { user, saved } = setup({ only: "work" })
    await title("How much work fits in a normal day?")
    await press(user, "Type an amount")
    await user.type(box("A normal day, typed"), "30h") // the "3" on the way was kept
    expect(screen.getByText("Between 1h and 16h")).toBeTruthy()
    await user.keyboard("{Enter}")
    expect([amount("On a normal day"), box("A normal day, typed").value]).toEqual([6, ""])
    await user.type(box("A normal day, typed"), "30h")
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0].normal_hours).toBe(6)
  })

  it("Escape puts back what was there, and Setup stays", async () => {
    const { user, closed } = setup({ only: "focus", answers: { focus_hours: 5 } })
    await title("How long can you work in one go?")
    expect(box("Longest stretch, typed").value).toBe("5h")
    await over(user, "Longest stretch, typed", "2{Escape}")
    expect(box("Longest stretch, typed").value).toBe("5h")
    await user.tab()
    expect(box("Longest stretch, typed").value).toBe("5h")
    expect(closed).not.toHaveBeenCalled()
  })

  it("the box reads what it writes: 4 days early", async () => {
    const { user, saved } = setup({ only: "deadline", answers: { finish_early_days: 5 } })
    await title(/When do you want it done/)
    expect(box("Days early, typed").value).toBe("5 days early")
    await over(user, "Days early, typed", "4 days early")
    expect(screen.queryByText(/Type it like/)).toBeNull()
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0].finish_early_days).toBe(4)
  })

  it("a card picked after a bad entry clears it, and its message", async () => {
    const { user } = setup({ only: "deadline", answers: { finish_early_days: 5 } })
    await title(/When do you want it done/)
    await over(user, "Days early, typed", "20")
    expect(screen.getByText(/^Between/)).toBeTruthy()
    await user.click(radio("Finish work", /^A day early/))
    expect(screen.queryByText(/^Between/)).toBeNull()
    expect(box("Days early, typed").value).toBe("")
  })
})

describe("the weekend's own times", () => {
  it("a weekday time stepped through the weekend's leaves the weekend's", async () => {
    const { user, saved } = setup({ only: "wake", answers: { wake: "08:45", weekend_wake: "09:00" } })
    await title("When do you usually get up?")
    await press(user, "Up at, a quarter hour later") // 9:00, as the weekend's
    await press(user, "Up at, a quarter hour later")
    expect(radio("Up at on weekends", "Later").getAttribute("aria-checked")).toBe("true")
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ wake: "09:15", weekend_wake: "09:00" })
  })

  it("the same for bed, and Same joins them again", async () => {
    const { user, saved } = setup({ only: "bed", answers: { bedtime: "23:45", weekend_bedtime: "00:00" } })
    await title("When do you go to bed?")
    await press(user, "Bed at, a quarter hour later")
    await press(user, "Bed at, a quarter hour later") // 12:15am; the weekend's still midnight
    await user.click(radio("Bed at on weekends", "Same"))
    await press(user, "Bed at, a quarter hour later")
    await press(user, "Save")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ bedtime: "00:30", weekend_bedtime: "00:30" })
  })
})

describe("leaving Setup part way", () => {
  /** Setup again, with the answer to one question changed. */
  async function changed() {
    const page = setup()
    await title("Fit Friday to your week again.")
    await on(page.user)
    await title("Are you in school?")
    await page.user.click(radio("In school", /^No/))
    return page
  }

  it("with nothing changed, Close closes", async () => {
    const { user, closed, saved } = setup()
    await title("Fit Friday to your week again.")
    await press(user, "Close")
    expect(closed).toHaveBeenCalledOnce()
    expect(saved()).toEqual([])
  })

  it("with an answer changed, Close asks, and Save saves it", async () => {
    const { user, closed, saved } = await changed()
    await press(user, "Close")
    await title("Save what you changed?")
    expect(closed).not.toHaveBeenCalled()
    await press(user, "Save")
    await waitFor(() => expect(closed).toHaveBeenCalledOnce())
    expect(saved()[0]).toMatchObject({ school: false })
  })

  it("Escape asks too; Escape again, or Back, is where you were, and Don't save leaves them as they were", async () => {
    const { user, closed, saved } = await changed()
    act(() => (document.activeElement as HTMLElement).blur())
    await user.keyboard("{Escape}")
    await title("Save what you changed?")
    await user.keyboard("{Escape}")
    await title("Are you in school?")
    expect(radio("In school", /^No/).getAttribute("aria-checked")).toBe("true")
    await press(user, "Close")
    await press(user, "Back")
    await title("Are you in school?")
    await press(user, "Close")
    await press(user, "Don't save")
    expect(closed).toHaveBeenCalledOnce()
    expect(saved()).toEqual([])
  })

  it("one question's Cancel stays a plain Cancel", async () => {
    const { user, closed, saved } = setup({ only: "brief" })
    await title("Want a morning brief?")
    await user.click(radio("Morning brief", /^No thanks/))
    await press(user, "Cancel")
    expect(closed).toHaveBeenCalledOnce()
    expect(saved()).toEqual([])
  })
})

describe("Friday closed or reloaded before the last question, the first time", () => {
  it("opens where you were, with your answers", async () => {
    const { user, unmount } = setup({ done: false })
    await title("Let's walk through your week.")
    await on(user)
    await user.click(radio("In school", /^No/))
    await on(user)
    await title("When do you usually get up?")
    await user.click(radio("Up at: the usual times", "8am"))
    unmount()
    const again = setup({ done: false })
    await title("When do you usually get up?")
    expect(radio("Up at: the usual times", "8am").getAttribute("aria-checked")).toBe("true")
    await press(again.user, "Skip")
    await waitFor(() => expect(again.saved()).toHaveLength(1))
    expect(again.saved()[0]).toMatchObject({ school: false, wake: "08:00", weekend_wake: "09:00", focus_hours: 3 })
  })

  it("starts afresh once they're saved", async () => {
    const { user, unmount, closed } = setup({ done: false })
    await title("Let's walk through your week.")
    await on(user)
    await press(user, "Skip")
    await waitFor(() => expect(closed).toHaveBeenCalledOnce())
    unmount()
    expect(window.localStorage.length).toBe(0)
  })

  it("keeps the calendars you chose for, and asks about ones found since", async () => {
    const calendars = (...names: string[]) => names.map((name) => ({ name, shown: true, busy: true }))
    window.localStorage.setItem("friday-setup", JSON.stringify({ id: "calendars", answers: { ...ANSWERS, calendars: [{ name: "Home", shown: false, busy: false }, { name: "Gone", shown: true, busy: true }] } }))
    const { user, saved } = setup({ done: false, answers: { calendars: calendars("Home", "Classes") } })
    await title("What should Friday do with each calendar?")
    await press(user, "Skip")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0].calendars).toEqual([{ name: "Home", shown: false, busy: false }, { name: "Classes", shown: true, busy: true }])
  })

  it("nothing kept that reads wrong stops it", async () => {
    window.localStorage.setItem("friday-setup", '{"id":"gone","answers":{"wake":7,"most_hours":"lots"}')
    setup({ done: false })
    await title("Let's walk through your week.")
    cleanup()
    window.localStorage.setItem("friday-setup", '{"id":"gone","answers":{"wake":7,"most_hours":"lots","brief":false}}')
    const { user, saved } = setup({ done: false })
    await title("Let's walk through your week.")
    await press(user, "Skip")
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ wake: "07:00", most_hours: 10, brief: false })
  })

  it("is nothing to a Setup gone through again", async () => {
    window.localStorage.setItem("friday-setup", JSON.stringify({ id: "wake", answers: { ...ANSWERS, wake: "10:00" } }))
    const { user, closed } = setup()
    await title("Fit Friday to your week again.")
    await press(user, "Close")
    expect(closed).toHaveBeenCalledOnce()
  })
})

describe("Tab", () => {
  it("stays in Setup, which covers the page", async () => {
    const outside = document.createElement("button")
    document.body.append(outside)
    const { user } = setup({ only: "brief" })
    await title("Want a morning brief?")
    const box = screen.getByRole("dialog")
    for (let i = 0; i < 12; i++) {
      await user.tab()
      expect(box.contains(document.activeElement)).toBe(true)
    }
    await user.tab({ shift: true })
    expect(box.contains(document.activeElement)).toBe(true)
    outside.remove()
  })
})

describe("the sleep at the end", () => {
  it("is the night's own length, not the nearest half hour", async () => {
    const { user } = setup({ answers: { wake: "07:30", bedtime: "23:45" } })
    await title("Fit Friday to your week again.")
    for (let i = 0; i < 20 && !screen.queryByRole("heading", { name: "Here's your week." }); i++) await on(user)
    expect(await screen.findByText("7h 45m", {}, { timeout: 4000 })).toBeTruthy()
  })

  it.each([[7.75, "7.75h"], [8.25, "8.25h"], [8, "8h"], [18.5, "18.5h"]])("%s counts up to itself", async (to, said) => {
    const { container } = render(<Count to={to} ms={20} suffix="h" />)
    await waitFor(() => expect(container.textContent).toBe(said))
  })
})
