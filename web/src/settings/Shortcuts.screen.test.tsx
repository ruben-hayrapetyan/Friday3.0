// Settings → Shortcuts (21 Dec, approved: UI/shortcuts/index.html; the user's recording of 20 Dec): every shortcut in
// one place, changed with a click and the new keys; a clash with Friday's own asks to swap; Esc lets it be; Friday's
// all back with one click. In the Mac app the keys from any app too, never a plain key, the Mac app told at once, and
// one it couldn't take says why.
import { screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { friday, openFriday, sent, waitForSent } from "@/test/friday"
import { answer, answered } from "./screen.test.helpers"

const FRIDAYS = { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} }
const kept = async () => (await friday.q<{ shortcuts: typeof FRIDAYS }>("settings")).shortcuts
const row = (action: string) => document.querySelector(`[data-shortcut="${action}"]`) as HTMLElement
const undo: (() => void)[] = []

afterEach(async () => {
  undo.splice(0).forEach((u) => u())
  delete (window as unknown as { webkit?: unknown }).webkit
  await friday.c("settings_set", { key: "shortcuts", value: FRIDAYS })
})

describe("the in-app keys", () => {
  it("change with a click and the new key", async () => {
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("button", { name: "Change Add a to-do" }))
    expect(within(row("quickAdd")).getByRole("status").textContent).toContain("Press the new keys")
    await user.keyboard("q")
    expect((await waitForSent("settings_set")).body).toMatchObject({ key: "shortcuts", value: { keys: { quickAdd: "q" } } })
    await waitFor(async () => expect((await kept()).keys).toEqual({ quickAdd: "q" }))
    await waitFor(() => expect(within(row("quickAdd")).getByText("Q")).toBeTruthy())
  })

  it("one Friday already uses asks to swap", async () => {
    const { user } = await openFriday("/settings/shortcuts")
    sent.length = 0
    await user.click(await screen.findByRole("button", { name: "Change 3 days" }))
    await user.keyboard("w")
    expect(within(row("three")).getByText("W is Week already: swap them, or pick another.")).toBeTruthy()
    expect(sent.filter((s) => s.name === "settings_set")).toEqual([])
    await user.click(within(row("three")).getByRole("button", { name: "Swap 3 days and Week" }))
    await waitFor(async () => expect((await kept()).keys).toEqual({ three: "w", week: "3" }))
  })

  it("one that stays as it is is refused with its name, and the next keys are waited for (22 Dec)", async () => {
    const { user } = await openFriday("/settings/shortcuts")
    sent.length = 0
    await user.click(await screen.findByRole("button", { name: "Change Day" }))
    await user.keyboard("{Enter}")
    expect(within(row("day")).getByText("Enter is “Open the selected block's to-do”, which stays: press another.")).toBeTruthy()
    expect(sent.filter((s) => s.name === "settings_set")).toEqual([])
    await user.keyboard("x")
    await waitFor(async () => expect((await kept()).keys).toEqual({ day: "x" }))
  })

  it("a swap that would give the other a key it can't have isn't offered (22 Dec)", async () => {
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("button", { name: "Change 3 days" }))
    await user.keyboard("n") // Add a to-do's: it'd get 3, which the Inbox answers with
    expect(within(row("three")).getByText("N is Add a to-do already: pick another.")).toBeTruthy()
    expect(within(row("three")).queryByRole("button", { name: /^Swap/ })).toBeNull()
    await user.click(within(row("three")).getByRole("button", { name: "Pick another for 3 days" }))
    await user.keyboard("y")
    await waitFor(async () => expect((await kept()).keys).toEqual({ three: "y" }))
  })

  it("Esc lets it be, and Friday's all come back with one click", async () => {
    await friday.c("settings_set", { key: "shortcuts", value: { ...FRIDAYS, keys: { shove: "x" } } })
    const { user } = await openFriday("/settings/shortcuts")
    sent.length = 0
    await user.click(await screen.findByRole("button", { name: "Change Change pace" }))
    await user.keyboard("{Escape}")
    expect(within(row("pace")).queryByRole("status")).toBeNull()
    expect(sent.filter((s) => s.name === "settings_set")).toEqual([])
    await user.click(screen.getByRole("button", { name: "Put back Friday’s shortcuts" }))
    await waitFor(async () => expect((await kept()).keys).toEqual({}))
  })

  it("the keys from any app show only in Friday's Mac app", async () => {
    await openFriday("/settings/shortcuts")
    expect(await screen.findByRole("button", { name: "Change Add a to-do" })).toBeTruthy()
    expect(screen.queryByText("From any app")).toBeNull()
  })
})

