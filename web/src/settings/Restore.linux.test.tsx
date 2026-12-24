// @vitest-environment happy-dom
// The steps to restore a backup, on Friday for Linux (24 Dec, the second audit): "quit Friday" was read as closing its
// window or tab, which leaves Friday running, and its data was swapped under it.
import { cleanup, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { setOnLinux } from "@/host"
import { onePage } from "@/test/onePage"
import { Integrations } from "./Integrations"

afterEach(() => (cleanup(), vi.unstubAllGlobals(), setOnLinux(false)))

const shown = (host: string | null) =>
  onePage("2026-12-24", <Integrations />, {
    settings: { gmail: { enabled: false, query: "", sender_domains: [], keywords: [] } },
    status: { host, config_keys: [], data_dir: "~/.local/share/friday" },
    areas: [], google_calendars: [], mac_calendars: [], integrations: [], mail_app_accounts: [], gmail_app_accounts: [], mail_log: [],
    inbox: { suggestions: [], sources: [] },
  })
const steps = async () => (await screen.findByText(/^To restore one: /)).textContent

it("in a browser, says the command that stops it and where to open it again", async () => {
  shown("linux")
  await waitFor(async () => expect(await steps()).toMatch(/^To restore one: stop Friday by typing systemctl --user stop friday in a terminal, open its data folder \(~\/\.local\/share\/friday\), move/))
  expect(await steps()).toMatch(/then open Friday from your apps\.$/)
})

it("in its own window, says how to quit it, not only close it", async () => {
  vi.stubGlobal("fridayHere", () => Promise.resolve({ keys: true, asks: false, tray: true, login: true }))
  shown("linux")
  await waitFor(async () => expect(await steps()).toMatch(/^To restore one: quit Friday with Ctrl\+Q \(closing its window leaves it running\), open its data folder/))
  expect(await steps()).toMatch(/then open Friday from your apps\.$/)
})

it("on a Mac, as before", async () => {
  shown(null)
  await waitFor(async () => expect(await steps()).toMatch(/^To restore one: quit Friday, open its data folder \(~/))
  expect(await steps()).toMatch(/then open Friday\.$/)
})
