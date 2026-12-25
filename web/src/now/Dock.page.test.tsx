// @vitest-environment happy-dom
// The Now bar with what's on given to it (23 Dec, the audit): switching timers, one of several timed at once, the pill's
// words, the keyboard in an opened Minimal bar, and long titles.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { PHONE } from "@/shell/layout"
import { Dock } from "./Dock"

const TODAY = "2026-11-12"
const t = (time: string) => `${TODAY}T${time}`
const block = (item_id: number, title: string, start: string, end: string) => ({ key: `T${item_id}@${t(start)}`, item_id, title, area: null, preset: "Assignment", start: t(start), end: t(end), fixed: false })
const timer = (item_id: number, title: string, started: string, elapsed_s = 0) => ({ item_id, title, started: t(started), elapsed_s, minutes: Math.floor(elapsed_s / 60) })
const free = { current: null, current_source: "free", next: null, then_same: false, swaps: [], alerts: [], fits: [], gap_minutes: 0, free_until: null }
const sentOut = { result: { message: "Timing" }, command_id: 1, generation: 0 }

const bar = (status: object, now: object) => onePage(TODAY, <Dock />, { status: { timer: null, alongside: [], ...status }, now: { ...free, ...now }, start: sentOut, stop: sentOut, started_at: sentOut })
const at = (time: string) => vi.setSystemTime(new Date(2026, 10, 12, Number(time.slice(0, 2)), Number(time.slice(3))))
const minimal = () => localStorage.setItem("friday-look-v8", JSON.stringify({ dockStyle: "Minimal" }))

beforeEach(() => (vi.useFakeTimers({ toFake: ["Date"] }), at("14:00"), localStorage.clear()))
afterEach(() => (cleanup(), vi.useRealTimers(), vi.restoreAllMocks(), localStorage.clear()))

describe("a switch from one timer to another", () => {
  const timing = (id: number, title: string, start: string) => ({ status: { timer: timer(id, title, start), alongside: [] }, now: { ...free, current: block(id, title, start, "16:00"), current_source: "timer" } })
  async function switched(open?: string) {
    const a = timing(1, "Essay", "14:00")
    const page = bar(a.status, a.now)
    await screen.findByText("Essay")
    const user = userEvent.setup()
    if (open) await user.click(screen.getByRole("button", { name: open }))
    at("14:32")
    const b = timing(2, "Reading", "14:32")
    act(() => (page.client.setQueryData(["status"], b.status), page.client.setQueryData(["now"], b.now)))
    await screen.findByText("Reading")
    return page
  }

  it("counts the new one from its own start (it showed 32:00 the moment it began)", async () => {
    await switched()
    expect(screen.getByText("0:00")).toBeTruthy()
  })

  it("closes the row that asked about the old one's time (its Save gave the new one the old one's start)", async () => {
    await switched("Wrong start time?")
    expect(screen.queryByRole("group", { name: "When you started" })).toBeNull()
    cleanup()
    at("14:00")
    await switched("Forgot to stop?")
    expect(screen.queryByRole("group", { name: "When you stopped" })).toBeNull()
  })
})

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

