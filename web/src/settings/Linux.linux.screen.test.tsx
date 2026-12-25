// Friday for Linux's page (H251–H254): Alex's sample served by a Friday that says it's Friday for Linux
// (FRIDAY_APP_HOST=linux, as Linux/run.sh starts it; test/setup.ts for a *.linux.screen.test.tsx file). Nothing only
// the Mac app connects is offered, keys read as a Linux keyboard has them, "this Mac" reads "this computer", and an
// update goes in when Friday next starts rather than when you quit. Every other screen test is the Mac's page,
// unchanged (their words, ⌘ and all, are held there).

import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, openFriday } from "@/test/friday"
import { openIntegration } from "./screen.test.helpers"

describe("Friday for Linux's page", () => {
  it("is told it's Friday for Linux", async () => {
    expect((await friday.q<{ host: string | null }>("status")).host).toBe("linux")
  })

  it("leaves out of the gallery what only the Mac app connects, and keeps the rest", async () => {
    const app = await openFriday("/settings/integrations")
    await screen.findByRole("button", { name: /^Google Calendar/ })
    await waitFor(() => expect(app.client.isFetching()).toBe(0), { timeout: 20_000 })
    for (const mac of [/^Calendars on this Mac/, /^Your plan on your iPhone/, /^Apple Reminders/, /^Things\b/]) {
      expect(screen.queryByRole("button", { name: mac })).toBeNull()
    }
    for (const kept of [/^Google Calendar/, /^Calendar links/, /^Todoist/, /^Canvas/, /^Gmail/]) {
      expect(screen.getAllByRole("button", { name: kept }).length).toBeGreaterThan(0)
    }
    await app.user.type(screen.getByRole("searchbox", { name: "Search integrations" }), "reminders")
    expect(screen.queryByRole("button", { name: /^Apple Reminders/ })).toBeNull()
  })

  it("has no Mac's calendars in Settings → Calendars, and names the calendar keys as Linux has them", async () => {
    await openFriday("/settings/calendars")
    await screen.findByText("Your calendars")
    expect(screen.queryByText("This Mac’s calendars")).toBeNull()
    expect(document.body.textContent).toContain("Hidden ones come back under Show (Ctrl+Alt+1–9).")
    expect(document.body.textContent).not.toContain("⌥⌘")
  })

  it("lists every shortcut with Ctrl, never ⌘", async () => {
    await openFriday("/settings/shortcuts")
    await screen.findByText("Search everything")
    const keys = () => [...document.querySelectorAll("kbd")].map((k) => k.textContent)
    await waitFor(() => expect(keys()).toContain("Ctrl")) // once the server has said it's Friday for Linux
    expect(keys()).not.toContain("⌘")
    expect(keys()).not.toContain("⌥")
    expect(keys()).toContain("Alt")
    expect(screen.getByText("Search everything, as in other apps")).toBeTruthy()
    expect(screen.queryByText("From any app")).toBeNull() // the Mac app's
  })

  it("puts an update in when Friday next starts, not when you quit", async () => {
    await openFriday("/settings/updates")
    expect(await screen.findByText("When Friday next starts")).toBeTruthy()
    expect(screen.queryByText("When I quit Friday")).toBeNull()
    // in a browser there's nothing to quit it from
    expect(screen.getByText("Restart into a downloaded update right away, or put it in the next time Friday starts: when you next log in.")).toBeTruthy()
  })

  it("in a browser alone, says that what's new in the Inbox isn't told there", async () => {
    // 22 Dec, the review: a computer with no window for Friday was promised notifications nothing sends
    await openFriday("/settings/notifications")
    expect(await screen.findByText("Each new thing in your Inbox that needs you tells you once, from Friday’s own app on this computer. A browser alone doesn’t tell you: look at the Inbox’s count.")).toBeTruthy()
  })

  it("says this computer where the Mac's page says this Mac", async () => {
    await openFriday("/settings/phone")
    expect(await screen.findByText(/Your data stays on this computer\./)).toBeTruthy()
    const macs = (of: Element) => of.textContent?.match(/.{0,80}(this Mac|your Mac).{0,40}/i)?.[0] ?? null
    expect(macs(document.body)).toBeNull()
    const { dialog } = await openIntegration("AI, Ready", "AI")
    await within(dialog).findAllByText(/Claude/)
    expect(macs(dialog)).toBeNull()
  })

  it("names the search key on the plan as Linux has it", async () => {
    await openFriday("/")
    expect(await screen.findByRole("button", { name: "Search (Ctrl+K)" })).toBeTruthy()
  })
})
