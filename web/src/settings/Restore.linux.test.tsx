// @vitest-environment happy-dom
// Going back to a backup, on Friday for Linux. It took steps by hand there, stopping Friday and moving its files (24 Dec,
// the second audit); Friday does it itself now, as on a Mac (24 Dec, the user's answer), and names no Mac.
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it } from "vitest"
import { setOnLinux } from "@/host"
import { onePage } from "@/test/onePage"
import { Integrations } from "./Integrations"

afterEach(() => (cleanup(), setOnLinux(false)))

it("is a button, with nothing to do in a terminal or a file manager, and says nothing of a Mac", async () => {
  setOnLinux(true)
  onePage("2026-12-24", <Integrations />, {
    settings: { gmail: { enabled: false, query: "", sender_domains: [], keywords: [] } },
    status: { host: "linux", config_keys: [], data_dir: "~/.local/share/friday" },
    areas: [], google_calendars: [], mac_calendars: [], integrations: [], mail_app_accounts: [], gmail_app_accounts: [], mail_log: [],
    inbox: { suggestions: [], sources: [] },
    backups: { backups: [], restored: null, come_back: null },
  })
  const box = (await screen.findByText("Back up")).closest(".fr-well") as HTMLElement
  await userEvent.click(await screen.findByRole("button", { name: /^Restore/ }))
  expect(box.textContent).not.toMatch(/Mac|systemctl|friday\.db|data folder/)
})
