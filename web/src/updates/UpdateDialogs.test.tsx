// @vitest-environment happy-dom
// The update window as you meet it (23 Dec, the audit): its seconds are the download's own, it waits for Setup, a
// download that fails after you closed it says so, and where nothing restarts Friday by itself it says what to do.
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { useShell } from "@/shell/ShellContext"
import { onePage } from "@/test/onePage"
import { UpdateDialogs } from "./UpdateDialogs"
import { forgetLooking, type UpdateStatus } from "./updates"

const version = (v: string) => ({ version: v, released: "2026-12-20", summary: `About ${v}.`, new: [], changed: [], fixed: [] })
const status = (over: Partial<UpdateStatus>) => ({ checks: true, have: "0.8.2", state: "idle", progress: 0, versions: [version("0.8.3")], popup: false, whats_new: [], restart: "now", ...over }) as UpdateStatus

beforeEach(() => forgetLooking())
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** The page with the update window, over it Setup when `setup`, and a button as Settings → Updates has. */
function Page() {
  const { dialog, setDialog } = useShell()
  return (
    <>
      <button onClick={() => setDialog("update")}>Updates</button>
      <button onClick={() => setDialog("setup")}>Open Setup</button>
      <button onClick={() => setDialog(null)}>Close Setup</button>
      <button onClick={() => setDialog("brief")}>Open the brief</button>
      {dialog === "setup" && <input aria-label="An answer" autoFocus />}
      <output aria-label="Where">{useLocation().pathname}</output>
      <UpdateDialogs />
    </>
  )
}

function page(first: UpdateStatus, more: Record<string, unknown> = {}) {
  let now = first
  const p = onePage("2026-12-23", <Page />, { update_status: () => now, update_check: () => ({ command_id: null, result: now }), update_later: () => ({ command_id: null, result: now }), whats_new_seen: () => ({ command_id: null, result: now }), ...more })
  /** What the server says from here on, and the page once it's heard. */
  const says = (next: UpdateStatus) =>
    act(async () => {
      now = next
      p.client.setQueryData(["updates"], next)
      await new Promise((heard) => setTimeout(heard, 20))
    })
  return { ...p, user: userEvent.setup(), says }
}
const where = () => screen.getByLabelText("Where").textContent
const popup = () => screen.queryByRole("dialog", { name: "Update Friday" })
const press = (user: ReturnType<typeof userEvent.setup>, name: string) => user.click(screen.getByRole("button", { name }))

// 24 Dec, the audit: just after Setup, with a newer version out, the update and the first tour opened together
describe("while the tour of Friday shows, or the first one is to come", () => {
  const first = { done: true, toured: false }
  it("a new version waits for it to end", async () => {
    const { client, shell } = page(status({ popup: true }), { setup: first })
    await waitFor(() => expect(client.getQueryData(["setup"])).toEqual(first))
    expect(popup()).toBeNull()
    act(() => (shell().setTour(true), client.setQueryData(["setup"], { ...first, toured: true }))) // as FirstTour offers it
    await act(() => new Promise((heard) => setTimeout(heard, 20)))
    expect(popup()).toBeNull()
    act(() => shell().setTour(false))
    expect(await screen.findByRole("dialog", { name: "Update Friday" })).toBeTruthy()
  })
  it("asked for, it's shown", async () => {
    const { client, user } = page(status({}), { setup: first })
    await waitFor(() => expect(client.getQueryData(["setup"])).toEqual(first))
    await press(user, "Updates")
    expect(await screen.findByRole("dialog", { name: "Update Friday" })).toBeTruthy()
  })
  it("a tour taken long ago keeps nothing waiting", async () => {
    page(status({ popup: true }), { setup: { done: true, toured: true } })
    expect(await screen.findByRole("dialog", { name: "Update Friday" })).toBeTruthy()
  })
})

