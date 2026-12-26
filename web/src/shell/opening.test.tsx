// @vitest-environment happy-dom
// What opens by itself, one window at a time (24 Dec, the audit): after an update the morning's brief opened under What's
// new, out of sight, took the keys, and counted as shown for the day.
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { BriefDialog } from "@/dialogs/Dialogs"
import { never, onePage } from "@/test/onePage"
import { UpdateDialogs } from "@/updates/UpdateDialogs"
import { forgetLooking, type UpdateStatus } from "@/updates/updates"
import { useOpening } from "./opening"
import { useShell } from "./ShellContext"

const TODAY = "2026-12-23"
beforeEach(() => {
  forgetLooking()
  localStorage.clear()
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${TODAY}T08:00:00`) })
})
afterEach(() => (cleanup(), vi.useRealTimers(), vi.restoreAllMocks()))

const version = (v: string) => ({ version: v, released: "2026-12-20", summary: `About ${v}.`, new: [], changed: [], fixed: [] })
const status = (over: Partial<UpdateStatus>) => ({ checks: false, have: "0.8.3", state: "idle", progress: 0, versions: [], popup: false, whats_new: [], restart: "now", ...over }) as UpdateStatus
const BRIEF = { summary: "2 h of work planned", rocks: [], fixed: [], alerts: [], pace: null, sleep: null, vacation: null, text: "" }

function Page() {
  const { dialog, setDialog } = useShell()
  const { onUpdates } = useOpening()
  return (
    <>
      {dialog === "brief" && <BriefDialog onClose={() => setDialog(null)} />}
      {dialog === "setup" && <p>Setup</p>}
      <UpdateDialogs onShown={onUpdates} />
    </>
  )
}
function page(answers: { updates: unknown; setup?: unknown; on?: boolean }) {
  const { updates, setup = { done: true, toured: true }, on = true } = answers
  const p = onePage(TODAY, <Page />, { update_status: updates, setup, settings: { notify: { morning_brief: on } }, brief: BRIEF, whats_new_seen: { command_id: null, result: status({}) }, update_later: { command_id: null, result: status({}) } })
  return { ...p, user: userEvent.setup() }
}
const windows = () => screen.queryAllByRole("dialog").map((d) => d.getAttribute("aria-label"))
const shownToday = () => localStorage.getItem("friday-brief-shown")
const settle = () => act(async () => void (await new Promise((go) => setTimeout(go, 30))))

describe("the morning's first window", () => {
  it("is the brief, when nothing else is open", async () => {
    page({ updates: status({}) })
    await waitFor(() => expect(windows()).toEqual(["Morning brief"]))
    expect(shownToday()).toBe(TODAY)
  })

  for (const [name, over, window, button] of [
    ["What's new", { whats_new: [version("0.8.3")] }, "What's new in Friday 0.8.3", "Got it"],
    ["the update window", { checks: true, popup: true, versions: [version("0.8.4")] }, "Update Friday", "Later"],
  ] as [string, Partial<UpdateStatus>, string, string][]) {
    it(`is ${name} after an update, and the brief once it's closed`, async () => {
      const { user } = page({ updates: status(over) })
      await waitFor(() => expect(windows()).toEqual([window]))
      await settle()
      expect([windows(), shownToday()]).toEqual([[window], null]) // not counted as shown, unseen
      await user.click(screen.getByRole("button", { name: button }))
      await waitFor(() => expect(windows()).toEqual(["Morning brief"]))
      expect(shownToday()).toBe(TODAY)
    })
  }

  // 27 Dec: opened after midnight, it said "Good evening" and "Nothing big today" of the day that's ending
  it.each([["00:07", []], ["03:59", []], ["04:00", ["Morning brief"]], ["11:59", ["Morning brief"]], ["12:00", []]])("at %s: %s", async (at, opens) => {
    vi.setSystemTime(new Date(`${TODAY}T${at}:00`))
    page({ updates: status({}) })
    if (opens.length) await waitFor(() => expect(windows()).toEqual(opens))
    await settle()
    expect(windows()).toEqual(opens)
  })

  it("is held until what the updater says is known, whichever answer comes first", async () => {
    let say!: (s: unknown) => void
    const { user } = page({ updates: () => new Promise((go) => (say = go)) })
    await settle()
    expect([windows(), shownToday()]).toEqual([[], null])
    await act(async () => say(status({ whats_new: [version("0.8.3")] })))
    await waitFor(() => expect(windows()).toEqual(["What's new in Friday 0.8.3"]))
    await user.click(screen.getByRole("button", { name: "Got it" }))
    await waitFor(() => expect(windows()).toEqual(["Morning brief"]))
  })

  it("is the brief when the updater can't be asked", async () => {
    page({ updates: new Response("{}", { status: 500 }) })
    await waitFor(() => expect(windows()).toEqual(["Morning brief"]))
  })

  it("is none with the brief off, and setup before anything the first time", async () => {
    const off = page({ updates: status({}), on: false })
    await settle()
    expect([windows(), shownToday()]).toEqual([[], null])
    off.unmount()
    page({ updates: never, setup: { done: false, toured: false } })
    expect(await screen.findByText("Setup")).toBeTruthy()
    expect(shownToday()).toBeNull()
  })
})
