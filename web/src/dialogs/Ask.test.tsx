// @vitest-environment happy-dom
// The Ask window (23 Dec, the audit): a question outlives its window, so whichever window is open when the answer comes
// shows it; another question is asked, not swallowed; the keys work wherever the focus is; what applied by itself is
// taken back once; and in What if, what's applied is said, and taken back, as tried.
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { onePage, refused } from "@/test/onePage"
import { useShell } from "@/shell/ShellContext"
import { whatIf } from "@/whatif/store"
import { AskClaudeDialog } from "./AskClaude"
import { asking } from "./asking"

beforeEach(() => whatIf.stop())
afterEach(() => {
  cleanup()
  const left = asking.get()
  if (left) asking.stop(left.id)
  asking.clear()
  whatIf.stop()
  whatIf.here(false)
  vi.restoreAllMocks()
})

type Action = Partial<Schemas["ProposedAction"]>
const reply = (said: string, actions: Action[] = []) => ({ command_id: null, result: { reply: said, actions: actions.map((a) => ({ sentence: a.command, input: {}, error: null, event: false, ...a })) } })
/** An answer that comes when you say. */
function later<T>() {
  let give!: (said: T) => void
  const promise = new Promise<T>((go) => (give = go))
  return { promise, give }
}

/** The window as the shell shows it: opened by its button, by "See it", or from search with words. */
function Page() {
  const { dialog, setDialog, askClaude } = useShell()
  return (
    <>
      <button onClick={() => askClaude()}>Open Ask</button>
      <button onClick={() => askClaude("free up friday")}>Ask from search</button>
      {dialog === "ask" && <AskClaudeDialog onClose={() => setDialog(null)} />}
    </>
  )
}

function page(answers: Record<string, unknown>, auto = false) {
  let id = 40
  const change = () => ({ command_id: ++id, result: { message: "ok" }, generation: 1 })
  const p = onePage("2026-12-23", <Page />, { settings: { claude: { events_without_asking: auto } }, add: change, edit: change, undo: { command_id: null, result: {} }, ...answers })
  const sent = (name: string) => p.asked.filter((a) => a.name === name)
  return { ...p, user: userEvent.setup(), sent }
}
type User = ReturnType<typeof userEvent.setup>
const box = () => screen.getByRole("textbox", { name: "What you want" }) as HTMLTextAreaElement
const press = (user: User, name: string | RegExp) => user.click(screen.getByRole("button", { name }))
async function ask(user: User, words: string) {
  await press(user, "Open Ask")
  await user.type(box(), words)
  await press(user, "Ask")
}