describe("the keys from any app, in the Mac app", () => {
  const macApp = () => {
    const postMessage = vi.fn()
    ;(window as unknown as { webkit: unknown }).webkit = { messageHandlers: { friday: { postMessage } } }
    return postMessage
  }

  it("ones your Mac doesn't use, each changed, never a plain key, the Mac app told at once", async () => {
    const told = macApp()
    const { user } = await openFriday("/settings/shortcuts")
    expect(await screen.findByText("From any app")).toBeTruthy()
    expect(within(row("open")).getAllByText(/^[⌃⌥⌘F]$/).map((k) => k.textContent)).toEqual(["⌃", "⌥", "⌘", "F"])
    await user.click(await screen.findByRole("button", { name: "Change Ask Claude" })) // "Ask AI" only until the week's AI is known
    await user.keyboard("c")
    expect(within(row("ask_claude")).getByText(/Hold ⌃ or ⌘ too/)).toBeTruthy()
    await user.keyboard("{Alt>} {/Alt}") // ⌥Space types a non-breaking space: not taken either
    expect(within(row("ask_claude")).getByText(/Hold ⌃ or ⌘ too/)).toBeTruthy()
    await user.keyboard("{Control>}{Alt>}{Meta>}c{/Meta}{/Alt}{/Control}")
    await waitFor(async () => expect((await kept()).ask_claude).toBe("ctrl+alt+cmd+KeyC"))
    await waitFor(() => expect(told).toHaveBeenCalledWith({ shortcuts: true }))
  })

  it("one that works from any app isn't taken in Friday too, nor the other way: the app would have it first (22 Dec)", async () => {
    macApp()
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("button", { name: "Change Open Friday, or tuck it away" }))
    await user.keyboard("{Meta>}k{/Meta}")
    expect(within(row("open")).getByText("⌘K is Search everything already: pick another.")).toBeTruthy()
    expect(within(row("open")).queryByRole("button", { name: /Swap/ }), "a key in Friday may be a plain one").toBeNull()
    await user.click(within(row("open")).getByRole("button", { name: /Pick another/ }))
    await user.keyboard("{Alt>}{Meta>}1{/Meta}{/Alt}")
    expect(within(row("open")).getByText("⌥⌘1 is “Show or hide a hidden calendar”, which stays: press another.")).toBeTruthy()
    await user.keyboard("{Alt>}{Meta>}g{/Meta}{/Alt}")
    await waitFor(async () => expect((await kept()).open).toBe("alt+cmd+KeyG"))
    await user.click(await screen.findByRole("button", { name: "Change Add a to-do" }))
    await user.keyboard("{Alt>}{Meta>}g{/Meta}{/Alt}")
    expect(within(row("quickAdd")).getByText("⌥⌘G is Open Friday, or tuck it away already: pick another.")).toBeTruthy()
    expect((await kept()).keys).toEqual({})
  })

  // 24 Dec, the user's answer: the Go menu's pages are ⌃⌘1 to 6 now, so none of them is another's
  it("the pages' ⌃⌘1–6 are listed and can't be picked, here or in Friday; one picked before says so", async () => {
    macApp()
    await friday.c("settings_set", { key: "shortcuts", value: { ...FRIDAYS, new_event: "ctrl+cmd+Digit2" } })
    const { user } = await openFriday("/settings/shortcuts")
    const pages = await screen.findByText("Plan, To-do, Projects, Inbox, Insights, Rules")
    expect([...(pages.closest(".fr-row")?.querySelectorAll("kbd") ?? [])].map((k) => k.textContent)).toEqual(["⌃", "⌘", "1–6"])
    expect(within(row("new_event")).getByText("⌃⌘2 is “Plan, To-do, Projects, Inbox, Insights, Rules”, which stays: pick another.")).toBeTruthy()
    for (const action of ["open", "quickAdd"]) {
      await user.click(within(row(action)).getByRole("button", { name: /^Change/ }))
      await user.keyboard("{Control>}{Meta>}1{/Meta}{/Control}")
      expect(within(row(action)).getByText("⌃⌘1 is “Plan, To-do, Projects, Inbox, Insights, Rules”, which stays: press another.")).toBeTruthy()
      await user.keyboard("{Escape}")
    }
    // and ⌃⌥⌘F is still the one that opens Friday, not ⌥⌘F
    await user.click(within(row("quickAdd")).getByRole("button", { name: /^Change/ }))
    await user.keyboard("{Control>}{Alt>}{Meta>}f{/Meta}{/Alt}{/Control}")
    expect(within(row("quickAdd")).getByText("⌃⌥⌘F is Open Friday, or tuck it away already: pick another.")).toBeTruthy()
    expect((await kept()).keys).toEqual({})
  })

  it("names the AI you chose", async () => {
    macApp()
    const inbox = await friday.q<Record<string, unknown>>("inbox")
    undo.push(answer("inbox", () => ({ json: { ...inbox, llm: { ...(inbox.llm as object), provider: "gemini", name: "Gemini" } } })))
    await openFriday("/settings/shortcuts")
    expect(await screen.findByRole("button", { name: "Change Ask Gemini" })).toBeTruthy()
    expect(row("ask_claude").textContent).toContain("Ask Gemini")
  })

  it("the Mac app lets go of its keys while new ones are waited for, and takes them again (22 Dec)", async () => {
    // pressed on this page, ⌃⌥⌘F tucked Friday away instead of being read, so a clash with it was never seen
    const told = macApp()
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("button", { name: "Change New event" }))
    expect(told).toHaveBeenLastCalledWith({ recording: true })
    await user.keyboard("{Control>}{Alt>}{Meta>}f{/Meta}{/Alt}{/Control}")
    expect(told).toHaveBeenLastCalledWith({ recording: false })
    expect(within(row("new_event")).getByText("⌃⌥⌘F is Open Friday, or tuck it away already: swap them, or pick another.")).toBeTruthy()
    await user.click(within(row("new_event")).getByRole("button", { name: "Swap New event and Open Friday, or tuck it away" }))
    await waitFor(async () => expect(await kept()).toMatchObject({ open: "ctrl+alt+cmd+KeyN", new_event: "ctrl+alt+cmd+KeyF" }))
    told.mockClear()
    await user.click(await screen.findByRole("button", { name: "Change Ask Claude" }))
    expect(told).toHaveBeenCalledWith({ recording: true })
    expect(told).not.toHaveBeenCalledWith({ recording: false })
    await user.click(screen.getByRole("button", { name: "Back to plan" })) // away while it waits: said too, or they'd stay off
    await waitFor(() => expect(told).toHaveBeenCalledWith({ recording: false }))
  })

  it("a change undone from its toast reaches the Mac app too (22 Dec)", async () => {
    const told = macApp()
    const { user, client } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("switch", { name: "Use these from any app" }))
    await waitFor(async () => expect((await kept()).anywhere).toBe(false))
    await answered(client)
    told.mockClear()
    await user.click(await screen.findByRole("button", { name: "Undo" }))
    await waitFor(async () => expect((await kept()).anywhere).toBe(true))
    await waitFor(() => expect(told).toHaveBeenCalledWith({ shortcuts: true }))
  })

  it("one the Mac app couldn't take says why", async () => {
    macApp()
    await friday.c("settings_set", { key: "shortcuts", value: { ...FRIDAYS, ask_claude: "ctrl+Space" } })
    undo.push(answer("shortcuts_taken", () => ({ json: { ask_claude: "your Mac's “Select the previous input source”" } })))
    await openFriday("/settings/shortcuts")
    expect(await screen.findByText("⌃Space: your Mac's “Select the previous input source”. Not taken: pick another.")).toBeTruthy()
  })

  it("switched off from here", async () => {
    macApp()
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("switch", { name: "Use these from any app" }))
    await waitFor(async () => expect((await kept()).anywhere).toBe(false))
  })
})