describe("a download", () => {
  it("counts its seconds from when it began, whenever the window is opened", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-23T12:00:00") })
    const { user, says } = page(status({ popup: true }))
    await screen.findByText("Friday 0.8.3 is ready")
    await says(status({ state: "downloading", progress: 0.1 }))
    expect(screen.getByText("10% · 0 s")).toBeTruthy()
    await user.click(screen.getAllByRole("button", { name: "Close" }).at(-1) as HTMLElement)
    expect(popup()).toBeNull()
    vi.setSystemTime(Date.now() + 60_000)
    await press(user, "Updates")
    expect(screen.getByText("10% · 60 s")).toBeTruthy()
    // stopped, and begun again: from then
    await says(status({}))
    await says(status({ state: "downloading", progress: 0.2 }))
    expect(screen.getByText("20% · 0 s")).toBeTruthy()
  })

  it("that fails after you closed it says so, once, and opens on why", async () => {
    const { user, says } = page(status({ state: "downloading", progress: 0.4 }))
    await screen.findByText("Downloading Friday 0.8.3")
    await user.click(screen.getAllByRole("button", { name: "Close" }).at(-1) as HTMLElement)
    await says(status({ state: "failed", message: "The download came out wrong", popup: true }))
    expect(popup()).toBeNull() // you closed it: said, not opened over what you're doing
    expect(await screen.findByText("Friday 0.8.3 couldn't be downloaded")).toBeTruthy()
    await press(user, "See it")
    expect(popup()).not.toBeNull()
    expect(screen.getByText("The download came out wrong")).toBeTruthy()
    await says(status({ state: "failed", message: "The download came out wrong", popup: true, progress: 0 }))
    expect(screen.queryAllByText("Friday 0.8.3 couldn't be downloaded").length).toBeLessThanOrEqual(1)
  })

  // 25 Dec: a version that doesn't start here isn't put in; nothing is left to show in the window, which closes
  it("tried and not starting here says so, and opens on why", async () => {
    const { user, says } = page(status({ state: "downloading", progress: 1, trying: true }))
    expect(await screen.findByText("Trying Friday 0.8.3")).toBeTruthy()
    expect(screen.getByText(/^Making sure it starts here, on a copy of your data/)).toBeTruthy()
    await says(status({ versions: [], held: "Friday 0.8.3 doesn't start on this Mac", message: "It wasn't put in." }))
    expect(popup()).toBeNull()
    expect(await screen.findByText("Friday 0.8.3 doesn't start on this Mac")).toBeTruthy()
    expect(screen.queryByText(/couldn't be downloaded/)).toBeNull()
    await press(user, "See why")
    expect(where()).toBe("/settings/updates")
  })

  it("stopped says nothing of a version that was never for this Mac", async () => {
    const held = "Friday 0.9.0 needs a newer macOS"
    const { user, says } = page(status({ state: "downloading", progress: 0.4, held }))
    await screen.findByText("Downloading Friday 0.8.3")
    await user.click(screen.getAllByRole("button", { name: "Close" }).at(-1) as HTMLElement)
    await says(status({ held, message: "Stopped. Nothing was changed." }))
    expect(screen.queryByText(held)).toBeNull()
  })

  it("that fails in front of you says so there, and nowhere else", async () => {
    const { says } = page(status({ state: "downloading", progress: 0.4 }))
    await screen.findByText("Downloading Friday 0.8.3")
    await says(status({ state: "failed", message: "The download came out wrong", popup: true }))
    expect(screen.getByText("The download came out wrong")).toBeTruthy()
    expect(screen.queryByText("Friday 0.8.3 couldn't be downloaded")).toBeNull()
  })
})

describe("while Setup is open", () => {
  it("a new version waits until it closes, and the focus stays in Setup", async () => {
    const { user, says } = page(status({ versions: [] }))
    await press(user, "Open Setup")
    await says(status({ popup: true }))
    expect(popup()).toBeNull()
    expect(document.activeElement).toBe(screen.getByLabelText("An answer"))
    await press(user, "Close Setup")
    expect(popup()).not.toBeNull()
  })

  it("so does what's new", async () => {
    const { user, says } = page(status({ versions: [] }))
    await press(user, "Open Setup")
    await says(status({ versions: [], whats_new: [version("0.8.2")] }))
    expect(screen.queryByRole("dialog", { name: /^What's new/ })).toBeNull()
    await press(user, "Close Setup")
    expect(screen.getByRole("dialog", { name: /^What's new/ })).toBeTruthy()
  })
})

// 24 Dec, the audit
describe("while another window is open", () => {
  it("a new version, and what's new, wait until it closes", async () => {
    const { user, says } = page(status({ versions: [] }))
    await press(user, "Open the brief")
    await says(status({ popup: true }))
    expect(popup()).toBeNull()
    await says(status({ versions: [], whats_new: [version("0.8.2")] }))
    expect(screen.queryByRole("dialog", { name: /^What's new/ })).toBeNull()
    await press(user, "Close Setup")
    expect(screen.getByRole("dialog", { name: /^What's new/ })).toBeTruthy()
  })

  it("a download that fails says so there, with a way to see why, but none that would close Setup", async () => {
    for (const [open, see] of [["Open the brief", true], ["Open Setup", false]] as const) {
      const { user, says, unmount } = page(status({ state: "downloading", progress: 0.4 }))
      await press(user, open)
      await says(status({ state: "failed", message: "The download came out wrong", popup: true }))
      expect(await screen.findByText("Friday 0.8.3 couldn't be downloaded")).toBeTruthy()
      expect(!!screen.queryByRole("button", { name: "See it" }), open).toBe(see)
      unmount()
    }
  })
})

describe("once it's here", () => {
  const ready = status({ state: "ready", staged: "/u/9/Friday.app" })
  const NOW = "Friday is restarting into it…"
  const agent = (words: string) => vi.stubGlobal("navigator", new Proxy(navigator, { get: (n, key) => (key === "userAgent" ? words : Reflect.get(n, key, n)) }))

  it("in the Mac app it's restarting into it", async () => {
    agent("Mozilla/5.0 FridayMac/1")
    page(ready)
    expect(await screen.findByText(NOW)).toBeTruthy()
  })

  it("in a browser, which can't, it says to open the Friday app", async () => {
    agent("Mozilla/5.0 Safari/605")
    const { says } = page(ready)
    expect(await screen.findByText("Open the Friday app to finish updating.")).toBeTruthy()
    expect(screen.queryByText(NOW)).toBeNull()
    await says(status({ state: "ready", staged: "/u/9/Friday.app", restart: "quit" })) // when you quit: true anywhere
    await waitFor(() => expect(screen.getByText("It goes in when you quit Friday, and opens the next time you do.")).toBeTruthy())
  })
})
