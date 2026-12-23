// The desktop's own calendars on Friday for Linux's page (22 Dec: "why don't the linux ppl js sign into google the
// same way as mac does"): once their reader (Linux/calendars.py) has sent them, they show where the Mac's do, in this
// computer's words, with Google added in its Settings → Online Accounts; a desktop without them keeps the private
// link, and one that only lacks the library says what to install. The reader is played here, over HTTP, as it speaks.

import { screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { friday, openFriday, waitForSent } from "@/test/friday"
import { answer, openIntegration } from "./screen.test.helpers"

const DESKTOP = [
  { id: "g-1", name: "Choir", account: "aj452@example.com", type: "caldav", color: "#3584e4", writable: true },
  { id: "system-calendar", name: "House", account: "On This Computer", type: "local", writable: true },
  { id: "holidays", name: "Holidays", account: "aj452@example.com", type: "subscription", writable: false },
]

// Google's sign-in as a download has it: no client of Friday's, no account
const PUBLIC = { state: "idle", client_file: false, calendar: false, gmail: false, events: false, accounts: [] }

const undo: (() => void)[] = []
afterEach(() => {
  while (undo.length) undo.pop()!()
})

const send = () => {
  const day = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString().replace(/\.\d+Z$/, "+00:00")
  return friday.c("mac_sync", { calendars: DESKTOP, events: [], since: day(-1), until: day(360) })
}

/** The status with the reader's word in it: no reader runs beside a test's Friday. */
function stands(word: string) {
  const real = window.fetch
  const said = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const got = await real(input, init)
    if (!String(input instanceof Request ? input.url : input).includes("/api/q/status")) return got
    return new Response(JSON.stringify({ ...(await got.json()), desktop_calendars: word }), { headers: { "content-type": "application/json" } })
  }) as typeof fetch
  window.fetch = said
  globalThis.fetch = said
  undo.push(() => {
    window.fetch = real
    globalThis.fetch = real
  })
}

const noMac = (el: Element) => expect(el.textContent?.match(/.{0,60}\bMac\b.{0,40}/)?.[0] ?? null).toBeNull()

async function bringIn() {
  const app = await openFriday("/")
  await app.user.keyboard("{Meta>}k{/Meta}")
  await app.user.type(await screen.findByRole("textbox", { name: "Search" }), "set up")
  await app.user.click(await screen.findByRole("button", { name: /^Set up Friday/ }))
  for (let i = 0; i < 25 && !screen.queryByText("A calendar link"); i++) {
    await app.user.click(await screen.findByRole("button", { name: /^(Next stop|Start walking|Continue)$/ }))
  }
  expect(screen.getByText("A calendar link")).toBeTruthy()
  return app
}

