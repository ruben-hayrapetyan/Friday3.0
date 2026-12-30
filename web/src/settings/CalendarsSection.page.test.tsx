// @vitest-environment happy-dom
// Settings → Calendars where the calendars are another device's (25 Dec, change 1): a phone's page can't read Google's
// or the Mac's, but the laptop's are on its plan all the same, so what they count as is chosen here too.
import { cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { CalendarsSection } from "./CalendarsSection"

const { page } = vi.hoisted(() => ({ page: { on: true } }))
vi.mock("@/api/wire", async (original) => ({
  ...(await original<object>()),
  get IN_PAGE() {
    return page.on
  },
}))
afterEach(() => (cleanup(), (page.on = true)))

const settings = {
  busy: { count_reminders: false, count_free: false, count_filtered: false, count_all_day: false, calendars: {} },
  calendar_look: { colors: {}, toolbar: [] },
  categories: { filter: null, categories: [] },
  event_kinds: {},
  presets: {},
  gcal: { new_events_to: null, include_all_day: false },
}
const given = (more: object = {}) => ({
  status: { host: null, decisions: [], timer: null, alongside: [] },
  settings,
  google_calendars: [],
  mac_calendars: [],
  calendar_targets: [],
  calendars_elsewhere: [],
  settings_set: { result: {}, command_id: 1 },
  inbox: { sources: [], suggestions: [] },
  ...more,
})
const LAPTOPS = {
  calendars_elsewhere: [
    { id: "c", name: "Classes", color: "violet", account: "you@school.edu", device: "Laptop" },
    { id: "h", name: "Home", color: null, account: "iCloud", device: "Laptop" },
  ],
  calendar_targets: [
    { id: "c", name: "Classes", via: "google", account: "you@school.edu", color: "violet", device: "Laptop" },
    { id: "h", name: "Home", via: "mac", account: "iCloud", color: null, device: "Laptop" },
    { id: "f", name: "Family", via: "mac", account: null, color: null, device: "Laptop" },
  ],
}

it("a page by itself has none to choose about", async () => {
  onePage("2026-12-24", <CalendarsSection />, given())
  await screen.findByText("Time around events")
  for (const gone of ["Your calendars", "New events go to", "What counts as busy"]) expect(screen.queryByText(gone)).toBeNull()
})

it("the laptop's are listed under its name, each to plan around, show or hide", async () => {
  const user = userEvent.setup()
  const { asked } = onePage("2026-12-24", <CalendarsSection />, given(LAPTOPS))
  await screen.findByText("On Laptop")
  for (const name of ["Classes", "Home"]) expect(screen.getByRole("group", { name: `${name} on your calendar` })).toBeTruthy()
  expect(screen.queryByText(/appear here once/)).toBeNull()
  expect(screen.queryByText(/^This (Mac|device|computer).s calendars/)).toBeNull() // it reads none itself
  await user.click(within(screen.getByRole("group", { name: /^Classes/ })).getByText("Just show it"))
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ name: "settings_set", body: { key: "busy", value: { calendars: { Classes: false } } } }))
})

it("and new events may go to them, each saying through what", async () => {
  const user = userEvent.setup()
  onePage("2026-12-24", <CalendarsSection />, given(LAPTOPS))
  await user.click(await screen.findByRole("button", { name: "New events go to" }))
  const said = screen.getAllByRole("option").map((o) => o.textContent)
  expect(said).toEqual(["Only FridayNot saved to a calendar", "Classesyou@school.edu", "HomeiCloud, through Laptop", "FamilyThrough Laptop"])
})

it("on a computer with calendars of its own, both are listed", async () => {
  page.on = false
  const mine = { id: "w", name: "Work", on: true, writable: true, account: "you@school.edu", color: null, kind: "auto", trusted: true, primary: false, last_sync: null, error: null }
  onePage("2026-12-24", <CalendarsSection />, given({ ...LAPTOPS, google_calendars: [mine] }))
  await screen.findByText("On Laptop")
  for (const name of ["Work", "Classes", "Home"]) expect(screen.getAllByRole("group", { name: `${name} on your calendar` })).toHaveLength(1)
})