describe("a question outlives its window", () => {
  it("closed and opened again before the answer, the window shows it when it comes", async () => {
    const slow = later<unknown>()
    const { user } = page({ ask_claude: () => slow.promise })
    await ask(user, "how does my week look")
    await press(user, "Close")
    await press(user, "Open Ask")
    expect(screen.getByText(/^Asking /)).toBeTruthy()
    await act(async () => slow.give(reply("A quiet week ahead.")))
    expect(await screen.findByText("A quiet week ahead.")).toBeTruthy()
    expect(screen.queryByText(/ answered “/)).toBeNull() // it's in front of you
    await press(user, "Close")
    await press(user, "Open Ask")
    expect(screen.queryByText("A quiet week ahead.")).toBeNull() // shown once
  })

  it("an answer that couldn't come says why in the window open then", async () => {
    const slow = later<unknown>()
    const { user } = page({ ask_claude: () => slow.promise })
    await ask(user, "how does my week look")
    await press(user, "Close")
    await press(user, "Open Ask")
    await act(async () => slow.give(refused("The AI isn't set up yet")))
    expect(await screen.findByText("The AI isn't set up yet")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Ask" })).toBeTruthy()
  })

  it("events changed without asking show as done in that window too", async () => {
    const slow = later<unknown>()
    const { user, sent } = page({ ask_claude: () => slow.promise }, true)
    await ask(user, "coffee friday, and a rule")
    await press(user, "Close")
    await press(user, "Open Ask")
    await act(async () => slow.give(reply("Done.", [{ command: "add", sentence: "Add Coffee", event: true }, { command: "rule_add", sentence: "Add a rule" }])))
    expect(await screen.findByText("Done: a change to your calendar")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Apply 1" })).toBeTruthy() // only the rule is left
    expect(sent("add")).toHaveLength(1)
  })

  it("closed until it comes, it says so and opens on it", async () => {
    const slow = later<unknown>()
    const { user } = page({ ask_claude: () => slow.promise })
    await ask(user, "how does my week look")
    await press(user, "Close")
    await act(async () => slow.give(reply("A quiet week ahead.")))
    expect(await screen.findByText(/ answered “how does my week look”/)).toBeTruthy()
    await press(user, "See it")
    expect(await screen.findByText("A quiet week ahead.")).toBeTruthy()
  })
})

describe("another question while one is being answered", () => {
  it("is asked, and takes the first one's place", async () => {
    const { user, sent } = page({ ask_claude: ({ body }: { body: Record<string, unknown> }) => (body.text === "free up friday" ? reply("Friday is free.") : new Promise(() => {})) })
    await ask(user, "how does my week look")
    await press(user, "Close")
    await press(user, "Ask from search")
    expect(box().value).toBe("free up friday")
    expect(screen.queryByText(/^Asking /)).toBeNull() // "Asking… 14s" stood under words never sent
    expect(screen.getByText(/Still answering “how does my week look”/)).toBeTruthy()
    await press(user, "Ask")
    expect(await screen.findByText("Friday is free.")).toBeTruthy()
    expect(sent("ask_claude").map((a) => a.body.text)).toEqual(["how does my week look", "free up friday"])
  })

  it("not asked yet, the first one's answer is there to open, not lost", async () => {
    const slow = later<unknown>()
    const { user } = page({ ask_claude: () => slow.promise })
    await ask(user, "how does my week look")
    await press(user, "Close")
    await press(user, "Ask from search")
    await act(async () => slow.give(reply("A quiet week ahead.")))
    expect(await screen.findByText(/ answered “how does my week look”/)).toBeTruthy()
    expect(screen.queryByText("A quiet week ahead.")).toBeNull() // not under other words
    await press(user, "See it")
    expect(await screen.findByText("A quiet week ahead.")).toBeTruthy()
    expect(box().value).toBe("how does my week look")
  })
})

describe("its keys, wherever the focus is", () => {
  const nowhere = () => act(() => (document.activeElement as HTMLElement).blur()) // as when the pressed button is replaced

  it("Escape closes it and gives the focus back", async () => {
    const { user } = page({ ask_claude: () => new Promise(() => {}) })
    await ask(user, "how does my week look")
    nowhere()
    await user.keyboard("{Escape}")
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(document.activeElement?.textContent).toBe("Open Ask")
  })

  it("⌘↩ asks, and applies what's ticked", async () => {
    const { user, sent } = page({ ask_claude: reply("", [{ command: "add", sentence: "Add Coffee" }]) })
    await press(user, "Open Ask")
    await user.type(box(), "coffee friday")
    nowhere()
    await user.keyboard("{Meta>}{Enter}{/Meta}")
    expect(await screen.findByText("Add Coffee")).toBeTruthy()
    nowhere()
    await user.keyboard("{Meta>}{Enter}{/Meta}")
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    expect(sent("add")).toHaveLength(1)
  })

  it("Tab stays inside, and the box has the focus at first", async () => {
    const { user } = page({})
    await press(user, "Open Ask")
    expect(document.activeElement).toBe(box())
    const dialog = screen.getByRole("dialog")
    for (let i = 0; i < 8; i++) {
      await user.tab()
      expect(dialog.contains(document.activeElement)).toBe(true)
    }
  })
})

describe("taking back what applied by itself", () => {
  const COFFEE = [{ command: "add", sentence: "Add Coffee", event: true }]

  it("goes once, however often it's pressed, and what it made is yours to apply once", async () => {
    const slow = later<unknown>()
    const { user, sent } = page({ ask_claude: reply("", COFFEE), undo: () => slow.promise }, true)
    await ask(user, "coffee friday")
    const undo = await screen.findByRole("button", { name: "Undo the change made" })
    await user.dblClick(undo)
    await act(async () => slow.give({ command_id: null, result: {} }))
    await user.click(await screen.findByRole("button", { name: "Apply 1" }))
    await waitFor(() => expect(sent("add")).toHaveLength(2)) // the first time, and Apply
    expect(sent("undo")).toHaveLength(1)
  })

  it("refused, the change still shows as made, with nothing to apply again", async () => {
    const { user } = page({ ask_claude: reply("", COFFEE), undo: refused("That was undone already") }, true)
    await ask(user, "coffee friday")
    await user.click(await screen.findByRole("button", { name: "Undo the change made" }))
    expect(await screen.findByText("That was undone already")).toBeTruthy()
    expect(screen.getByText("Done: a change to your calendar")).toBeTruthy()
    expect(screen.getByRole("button", { name: /^Apply/ }).hasAttribute("disabled")).toBe(true)
  })

  it("what you untick and tick again runs in its place", async () => {
    const { user, asked } = page({ ask_claude: reply("", [{ command: "add", sentence: "Add Coffee" }, { command: "edit", sentence: "Move the essay" }]) })
    await ask(user, "coffee friday")
    await user.click(await screen.findByRole("button", { name: /Add Coffee/ }))
    await user.click(screen.getByRole("button", { name: /Add Coffee/ }))
    await press(user, "Apply 2")
    await waitFor(() => expect(asked.filter((a) => a.name === "add" || a.name === "edit").map((a) => a.name)).toEqual(["add", "edit"]))
  })
})

describe("in What if", () => {
  const trying = () => act(() => (whatIf.start(), whatIf.here(true)))

  it("Apply says it's in What if, and its Undo takes it out again", async () => {
    const { user, sent } = page({ ask_claude: reply("", [{ command: "add", sentence: "Add Coffee", input: { title: "Coffee" } }]) })
    trying()
    act(() => whatIf.stage("drop", { id: 4 })) // one you tried yourself: stays
    await ask(user, "coffee friday")
    await user.click(await screen.findByRole("button", { name: "Apply 1" }))
    expect(await screen.findByText("Added to What if")).toBeTruthy()
    expect(whatIf.get().changes.map((c) => c.command)).toEqual(["drop", "add"])
    await press(user, "Undo")
    expect(whatIf.get().changes.map((c) => c.command)).toEqual(["drop"])
    expect(await screen.findByText("Taken out of What if")).toBeTruthy()
    expect([...sent("add"), ...sent("undo")]).toEqual([])
  })

  it("some tried and some made says both", async () => {
    const { user, sent } = page({ ask_claude: reply("", [{ command: "add", sentence: "Add Coffee" }, { command: "area_add", sentence: "Add a category" }]), area_add: { command_id: 9, result: {} } })
    trying()
    await ask(user, "coffee friday")
    await user.click(await screen.findByRole("button", { name: "Apply 2" }))
    expect(await screen.findByText("Applied 1 change, 1 more in What if")).toBeTruthy()
    await press(user, "Undo")
    await waitFor(() => expect(sent("undo").map((a) => a.body)).toEqual([{ command_id: 9 }]))
    expect(whatIf.get().changes).toEqual([])
  })

  it("an event changed without asking is tried, not called a change to your calendar", async () => {
    const { user } = page({ ask_claude: reply("", [{ command: "add", sentence: "Add Coffee", event: true }]) }, true)
    trying()
    await ask(user, "coffee friday")
    expect(await screen.findByText("In What if: not on your calendar yet")).toBeTruthy()
    expect(screen.queryByText(/^Changed an event/)).toBeNull()
    await press(user, "Undo the change made")
    expect(whatIf.get().changes).toEqual([])
    expect(await screen.findByRole("button", { name: "Apply 1" })).toBeTruthy()
  })
})