// 23 Dec, the audit: something else started on the phone a moment before, the bar still showed the essay, and its Done
// stopped what had just begun and marked that done
describe("a stop or a start time is the shown timer's", () => {
  const essay = () => bar({ timer: timer(1, "Essay", "13:30", 1800) }, { current: block(1, "Essay", "13:30", "15:00"), current_source: "timer" })
  const sent = (page: ReturnType<typeof bar>, name: string) => vi.waitFor(() => (expect(page.asked.some((a) => a.name === name)).toBe(true), page.asked.filter((a) => a.name === name).map((a) => a.body)))

  it.each([["the opened bar", false], ["the pill", true]])("Done and Pause, in %s", async (_, folded) => {
    if (folded) minimal()
    const user = userEvent.setup()
    const done = essay()
    await user.click(await screen.findByTitle("Stop the timer and mark it done"))
    expect(await sent(done, "stop")).toEqual([{ id: 1, done: true }])
    cleanup()
    const paused = essay()
    await user.click(await screen.findByRole("button", { name: "Pause the timer (Space)" }))
    expect(await sent(paused, "stop")).toEqual([{ id: 1 }])
  })

  it("Done and Pause in the pill of several, the one started last's", async () => {
    minimal()
    const user = userEvent.setup()
    const several = () => bar({ timer: timer(2, "Essay", "13:30", 1800), alongside: [timer(1, "Laundry", "13:00", 3600)] }, { current: block(2, "Essay", "13:30", "15:00"), current_source: "timer" })
    const done = several()
    await user.click(await screen.findByRole("button", { name: "Stop the timer and mark Essay done" }))
    expect(await sent(done, "stop")).toEqual([{ id: 2, done: true }])
    cleanup()
    const paused = several()
    await user.click(await screen.findByRole("button", { name: "Pause the timer on Essay (Space)" }))
    expect(await sent(paused, "stop")).toEqual([{ id: 2 }])
  })

  it("Forgot to stop, and Wrong start time", async () => {
    const user = userEvent.setup()
    const page = essay()
    await user.click(await screen.findByRole("button", { name: "Forgot to stop?" }))
    await user.click(screen.getByRole("button", { name: "Stop then" }))
    expect(await sent(page, "stop")).toMatchObject([{ id: 1, done: false }])
    cleanup()
    const again = essay()
    await user.click(await screen.findByRole("button", { name: "Wrong start time?" }))
    await user.click(screen.getByRole("button", { name: "Save" }))
    expect(await sent(again, "started_at")).toEqual([{ id: 1, at: t("13:30") }])
  })
})

describe("the pill, free", () => {
  it("says until when as the opened bar does: busy time on a calendar you hid ends it too", async () => {
    minimal()
    bar({}, { next: block(5, "Dinner", "16:00", "17:00"), free_until: t("15:00"), gap_minutes: 60 })
    const pill = await screen.findByRole("button", { name: /^Open the Now bar/ })
    expect(pill.textContent).toContain("Free until 3pm")
    await userEvent.setup().click(pill)
    expect(await screen.findByText("Free until 3pm")).toBeTruthy()
  })
})

describe("an opened Minimal bar, by keyboard", () => {
  const opened = async () => {
    minimal()
    bar({ timer: timer(1, "Essay", "13:30", 1800) }, { current: block(1, "Essay", "13:30", "15:00"), current_source: "timer" })
    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name: "Open the Now bar: Essay" }))
    return user
  }

  it("Enter on the time you started opens it, rather than folding the bar", async () => {
    const user = await opened()
    screen.getByTitle("Click to change when you started").focus()
    await user.keyboard("{Enter}")
    expect(screen.getByRole("group", { name: "When you started" })).toBeTruthy()
  })

  it("Enter on its title still folds it", async () => {
    const user = await opened()
    screen.getByRole("button", { name: "Fold the Now bar" }).focus()
    await user.keyboard("{Enter}")
    expect(await screen.findByRole("button", { name: "Open the Now bar: Essay" })).toBeTruthy()
  })
})

describe("a long title to start now", () => {
  it("ends in an ellipsis within the bar, its length whole beside it", async () => {
    const title = "Read chapters four to nine of the textbook and write down three questions for each"
    bar({}, { fits: [{ item_id: 3, title, minutes: 90 }], gap_minutes: 120 })
    const name = await screen.findByText(title)
    expect(name.style).toMatchObject({ overflow: "hidden", textOverflow: "ellipsis", minWidth: "0" })
    expect((name.closest("button") as HTMLElement).style.maxWidth).toBe("100%")
    expect(name.nextElementSibling?.textContent).toBe("1h 30m")
    expect((name.nextElementSibling as HTMLElement).style.flex).toMatch(/none|0 0 auto/)
  })
})