describe("a desktop without calendars Friday can read", () => {
  it("has no box for them, and Setup asks for Google's private link", async () => {
    undo.push(answer("google_connect_status", () => ({ json: PUBLIC })))
    await bringIn()
    expect(screen.getByText(/Paste your calendar's private link/)).toBeTruthy()
    expect(screen.queryByText(/python3-gi/)).toBeNull()
  })

  it("that only lacks the library says what to install, in Setup and in Google Calendar's box", async () => {
    stands("package")
    undo.push(answer("google_connect_status", () => ({ json: PUBLIC })))
    await bringIn()
    expect(screen.getByText(/python3-gi gir1\.2-ecal-2\.0/)).toBeTruthy()
    expect(screen.getByText(/dnf install python3-gobject evolution-data-server/)).toBeTruthy()
    expect(screen.getByText(/Paste your calendar's private link/)).toBeTruthy() // meanwhile
  })

  it("says so when reading them broke, and not what to install", async () => {
    stands("failed")
    undo.push(answer("google_connect_status", () => ({ json: PUBLIC })))
    await bringIn()
    // no time (23 Dec, the audit): it said every minute, and a reader that had ended is started again every ten
    expect(screen.getByText("Friday couldn't read this computer's own calendars. It keeps trying.")).toBeTruthy()
    expect(screen.queryByText(/python3-gi/)).toBeNull()
  })

  it("points someone in Google Calendar's box to the private link", async () => {
    undo.push(answer("google_connect_status", () => ({ json: PUBLIC })))
    const { dialog, user } = await openIntegration(/^Google Calendar/, "Google Calendar")
    if (!within(dialog).queryByText(/Most people don't need this/)) await user.click(within(dialog).getByRole("button", { name: /^Advanced: Google/ }))
    expect(within(dialog).getByText(/Most people don't need this: paste your calendar's private link instead \(Calendar links/)).toBeTruthy()
    noMac(dialog)
  })
})

describe("a desktop with calendars", () => {
  it("shows them in their box, by account, and how to add Google to this computer", async () => {
    await send()
    const { dialog, user } = await openIntegration("Calendars on this computer, Reading 2", "Calendars on this computer")
    expect(within(dialog).getByText("aj452@example.com")).toBeTruthy()
    expect(within(dialog).getByText("On This Computer")).toBeTruthy()
    expect(within(dialog).getByText(/Holidays left off/)).toBeTruthy()
    expect(dialog.textContent).toContain("In Settings → Online Accounts, choose the account, sign in and keep Calendar on")
    expect(within(dialog).queryByRole("link")).toBeNull() // the Mac's links open System Settings
    noMac(dialog)
    await user.click(within(dialog).getByRole("button", { name: "Choose which calendars count" }))
    await waitFor(() => expect(window.location.hash).toBe("#/settings/calendars"))
  })

  it("finds the box by what people look for, and still leaves out the Mac app's others", async () => {
    await send()
    const { user } = await openFriday("/settings/integrations")
    await screen.findByRole("button", { name: /^Calendars on this computer/ })
    await user.type(screen.getByRole("searchbox", { name: "Search integrations" }), "nextcloud")
    expect(screen.getByRole("button", { name: /^Calendars on this computer/ })).toBeTruthy()
    for (const mac of [/^Calendars on this Mac/, /^Your plan on your iPhone/, /^Apple Reminders/, /^Things\b/]) expect(screen.queryByRole("button", { name: mac })).toBeNull()
  })

  it("lists each one in Settings → Calendars, and offers those that take changes for new events", async () => {
    await send()
    const { user } = await openFriday("/settings/calendars")
    expect(await screen.findByText("This computer’s calendars")).toBeTruthy()
    const row = screen.getByRole("button", { name: /^On this computer/ })
    await user.click(row)
    expect(screen.getByRole("switch", { name: "Read Holidays" }).getAttribute("aria-checked")).toBe("false")
    expect(screen.getByTitle("This computer doesn't let you change this calendar's events")).toBeTruthy()
    noMac(document.body)
    await user.click(screen.getByRole("switch", { name: "Read Holidays" }))
    expect((await waitForSent("calendar_set")).body).toEqual({ id: "holidays", on: true, mac: true })
    await user.click(screen.getByRole("button", { name: "New events go to" }))
    expect(screen.getByText("aj452@example.com, through this computer")).toBeTruthy()
  })

  it("comes first in Setup, before the private link", async () => {
    await send()
    await bringIn()
    expect(await screen.findByText("The calendars on this computer")).toBeTruthy()
    expect(document.body.textContent).toContain("In Settings → Online Accounts choose Google, sign in, and keep Calendar on.")
    expect(screen.queryByText(/Paste your calendar's private link/)).toBeNull()
    expect(screen.queryByText(/Add an account to this Mac/)).toBeNull()
  })

  it("sends Homebase's shifts, and someone in Google Calendar's box, to it", async () => {
    await send()
    undo.push(answer("google_connect_status", () => ({ json: PUBLIC })))
    const { dialog, user } = await openIntegration(/^Homebase/, "Homebase")
    expect(dialog.textContent).toContain("Friday then reads your shifts through Calendars on this computer")
    noMac(dialog)
    await user.click(within(dialog).getByRole("button", { name: "Calendars on this computer" }))
    const box = screen.getByRole("dialog", { name: "Calendars on this computer" })
    await user.click(within(box).getByRole("button", { name: "Close" }))
    await user.click(screen.getByRole("button", { name: /^Google Calendar/ }))
    const google = await screen.findByRole("dialog", { name: "Google Calendar" })
    if (!within(google).queryByText(/Most people don't need this/)) await user.click(within(google).getByRole("button", { name: /^Advanced: Google/ }))
    expect(within(google).getByText(/add your Google account to this computer for its calendars \(Calendars on this computer, at the top\)/)).toBeTruthy()
  })
})
