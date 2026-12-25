// @vitest-environment happy-dom
// Settings → Calendars with no calendar listed yet, on Friday for Linux (23 Dec, the audit): it promised a calendar
// link's calendars would be listed there, which they never are, and Google's box pointed at a Mac app above it.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, expect, it } from "vitest"
import { setOnLinux } from "@/host"
import { onePage } from "@/test/onePage"
import { Calendars } from "./Calendars"
import { CalendarsSection } from "./CalendarsSection"

afterEach(() => (cleanup(), setOnLinux(false)))

const given = (host: string | null) => ({
  status: { host, decisions: [], timer: null, alongside: [] },
  settings: {
    busy: { count_reminders: false, count_free: false, count_filtered: false, count_all_day: false, calendars: {} },
    calendar_look: { hidden: [], colors: {}, auto: false },
    categories: { filter: null, list: [], categories: [] },
    event_kinds: {},
    presets: {},
    gcal: { new_events_to: null, include_all_day: false },
  },
  google_calendars: [],
  mac_calendars: [],
  inbox: { sources: [{ id: 1, kind: "ics", name: "Classes", enabled: true }], suggestions: [] },
})

it("says which calendars will be listed, and that a link's events are planned around", async () => {
  onePage("2026-12-24", <CalendarsSection />, given("linux"))
  const said = await screen.findByText(/^Google.s calendars and this computer.s/)
  expect(said.textContent).toBe("Google’s calendars and this computer’s are listed here once connected (Settings → Integrations). Everything in a calendar link is planned around.")
})

it("names no Mac app under Google's calendars, which Linux doesn't have", async () => {
  onePage("2026-12-24", <Calendars />, given("linux"))
  // once the server has said it's Friday for Linux (host.ts)
  await screen.findByText("Google's calendars appear after the first sync once Google is connected (Settings → Integrations → Google Calendar).")
})

it("on a Mac, both name the Mac app as before", async () => {
  onePage("2026-12-24", <Calendars />, given(null))
  expect((await screen.findByText(/^Google's calendars appear/)).textContent).toContain("or through the Mac app above")
  cleanup()
  onePage("2026-12-24", <CalendarsSection />, given(null))
  expect(await screen.findByText("Your calendars appear here once the Mac app or Google is connected (Settings → Integrations).")).toBeTruthy()
})