// 24 Dec, the audit: Enter on Cancel stopped the timer, or saved the start; Enter on Done then stopped it, not done
describe("Enter in the rows that put a timer's times right", () => {
  const essay = () => bar({ timer: timer(1, "Essay", "13:30", 1800) }, { current: block(1, "Essay", "13:30", "15:00"), current_source: "timer" })
  const press = async (row: string, button: string) => {
    const user = userEvent.setup()
    const page = essay()
    await user.click(await screen.findByRole("button", { name: row }))
    screen.getByRole("button", { name: button }).focus()
    await user.keyboard("{Enter}")
    return page.asked.filter((a) => ["stop", "started_at"].includes(a.name)).map((a) => [a.name, a.body.done])
  }

  it.each(["Forgot to stop?", "Wrong start time?"])("%s: on Cancel it cancels", async (row) => {
    expect(await press(row, "Cancel")).toEqual([])
    expect(screen.queryByRole("group", { name: /^When you/ })).toBeNull()
  })

  it("on Done then, it's done, once", async () => {
    expect(await press("Forgot to stop?", "Done then")).toEqual([["stop", true]])
  })

  it("in the time, it saves as before", async () => {
    const user = userEvent.setup()
    const page = essay()
    await user.click(await screen.findByRole("button", { name: "Forgot to stop?" }))
    screen.getByRole("textbox", { name: "Stopped at" }).focus()
    await user.keyboard("{Enter}")
    await vi.waitFor(() => expect(page.asked.filter((a) => a.name === "stop").map((a) => a.body.done)).toEqual([false]))
  })
})

// 24 Dec, the audit: in a phone's width the title of what's on had 19px beside the clock and the buttons
describe("in a narrow window", () => {
  const width = (w: number) => {
    ;(window as unknown as { happyDOM: { setViewport(v: { width: number }): void } }).happyDOM.setViewport({ width: w })
    window.dispatchEvent(new Event("resize"))
  }
  afterEach(() => act(() => width(1440)))
  const lines = async (title: string) => {
    const column = (await screen.findByTitle(title)).parentElement as HTMLElement
    return { row: (column.parentElement as HTMLElement).style.flexWrap, column: column.style.flexBasis }
  }
  const states = [
    ["timing it", { timer: timer(1, "Essay", "13:30", 1800) }, { current: block(1, "Essay", "13:30", "15:00"), current_source: "timer" }],
    ["in its block", {}, { current: block(1, "Essay", "13:30", "15:00"), current_source: "plan" }],
    ["in a class", {}, { current: { ...block(1, "Essay", "13:30", "15:00"), fixed: true }, current_source: "plan" }],
  ] as const

  /** The whole bar at that width: on a phone its one line is opened first (change 1, 25 Dec). */
  const opened = async (at: number, ...of: Parameters<typeof bar>) => {
    act(() => width(at))
    bar(...of)
    if (at < PHONE) fireEvent.click(await screen.findByRole("button", { name: /^Open the Now bar/ }))
  }

  it.each(states.flatMap(([name, status, now]) => [390, 610].map((at) => [name, at, status, now] as const)))("%s at %d px, its name has a line of its own", async (_, at, status, now) => {
    await opened(at, status, now)
    expect(await lines("Essay")).toEqual({ row: "wrap", column: "100%" })
    act(() => width(1440))
    await waitFor(async () => expect((await lines("Essay")).row).not.toBe("wrap")) // with room, all in one, as it was
  })

  it.each([390, 610])("several timed at once stand one under the other at %d px, and their links may wrap", async (at) => {
    await opened(at, { timer: timer(2, "Essay", "13:30", 1800), alongside: [timer(1, "Laundry", "13:00", 3600)] }, { current: block(2, "Essay", "13:30", "15:00"), current_source: "timer" })
    const [first] = await screen.findAllByTestId("timer")
    const columns = () => (first.parentElement as HTMLElement).style.gridTemplateColumns
    expect(columns()).toBe("minmax(0, 1fr)")
    const links = within(first).getByRole("button", { name: "Wrong start time?" }).parentElement as HTMLElement
    expect([links.style.flexWrap, links.style.flexShrink]).not.toContain("0")
    expect(links.style.flexWrap).toBe("wrap")
    act(() => width(1440))
    await waitFor(() => expect(columns()).toBe("repeat(2, minmax(0, 1fr))"))
  })
})
