// @vitest-environment happy-dom
// Settings → Repeating (24 Dec, the audit): each row's next time in the words of what it is, the page saying nothing it
// doesn't know yet, and a row that can't be opened saying so.
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { never, onePage, refused } from "@/test/onePage"
import { Repeating } from "./Repeating"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const MONDAY = "2026-11-02"
const row = (over: object) => ({ id: 1, title: "Gym", rule: "FREQ=WEEKLY;BYDAY=MO,WE", pattern: "Every Mon, Wed", fixed: false, area: null, min_gap_days: null, active: true, ends: null, left: null, next: null, next_id: null, source: "you", external: false, calendar_repeat: false, saves_to_calendar: false, ...over })
const page = (series: unknown, answers: Record<string, unknown> = {}) => onePage(MONDAY, <Repeating />, { series_list: series, calendar_repeats: [], areas: [], settings: {}, vacations: { vacations: [] }, ...answers })

describe("a row's next time", () => {
  it("is the day a habit belongs to, not the 4am its day ends at", async () => {
    page([row({ next: "2026-11-03T04:00" })]) // Monday's gym: due as the next planning day starts
    expect((await screen.findByText(/^Next /)).textContent).toBe("Next Mon, end of day")
  })

  it("is when an event starts, at 4am too", async () => {
    page([row({ id: 2, title: "Red-eye", fixed: true, next: "2026-11-03T04:00" })])
    expect((await screen.findByText(/^Next /)).textContent).toBe("Next Tue 4am")
  })
})

describe("what the page says before it knows", () => {
  it("is nothing while your repeats are read", async () => {
    const { client } = page(never)
    await vi.waitFor(() => expect(client.isFetching()).toBe(1)) // the rest are in
    expect(screen.queryByText("Nothing repeats yet.")).toBeNull()
  })

  it("is that they couldn't be read, when they couldn't", async () => {
    page(() => refused("the disk is full", 500))
    expect((await screen.findByRole("alert")).textContent).toMatch(/^Couldn’t read what repeats: .*disk is full/)
    expect(screen.queryByText("Nothing repeats yet.")).toBeNull()
  })

  it("is that nothing repeats, when nothing does", async () => {
    page([])
    expect(await screen.findByText("Nothing repeats yet.")).toBeTruthy()
  })
})

it("says why an event couldn't be opened, and stays here", async () => {
  page([row({ id: 2, title: "Lecture", fixed: true, next: "2026-11-03T10:00", next_id: 7 })], { item: () => refused("no item 7", 404) })
  await userEvent.setup().click(await screen.findByRole("button", { name: "Lecture" }))
  expect(await screen.findByText(/no item 7/i)).toBeTruthy()
  expect(screen.getByText("Next Tue 10am")).toBeTruthy()
})
