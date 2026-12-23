// @vitest-environment happy-dom
// The Now bar with what's on given to it (23 Dec, the audit): switching timers, one of several timed at once, the pill's
// words, the keyboard in an opened Minimal bar, and long titles.
import { act, cleanup, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Dock } from "./Dock"

const TODAY = "2026-11-12"
const t = (time: string) => `${TODAY}T${time}`
const block = (item_id: number, title: string, start: string, end: string) => ({ key: `T${item_id}@${t(start)}`, item_id, title, area: null, preset: "Assignment", start: t(start), end: t(end), fixed: false })
const timer = (item_id: number, title: string, started: string, elapsed_s = 0) => ({ item_id, title, started: t(started), elapsed_s, minutes: Math.floor(elapsed_s / 60) })
const free = { current: null, current_source: "free", next: null, then_same: false, swaps: [], alerts: [], fits: [], gap_minutes: 0, free_until: null }
const sentOut = { result: { message: "Timing" }, command_id: 1, generation: 0 }

const bar = (status: object, now: object) => onePage(TODAY, <Dock />, { status: { timer: null, alongside: [], ...status }, now: { ...free, ...now }, start: sentOut, started_at: sentOut })
const at = (time: string) => vi.setSystemTime(new Date(2026, 10, 12, Number(time.slice(0, 2)), Number(time.slice(3))))
const minimal = () => localStorage.setItem("friday-look-v8", JSON.stringify({ dockStyle: "Minimal" }))

beforeEach(() => (vi.useFakeTimers({ toFake: ["Date"] }), at("14:00"), localStorage.clear()))
afterEach(() => (cleanup(), vi.useRealTimers(), vi.restoreAllMocks(), localStorage.clear()))

describe("something else instead of one of several being timed", () => {
  const several = () => bar({ timer: timer(2, "Essay", "13:30", 1800), alongside: [timer(1, "Laundry", "13:00", 3600)] }, { current: block(2, "Essay", "13:30", "15:00"), current_source: "timer", swaps: [{ item_id: 9, title: "Reading", minutes: 30 }] })
  const swapOn = async (title: string) => {
    const page = several()
    const user = userEvent.setup()
    const card = (await screen.findAllByTestId("timer")).find((c) => within(c).queryByText(title)) as HTMLElement
    await user.click(within(card).getByRole("button", { name: "Do something else" }))
    return { page, user }
  }

  it("takes that one's place: the others go on (it stopped them all)", async () => {
    const { page, user } = await swapOn("Essay")
    await user.click(await screen.findByTitle("Switch to it: Essay stops"))
    await vi.waitFor(() => expect(page.asked.filter((a) => a.name === "start").map((a) => a.body)).toEqual([{ id: 9, replaces: 2 }]))
  })

  it("goes by the card it was asked from", async () => {
    const { page, user } = await swapOn("Laundry")
    await user.click(await screen.findByTitle("Switch to it: Laundry stops"))
    await vi.waitFor(() => expect(page.asked.filter((a) => a.name === "start").map((a) => a.body)).toEqual([{ id: 9, replaces: 1 }]))
  })
})
