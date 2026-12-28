// @vitest-environment happy-dom
// Settings → Calendars behind the iPhone's eye (28 Dec): its words lead only where the phone can go. A key on a keyboard,
// Integrations and the Mac's own System Settings aren't there.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { CalendarsSection } from "./CalendarsSection"

const { phone } = vi.hoisted(() => ({ phone: { on: true } }))
vi.mock("@/api/wire", async (original) => ({
  ...(await original<object>()),
  get IN_THE_APP() {
    return phone.on
  },
}))
afterEach(() => (cleanup(), (phone.on = true)))

const CLASSES = { id: "c", name: "Classes", color: "violet", on: true, account: "you@school.edu" }
const given = (calendars: object[]) => ({
  status: { host: null, decisions: [], timer: null, alongside: [] },
  settings: {
    busy: { count_reminders: false, count_free: false, count_filtered: false, count_all_day: false, calendars: {} },
    calendar_look: { colors: {}, toolbar: [] },
    categories: { filter: null, categories: [] },
    event_kinds: {},
    presets: {},
    gcal: { new_events_to: null, include_all_day: false },
  },
  google_calendars: calendars,
  mac_calendars: [],
  calendar_targets: [],
  calendars_elsewhere: [],
  inbox: { sources: [], suggestions: [] },
})
const words = () => document.body.textContent ?? ""
const NOT_THERE = /[⌘⌥⌃⇧]|Integrations|Privacy & Security|Internet Accounts/

it("says a hidden calendar can still be shown behind the eye", async () => {
  onePage("2026-12-28", <CalendarsSection />, given([CLASSES]))
  await screen.findByRole("group", { name: "Classes on your calendar" })
  expect(screen.getByText(/Behind the eye, you can still show a hidden one on this iPhone\.$/)).toBeTruthy()
  expect(words()).not.toMatch(NOT_THERE)
})

it("with none yet, says they're connected on your Mac, with no link the phone can't open", async () => {
  onePage("2026-12-28", <CalendarsSection />, given([]))
  expect(await screen.findByText("Your calendars appear here once they’re connected in Friday on your Mac.")).toBeTruthy()
  expect(screen.getByText("These appear once Friday on your Mac may read its calendars.")).toBeTruthy()
  expect(words()).not.toMatch(NOT_THERE)
  expect(document.querySelector('a[href^="x-apple"]')).toBeNull()
})

it("on the Mac they lead where they did", async () => {
  phone.on = false
  onePage("2026-12-28", <CalendarsSection />, given([CLASSES]))
  expect(await screen.findByText(/Hidden ones come back under Show \(⌥⌘1–9\)\.$/)).toBeTruthy()
  cleanup()
  onePage("2026-12-28", <CalendarsSection />, given([]))
  expect(await screen.findByText(/^Your calendars appear here once the Mac app or Google is connected \(Settings → Integrations\)\.$/)).toBeTruthy()
  expect(screen.getByRole("link", { name: "Internet Accounts" })).toBeTruthy()
})
