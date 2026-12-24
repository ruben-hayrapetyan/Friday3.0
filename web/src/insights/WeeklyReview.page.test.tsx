// @vitest-environment happy-dom
// The week's review with its week given to it: what's coming up, said as the rest of Friday says it.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { WeeklyReview } from "./WeeklyReview"

afterEach(() => (cleanup(), vi.restoreAllMocks()))

// 24 Dec, the audit: a flight Thursday at 4am, as the day starts, was coming up "Wed, end of day"
it("an event that starts as the day does is said by its start; work due then, by the day before's end", async () => {
  const coming = [{ item_id: 1, title: "Flight", area: null, note: "fixed", when: "2026-12-24T04:00" }, { item_id: 2, title: "Essay", area: null, note: "due", when: "2026-12-24T04:00" }]
  const week = { start: "2026-12-21", end: "2026-12-27", areas: [], groups: [], deadlines: [], finished: [], carried: [], coming, note: {}, last_note: null }
  onePage("2026-12-23", <WeeklyReview />, { week_review: week, paces: { default: "Normal", paces: { Normal: {} }, now_label: "Normal", now_dials: {}, period_end: null }, settings: {} })
  const said = async (title: string) => (await screen.findByText(title)).closest(".fr-row")?.textContent
  expect(await said("Flight")).toBe("FlightThu 4am")
  expect(await said("Essay")).toBe("EssayWed, end of day")
})
