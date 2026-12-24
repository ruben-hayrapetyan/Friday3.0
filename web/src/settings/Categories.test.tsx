// @vitest-environment happy-dom
// Merging a category with nothing left to save (24 Dec, the audit): after a letter typed and taken back, the merged one
// stood there as a change of yours, and Save made it again.
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"
import { never, onePage } from "@/test/onePage"
import { CalendarsSection } from "./CalendarsSection"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const category = (name: string) => ({ name, slug: name.toLowerCase(), color: "graphite", pattern: name.toLowerCase(), note: null })
const settings = {
  busy: { count_filtered: true, count_free: true, count_reminders: true, calendars: {} }, calendar_look: { colors: {}, toolbar: [] }, event_kinds: {}, gcal: { new_events_to: null },
  categories: { categories: [category("Meeting"), category("Social")], filter: null },
}

it("leaves the list without it, and nothing to save", async () => {
  onePage("2026-11-12", <CalendarsSection />, { settings, areas: [], google_calendars: [], mac_calendars: [], google_connect_status: { state: "idle", accounts: [] }, inbox: { suggestions: [], sources: [] }, category_merge: () => never() })
  const user = userEvent.setup()
  const names = () => (screen.getAllByRole("textbox", { name: "Category name" }) as HTMLInputElement[]).map((b) => b.value)
  await vi.waitFor(() => expect(names()).toEqual(["Meeting", "Social"]))
  await user.type(screen.getAllByRole("textbox", { name: "Category name" })[1], "x{Backspace}")
  expect(screen.queryByRole("button", { name: "Save categories" })).toBeNull()
  await user.click(screen.getByRole("button", { name: "Merge Social into" }))
  await user.click(screen.getByRole("option", { name: "Meeting" }))
  await vi.waitFor(() => expect(names()).toEqual(["Meeting"])) // at once, before the server has answered
  expect(screen.queryByRole("button", { name: "Save categories" })).toBeNull()
})
