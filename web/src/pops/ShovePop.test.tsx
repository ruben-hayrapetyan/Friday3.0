// @vitest-environment happy-dom
// Shove with Friday's answers given to it (23 Dec, the audit): must-dos kept that fill the time, times past midnight,
// and the panel closed before Friday has answered.
import { cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { act } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { onePage, refused } from "@/test/onePage"
import { useShell } from "@/shell/ShellContext"
import { whatIf } from "@/whatif/store"
import { PacePop } from "./PacePop"
import { ShovePop } from "./ShovePop"

const answer = (result: object) => ({ result: { created: [], must_do: [], message: null, day: null, ...result }, command_id: 7, generation: 0 })
const ASKS = answer({ must_do: [{ item_id: 3, title: "Essay", extra_late_hours: 1, planned_hours_in_range: 1 }], message: "Clearing that would make these later: Essay (+1 h)" })
const Open = () => (useShell().pop === "shove" ? <ShovePop /> : null)

const clock = (day: string, time: string) => vi.setSystemTime(new Date(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, Number(day.slice(8)), Number(time.slice(0, 2)), Number(time.slice(3))))
beforeEach(() => void vi.useFakeTimers({ toFake: ["Date"] }))
afterEach(() => (cleanup(), vi.useRealTimers(), vi.restoreAllMocks()))

function shove(today: string, answers: Record<string, unknown> = {}) {
  const page = onePage(today, <Open />, { shove: answer({}), ...answers })
  act(() => page.shell().setPop("shove"))
  return { ...page, user: userEvent.setup(), sent: () => page.asked.filter((a) => a.name === "shove").map((a) => a.body) }
}

describe("must-dos kept that fill the time", () => {
  it("ends there, saying nothing was cleared (it asked the same again, and the second press cleared it all the same)", async () => {
    clock("2026-11-12", "10:00")
    const said = "All of that time is must-dos, so nothing was cleared"
    const { user, sent } = shove("2026-11-12", { shove: ({ body }: { body: { decision?: string } }) => (body.decision === "keep_must_dos" ? answer({ must_do: ASKS.result.must_do, message: said }) : ASKS) })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await user.click(await screen.findByRole("button", { name: "Keep must-dos" }))
    expect(await screen.findByText(said)).toBeTruthy()
    expect(screen.queryByText(/This time holds work/)).toBeNull()
    expect(screen.queryByText("Shoved")).toBeNull()
    expect(screen.queryByText(/striped on the calendar/)).toBeNull()
    expect(sent().map((b) => b.decision)).toEqual(["ask", "keep_must_dos"])
    await user.click(screen.getByRole("button", { name: "Back" })) // to choose another time
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
  })
})

describe("times past midnight", () => {
  const button = () => screen.getAllByRole("button", { name: "Shove" })[1] as HTMLButtonElement
  const times = async (user: ReturnType<typeof userEvent.setup>, from: string, to: string) => {
    for (const [name, typed] of [["From", from], ["To", to]] as const) {
      await user.clear(screen.getByRole("textbox", { name }))
      await user.type(screen.getByRole("textbox", { name }), `${typed}{Tab}`)
    }
  }

  it("late in the evening, the times it opens with are fine", async () => {
    clock("2026-11-12", "23:10")
    const { user, sent } = shove("2026-11-12")
    expect(screen.queryByText("The end comes after the start")).toBeNull()
    await user.click(button())
    await waitFor(() => expect(sent()).toEqual([{ range: "23:15-00:15 +0d", decision: "ask" }]))
  })

  it("after midnight, Today is still tonight", async () => {
    clock("2026-11-13", "00:20")
    const { user, sent } = shove("2026-11-12") // the planning day runs until 4am
    expect(screen.queryByText("That day has ended")).toBeNull()
    await user.click(button())
    await waitFor(() => expect(sent()).toEqual([{ range: "00:30-01:30 +0d", decision: "ask" }]))
  })

  it("an evening to midnight or into the night, tonight or another day's", async () => {
    clock("2026-11-12", "15:00")
    const { user, sent } = shove("2026-11-12", { shove: ASKS })
    await times(user, "10pm", "12am")
    await user.click(button())
    await waitFor(() => expect(sent().at(-1)).toMatchObject({ range: "22:00-00:00 +0d" }))
    await user.click(await screen.findByRole("button", { name: "Back" }))
    await times(user, "12:30am", "2am") // tonight, once it's past midnight
    await user.click(button())
    await waitFor(() => expect(sent().at(-1)).toMatchObject({ range: "00:30-02:00 +1d" }))
  })

  it("a real mistake is still said: an end before its start, by day or past the night's end", async () => {
    clock("2026-11-12", "13:00")
    const { user } = shove("2026-11-12")
    for (const [from, to] of [["3pm", "2pm"], ["10pm", "6am"], ["3pm", "3pm"]]) {
      await times(user, from, to)
      expect(screen.getByText("The end comes after the start")).toBeTruthy()
      expect(button().disabled).toBe(true)
    }
    await times(user, "9am", "10am")
    expect(screen.getByText("That time has passed")).toBeTruthy()
  })
})

describe("closed while Friday works", () => {
  const closedOn = async (out: unknown) => {
    clock("2026-11-12", "10:00")
    let go: (value: unknown) => void = () => {}
    const page = shove("2026-11-12", { shove: () => new Promise((r) => (go = r)), undo: { result: { message: "Undone" }, command_id: 8, generation: 0 } })
    await page.user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await waitFor(() => expect(page.sent()).toHaveLength(1))
    act(() => page.shell().setPop(null))
    await act(async () => go(out))
    return page
  }

  it("says what it needs to know, and opens again on the question", async () => {
    const { user } = await closedOn(ASKS)
    const toast = (await screen.findByText(/Clearing that would make these later: Essay/)).parentElement as HTMLElement
    await user.click(within(toast).getByRole("button", { name: "Choose" }))
    expect(await screen.findByText("This time holds work that would then be late:")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Back" }))
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
  })

  it("says what it cleared, with Undo", async () => {
    const { user, asked } = await closedOn(answer({ created: [42], message: "Cleared today 10–11am", day: "2026-11-12" }))
    const toast = (await screen.findByText("Cleared today 10–11am")).parentElement as HTMLElement
    await user.click(within(toast).getByRole("button", { name: "Undo" }))
    await waitFor(() => expect(asked.filter((a) => a.name === "undo").map((a) => a.body)).toEqual([{ command_id: 7 }]))
  })

  it("asked once, isn't asked again the next time it's opened", async () => {
    const { user, shell } = await closedOn(ASKS)
    await user.click(await screen.findByRole("button", { name: "Choose" }))
    await screen.findByText("This time holds work that would then be late:")
    act(() => shell().setPop(null))
    act(() => shell().setPop("shove"))
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
  })
})

describe("closed while Friday works, and opened again", () => {
  // 24 Dec, the audit: with the panel open again, Choose in the toast did nothing, and the question came up the next time
  // Shove was opened
  it("Choose shows the question in the panel that's open, once", async () => {
    clock("2026-11-12", "10:00")
    let go: (value: unknown) => void = () => {}
    const { user, shell, sent } = shove("2026-11-12", { shove: () => new Promise((r) => (go = r)) })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await waitFor(() => expect(sent()).toHaveLength(1))
    act(() => shell().setPop(null))
    act(() => shell().setPop("shove"))
    await act(async () => go(ASKS))
    await user.click(await screen.findByRole("button", { name: "Choose" }))
    expect(await screen.findByText("This time holds work that would then be late:")).toBeTruthy()
    act(() => shell().setPop(null))
    act(() => shell().setPop("shove"))
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
  })
})

// 24 Dec, the audit: in What if, "Nothing cleared" / "In What if", over a shove that was being tried; pressed again, it
// was tried twice
describe("in What if", () => {
  afterEach(() => (whatIf.stop(), whatIf.here(false)))
  const tryShove = (answers: Record<string, unknown> = {}) => {
    clock("2026-11-12", "10:00")
    act(() => (whatIf.start(), whatIf.here(true)))
    const page = shove("2026-11-12", { whatif_shove: { must_do: [], nothing: null }, ...answers })
    return { ...page, asks: () => page.asked.filter((a) => a.name === "whatif_shove").map((a) => a.body) }
  }
  const tried = () => whatIf.get().changes.map((c) => c.input)
  const LAB = { must_do: [{ item_id: 3, title: "Lab report", extra_late_hours: 2, planned_hours_in_range: 2 }], nothing: null }
  it("the shove is tried, and the panel closes: the calendar and What if's own panel show it", async () => {
    const { user, shell, sent } = tryShove()
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await waitFor(() => expect(shell().pop).toBeNull())
    expect(whatIf.get().changes).toEqual([{ command: "shove", input: { range: "1h", decision: "ask" } }])
    expect([sent(), screen.queryByText("Nothing cleared"), screen.queryByText("In What if")]).toEqual([[], null, null])
  })

  // 24 Dec, the user's answer: a shove that would make work late was tried as "Shove anyway", with nothing asked
  it("asks what the real one asks, of the week being tried, before it's tried; what you choose is tried", async () => {
    for (const [name, decision] of [["Keep must-dos", "keep_must_dos"], ["Shove anyway", "shove_anyway"]]) {
      const { user, shell, sent, asks } = tryShove({ whatif_shove: ({ body }: { body: { decision: string } }) => (body.decision === "ask" ? LAB : { ...LAB, nothing: null }) })
      const earlier = whatIf.stage("add", { text: "coffee 4pm" })
      await user.click(screen.getByRole("button", { name: /^Next hour/ }))
      expect(await screen.findByText("This time holds work that would then be late:")).toBeTruthy()
      expect(screen.getByText("Lab report")).toBeTruthy()
      expect(screen.getByText("+2 h late")).toBeTruthy()
      expect(asks()).toEqual([{ changes: [earlier], range: "1h", decision: "ask" }])
      expect(tried(), "nothing tried yet").toHaveLength(1)
      await user.click(screen.getByRole("button", { name }))
      await waitFor(() => expect(shell().pop).toBeNull())
      expect(tried().slice(1)).toEqual([{ range: "1h", decision }])
      expect(sent(), "nor made").toEqual([])
      cleanup()
      whatIf.stop()
    }
  })

  it("Back goes to the times, with nothing tried", async () => {
    const { user } = tryShove({ whatif_shove: LAB })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await user.click(await screen.findByRole("button", { name: "Back" }))
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
    expect(tried()).toEqual([])
  })

  it("must-dos kept that fill the time: nothing to try, and it says so", async () => {
    const said = "All of that time is must-dos, so nothing was cleared"
    const { user } = tryShove({ whatif_shove: ({ body }: { body: { decision: string } }) => (body.decision === "ask" ? LAB : { ...LAB, nothing: said }) })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await user.click(await screen.findByRole("button", { name: "Keep must-dos" }))
    expect(await screen.findByText(said)).toBeTruthy()
    expect(tried()).toEqual([])
    await user.click(screen.getByRole("button", { name: "Back" }))
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
  })

  it("closed before it could ask, it says so, and Choose asks", async () => {
    let go: (value: unknown) => void = () => {}
    const { user, shell } = tryShove({ whatif_shove: () => new Promise((r) => (go = r)) })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    act(() => shell().setPop(null))
    await act(async () => go(LAB))
    const toast = (await screen.findByText("Clearing that would make these later: Lab report (+2 h)")).parentElement as HTMLElement
    expect(tried()).toEqual([])
    await user.click(within(toast).getByRole("button", { name: "Choose" }))
    await user.click(await screen.findByRole("button", { name: "Shove anyway" }))
    await waitFor(() => expect(tried()).toEqual([{ range: "1h", decision: "shove_anyway" }]))
  })

  it("What if left while it asks: the question goes with it, and nothing is made", async () => {
    const { user, sent } = tryShove({ whatif_shove: LAB })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    await screen.findByRole("button", { name: "Shove anyway" })
    act(() => whatIf.stop())
    expect(screen.queryByRole("button", { name: "Shove anyway" })).toBeNull()
    expect(screen.getByRole("button", { name: /^Next hour/ })).toBeTruthy()
    expect(sent()).toEqual([])
  })

  it("refused, it says why and tries nothing", async () => {
    const { user } = tryShove({ whatif_shove: () => refused("That day has ended") })
    await user.click(screen.getByRole("button", { name: /^Next hour/ }))
    expect(await screen.findByText("That day has ended")).toBeTruthy()
    expect(tried()).toEqual([])
  })
})

describe("the Pace panel in a short window", () => {
  it("scrolls, as Shove's does, so Apply is within reach", async () => {
    onePage("2026-11-12", <PacePop />, { paces: { paces: { Easy: {}, Normal: {}, Push: {} }, now_label: "Normal", weekly: {} } })
    const panel = (await screen.findByRole("button", { name: "Apply pace" })).closest(".fr-float") as HTMLElement
    expect(panel.style.maxHeight).toBe("calc(100% - 72px)")
    expect(panel.style.overflowY).toBe("auto")
    expect(panel.classList.contains("fr-scroll-column")).toBe(true) // its rows keep their height
  })
})
