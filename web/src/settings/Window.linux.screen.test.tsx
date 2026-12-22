// Friday for Linux's own window (22 Dec, approved: UI/linux-app): the page finds the app around it by the same bridge as
// the Mac app's, and what this desktop has by `fridayHere` (Linux/window/preload.cjs). Settings → Shortcuts then has the
// keys from any app and opening at login; what a desktop hasn't is said, never a switch that does nothing.
import { QueryClient } from "@tanstack/react-query"
import { render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { Friday } from "@/App"
import { friday, openFriday } from "@/test/friday"
import { answer } from "./screen.test.helpers"

const FRIDAYS = { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} }
type App = { webkit?: unknown; fridayHere?: unknown }
const app = window as unknown as App
const undo: (() => void)[] = []

function inTheWindow(has: Partial<{ keys: boolean; asks: boolean; tray: boolean; login: boolean }> = {}) {
  const here = { keys: true, asks: false, tray: true, login: false, ...has }
  const told = vi.fn((message: { login?: boolean }) => {
    if (message.login !== undefined) here.login = message.login
  })
  app.webkit = { messageHandlers: { friday: { postMessage: told } } }
  app.fridayHere = async () => ({ ...here })
  return told
}

afterEach(async () => {
  undo.splice(0).forEach((u) => u())
  delete app.webkit
  delete app.fridayHere
  await friday.c("settings_set", { key: "shortcuts", value: FRIDAYS })
})

describe("Settings → Shortcuts in Friday for Linux's window", () => {
  it("has the keys from any app, as this keyboard names them, and no word of a Mac", async () => {
    inTheWindow()
    await openFriday("/settings/shortcuts")
    const field = (await screen.findByText("From any app")).closest("section, fieldset, div") as HTMLElement
    const keys = [...(document.querySelector('[data-shortcut="open"]') as HTMLElement).querySelectorAll("kbd")].map((k) => k.textContent)
    expect(keys).toEqual(["Ctrl", "Alt", "Super", "F"])
    expect(field.textContent).not.toMatch(/Mac|⌘|⌃/)
    expect(screen.queryByText(/asks you once/)).toBeNull()
  })

  it("a plain key is refused in this keyboard's words; a new one is kept and the app told", async () => {
    const told = inTheWindow()
    const { user } = await openFriday("/settings/shortcuts")
    await user.click(await screen.findByRole("button", { name: "Change Ask Claude" }))
    await user.keyboard("c")
    expect(screen.getByText(/^Hold Ctrl or Super too/)).toBeTruthy()
    await user.keyboard("{Control>}{Alt>}c{/Alt}{/Control}")
    await waitFor(async () => expect((await friday.q<{ shortcuts: typeof FRIDAYS }>("settings")).shortcuts.ask_claude).toBe("ctrl+alt+KeyC"))
    await waitFor(() => expect(told).toHaveBeenCalledWith({ shortcuts: true }))
  })

  it("one another app has says so", async () => {
    inTheWindow()
    undo.push(answer("shortcuts_taken", () => ({ json: { open: "this desktop or another app uses it" } })))
    await openFriday("/settings/shortcuts")
    expect(await screen.findByText("Ctrl+Alt+Super+F: this desktop or another app uses it. Not taken: pick another.")).toBeTruthy()
  })

  it("says so where the desktop asks you first", async () => {
    inTheWindow({ asks: true })
    await openFriday("/settings/shortcuts")
    expect(await screen.findByText(/This desktop asks you once whether Friday may have them\./)).toBeTruthy()
  })

  it("a desktop that lets no app have such keys: said, with no switch or row that would do nothing", async () => {
    inTheWindow({ keys: false })
    await openFriday("/settings/shortcuts")
    expect(await screen.findByText(/This desktop doesn’t let apps have keys that work everywhere/)).toBeTruthy()
    expect(screen.queryByRole("switch", { name: "Use these from any app" })).toBeNull()
    expect(document.querySelector('[data-shortcut="open"]')).toBeNull()
    expect(screen.getByRole("button", { name: "Change Add a to-do" })).toBeTruthy()
  })

  it("with neither keys nor an icon, opening at login is for its notifications alone", async () => {
    inTheWindow({ keys: false, tray: false })
    await openFriday("/settings/shortcuts")
    expect(await screen.findByText("In the background, for its notifications")).toBeTruthy()
  })

  it("opens Friday when you log in, or not: the switch shows it at once and the app is told", async () => {
    const told = inTheWindow()
    const { user } = await openFriday("/settings/shortcuts")
    const login = await screen.findByRole("switch", { name: "Open Friday when you log in" })
    expect(login.getAttribute("aria-checked")).toBe("false")
    expect(screen.getByText("In the top bar, without its window")).toBeTruthy()
    await user.click(login)
    expect(login.getAttribute("aria-checked")).toBe("true")
    expect(told).toHaveBeenCalledWith({ login: true })
    await user.click(login)
    expect(told).toHaveBeenLastCalledWith({ login: false })
    await waitFor(() => expect(login.getAttribute("aria-checked")).toBe("false"))
  })

  it("a desktop with no place for the icon: said, and how GNOME gets one", async () => {
    inTheWindow({ tray: false })
    await openFriday("/settings/shortcuts")
    expect(await screen.findByText("In the background, for its notifications and keys")).toBeTruthy()
    expect(screen.getByText(/This desktop has no place for Friday’s icon.*AppIndicator/)).toBeTruthy()
  })
})

it("in a browser on Linux none of it shows", async () => {
  await openFriday("/settings/shortcuts")
  expect(await screen.findByRole("button", { name: "Change Add a to-do" })).toBeTruthy()
  expect(screen.queryByText("From any app")).toBeNull()
  expect(screen.queryByRole("switch", { name: "Open Friday when you log in" })).toBeNull()
})

it("Settings → Inbox notifications says where they come on Linux, not a Mac or an iPhone", async () => {
  inTheWindow()
  await openFriday("/settings/notifications")
  // once the server has said it's Friday for Linux
  await screen.findByText("Each new thing in your Inbox that needs you tells you once, on this computer, from Friday’s own window or the top bar.")
  expect(screen.queryByText(/your Mac and your iPhone/)).toBeNull()
})

it("the terms' Quit quits the app around the page, not a tab", async () => {
  const told = inTheWindow()
  const close = vi.spyOn(window, "close").mockImplementation(() => {})
  undo.push(answer("terms", () => ({ json: { version: "2099-01-01", text: "# Terms\n\nNew.", changes: [], accepted: null, needed: true } })))
  window.location.hash = "#/"
  const user = userEvent.setup()
  render(<Friday client={new QueryClient({ defaultOptions: { queries: { retry: false } } })} />)
  const main = await screen.findByRole("main", { name: /Friday's terms/ }, { timeout: 20_000 })
  await user.click(within(main).getByRole("button", { name: "Quit" }))
  expect(told).toHaveBeenCalledWith({ quit: true })
  expect(close).not.toHaveBeenCalled()
  close.mockRestore()
})

describe("what the window can do that a browser can't", () => {
  it("quit Friday: an update can go in after that too", async () => {
    inTheWindow()
    await openFriday("/settings/updates")
    expect(await screen.findByText("Restart into a downloaded update right away, or put it in the next time Friday starts: after you quit it, or when you next log in.")).toBeTruthy()
  })
})
