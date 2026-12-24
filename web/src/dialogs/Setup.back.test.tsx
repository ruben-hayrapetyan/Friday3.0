// @vitest-environment happy-dom
// Setup's last page, where each answer is a way back to its question (24 Dec, the user's answer): that question's gold
// button then says "Back to your week" and goes straight back there, as Back does. It walked on from the question,
// through every one after it, to change a single answer.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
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
const WEEK = "Here's your week."
const BACK = "Back to your week"

/** The first Setup, at its last page: where it was left. */
async function atTheEnd(answers: Partial<Answers> = {}) {
  window.localStorage.setItem("friday-setup", JSON.stringify({ id: "reveal", answers: { ...ANSWERS, ...answers } }))
  const page = onePage("2026-12-24", <SetupDialog onClose={() => {}} />, {
    setup: { done: false, toured: true, answers: ANSWERS, events: {} },
    setup_save: { result: { message: "Saved" }, command_id: 1 },
  })
  const user = userEvent.setup()
  await title(WEEK)
  const saved = () => page.asked.filter((a) => a.name === "setup_save").map((a) => a.body as unknown as Answers)
  return { user, saved }
}
const title = (name: string) => screen.findByRole("heading", { name })
const button = (name: string | RegExp) => screen.getByRole("button", { name })
const kept = () => JSON.parse(window.localStorage.getItem("friday-setup") ?? "null") as { id: string; answers: Answers }

describe("an answer pressed on the last page", () => {
  it("says it can be pressed", async () => {
    await atTheEnd()
    expect(screen.getByText("Press an answer to change it.")).toBeTruthy()
  })

  it.each([
    [/^Up /, "When do you usually get up?"],
    [/^Bed /, "When do you go to bed?"],
    [/^Work /, "How much work fits in a normal day?"],
    [/^Heavy days /, "And when deadlines pile up?"],
    [/^Focus /, "How long can you work in one go?"],
    [/^Done /, "An essay's due Friday at 5pm. When do you want it done?"],
    [/^Evenings free /, "How much of each evening stays yours?"],
    [/^Weekends free /, "And of each weekend day?"],
    [/^Morning brief /, "Want a morning brief?"],
    [/^In school /, "Are you in school?"],
  ])("%s opens its question, whose gold button goes straight back; so does Back", async (badge, question) => {
    const { user } = await atTheEnd()
    for (const way of [BACK, "Back"]) {
      await user.click(button(badge))
      await title(question)
      expect(screen.queryByRole("button", { name: "Next stop" })).toBeNull()
      await user.click(button(way))
      await title(WEEK)
      expect(screen.queryByRole("button", { name: BACK })).toBeNull() // the walk goes on from here as before
      expect(button("Continue")).toBeTruthy()
    }
  })

  it("Return goes back too, with the answer you gave", async () => {
    const { user, saved } = await atTheEnd()
    await user.click(button(/^Morning brief /))
    await user.click(within(await screen.findByRole("radiogroup", { name: "Morning brief" })).getByRole("radio", { name: /^No thanks/ }))
    act(() => (document.activeElement as HTMLElement).blur())
    await user.keyboard("{Enter}")
    await title(WEEK)
    expect(button("Morning brief no")).toBeTruthy()
    await user.click(button("Continue"))
    await user.click(await screen.findByRole("button", { name: "Start planning" }))
    await waitFor(() => expect(saved()).toHaveLength(1))
    expect(saved()[0]).toMatchObject({ brief: false, normal_hours: 6 })
  })

  it("asks about heavy days first when a normal day is now past the most one could take", async () => {
    const { user } = await atTheEnd()
    await user.click(button(/^Work /))
    screen.getByRole("slider", { name: "On a normal day" }).focus()
    await user.keyboard("{End}") // 12 hours, and a heavy day was 10
    await user.click(button(BACK))
    await title("And when deadlines pile up?")
    expect(screen.getByRole("slider", { name: "At most, on a heavy day" }).getAttribute("aria-valuenow")).toBe("12")
    await user.click(button(BACK)) // asked once: then straight back
    await title(WEEK)
    expect(button("Work 12h")).toBeTruthy()
    expect(button("Heavy days up to 12h")).toBeTruthy()
  })

  it("doesn't ask about heavy days when they're still longer than a normal one", async () => {
    const { user } = await atTheEnd()
    await user.click(button(/^Work /))
    screen.getByRole("slider", { name: "On a normal day" }).focus()
    await user.keyboard("{ArrowRight>2/}") // by half hours
    await user.click(button(BACK))
    await title(WEEK)
    expect(button("Work 7h")).toBeTruthy()
  })

  it("quit at that question, Setup opens again at the last page, with the answer", async () => {
    const { user } = await atTheEnd()
    await user.click(button(/^Morning brief /))
    await user.click(within(await screen.findByRole("radiogroup", { name: "Morning brief" })).getByRole("radio", { name: /^No thanks/ }))
    await waitFor(() => expect(kept()).toMatchObject({ id: "reveal", answers: { brief: false } }))
  })

  it("a question reached by walking still goes on to the next", async () => {
    const { user } = await atTheEnd()
    await user.click(button("Back"))
    await title("Where are your classes and deadlines now?")
    await user.click(button("Next stop"))
    await title(WEEK)
  })
})
