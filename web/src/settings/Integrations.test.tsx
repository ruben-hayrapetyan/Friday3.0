// @vitest-environment happy-dom
// Settings → Integrations, its boxes with their answers given (24 Dec, the audit): what each says is of the mailbox or
// link it's about, Return sends what's in a box, and the steps are ones that work on this computer.
import { act, cleanup, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { never, onePage } from "@/test/onePage"
import { CATALOG } from "./gallery"
import { ConnectGoogle, TERMINAL } from "./GoogleConnect"
import { AddFeed, Integrations } from "./Integrations"
import { LinkIntegration } from "./LinkIntegration"
import { MailLog } from "./MailLog"
import { OutlookMail } from "./TokenIntegration"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const TODAY = "2026-11-12"
const ok = (message = "Done") => ({ result: { message }, command_id: 1, generation: 0 })
const entry = (id: string) => CATALOG.find((e) => e.id === id)!
const source = (over: object) => ({ id: 1, kind: "ics", name: "Moodle", enabled: true, last_sync: null, last_error: null, service: null, account: null, ...over })
const base = { settings: { gmail: { enabled: true, query: "q", sender_domains: [], keywords: [] } }, areas: [], status: { config_keys: [], data_dir: "~/.local/share/friday" }, google_calendars: [], mac_calendars: [], integrations: [], mail_app_accounts: [], gmail_app_accounts: [], mail_log: [] }

describe("removing a school's or a job's link from its own box", () => {
  it("takes what it brought that waits with it, as under Calendar links", async () => {
    const page = onePage(TODAY, <LinkIntegration entry={entry("moodle")} />, { ...base, inbox: { suggestions: [], sources: [source({ id: 7, service: "moodle" })] }, source_remove: ok("Removed") })
    await userEvent.setup().click(await screen.findByRole("button", { name: "Remove" }))
    await vi.waitFor(() => expect(page.asked.filter((a) => a.name === "source_remove").map((a) => a.body)).toEqual([{ id: 7, forget: true }]))
  })
})

describe("the mail read lately", () => {
  const mail = (over: object) => ({ id: 1, subject: "Welcome to CHEM", sender: "Prof", received: `${TODAY}T09:00`, status: "read", why: null, found: 0, ...over })
  it("says what was left out of a message that was read, not as a failure", async () => {
    onePage(TODAY, <MailLog />, { ...base, mail_log: [mail({ why: "Left out: Syllabus.pdf is over 5 MB" }), mail({ id: 2, status: "failed", why: "Broke" }), mail({ id: 3 })] })
    const said = await screen.findByText("Left out: Syllabus.pdf is over 5 MB")
    expect(said.style.color).toBe("var(--fr-warn)")
    expect(screen.getByText("Broke").style.color).toBe("var(--fr-due)")
  })
})

describe("when a mailbox was last read", () => {
  const box = async (name: string, accounts: object[], sources: object[]) => {
    onePage(TODAY, <Integrations />, { ...base, mail_app_accounts: accounts, inbox: { suggestions: [], sources } })
    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name: new RegExp(`^${name}, `) }))
    return within(await screen.findByRole("dialog", { name }))
  }
  const icloud = (over: object) => ({ provider: "icloud", name: "iCloud Mail", address: "a@icloud.com", last_sync: null, last_error: null, ...over })
  const gmail = source({ id: 9, kind: "gmail", name: "Gmail", account: "a@gmail.com", last_sync: `${TODAY}T15:05` })

  it("is its own, not another mailbox's", async () => {
    const dialog = await box("iCloud Mail", [icloud({ last_sync: `${TODAY}T08:00` })], [gmail])
    expect(await dialog.findByText("Last read 8am")).toBeTruthy()
  })

  it("is nothing when it couldn't be read: the time is of a try that failed", async () => {
    const dialog = await box("iCloud Mail", [icloud({ last_sync: `${TODAY}T15:00`, last_error: "iCloud Mail didn't accept the app password" })], [gmail])
    await dialog.findByRole("button", { name: "Sync now" })
    expect(dialog.queryByText(/^Last read/)).toBeNull()
    expect(dialog.queryByText("Not read yet")).toBeNull()
  })

  it("says it isn't read yet when it's new", async () => {
    const dialog = await box("iCloud Mail", [icloud({})], [gmail])
    expect(await dialog.findByText("Not read yet")).toBeTruthy()
  })

  it("in Gmail's box is a Gmail's that was read", async () => {
    const mail = source({ id: 10, kind: "mail", name: "iCloud Mail", last_sync: `${TODAY}T16:00` })
    const refused = source({ id: 11, kind: "gmail", name: "Gmail 2", account: "b@gmail.com", last_sync: `${TODAY}T15:30`, last_error: "no" })
    onePage(TODAY, <Integrations />, { ...base, gmail_app_accounts: ["a@gmail.com", "b@gmail.com"], google_connect_status: { state: "idle", client_file: false, calendar: false, accounts: [] }, inbox: { suggestions: [], sources: [gmail, mail, refused] } })
    await userEvent.setup().click(await screen.findByRole("button", { name: /^Gmail, / }))
    expect(await within(await screen.findByRole("dialog", { name: "Gmail" })).findByText("Last read 3:05pm")).toBeTruthy()
  })
})

describe("the Calendar link box", () => {
  it("adds the link on Return, once, and nothing that isn't one", async () => {
    const page = onePage(TODAY, <AddFeed />, { ...base, inbox: { suggestions: [], sources: [] }, source_add: () => never() })
    const user = userEvent.setup()
    const box = screen.getByRole("textbox", { name: "Calendar link" })
    const added = () => page.asked.filter((a) => a.name === "source_add").map((a) => a.body.url)
    await user.type(box, "canvas{Enter}")
    expect(added()).toEqual([])
    await user.clear(box)
    await user.type(box, "webcal://canvas.edu/f.ics{Enter}{Enter}")
    expect(added()).toEqual(["https://canvas.edu/f.ics"])
  })
})

describe("signing in to Google from Terminal", () => {
  const access = { state: "idle", message: null, url: null, account: null, calendar: false, gmail: false, events: false, accounts: [] }
  it("is offered only where the command is installed", async () => {
    for (const client_file of [true, false]) {
      for (const terminal of [true, false]) {
        const page = onePage(TODAY, <ConnectGoogle />, { ...base, google_connect_status: { ...access, client_file, terminal } })
        await vi.waitFor(() => expect(page.client.getQueryData(["google_connect_status"])).toBeTruthy())
        await screen.findAllByRole("button")
        expect(!!screen.queryByText(TERMINAL), `${client_file} ${terminal}`).toBe(terminal)
        cleanup()
      }
    }
  })
})

it("restoring a backup is a button, not steps with files in your data folder", async () => {
  // until 24 Dec it said which files to move out of the data folder and what to name the backup (Restore.test.tsx has the rest)
  onePage(TODAY, <Integrations />, { ...base, inbox: { suggestions: [], sources: [] }, backups: { backups: [], restored: null, come_back: null } })
  expect(await screen.findByRole("button", { name: "Restore…" })).toBeTruthy()
  expect(document.body.textContent).not.toMatch(/data folder|friday\.db|quit Friday/)
})

describe("signing in to Outlook again", () => {
  const outlook = (over: object) => ({ provider: "outlook", name: "Outlook", address: "a@outlook.com", last_sync: `${TODAY}T08:00`, last_error: null, ...over })
  async function waiting(before: object[]) {
    let boxes = before
    vi.stubGlobal("open", vi.fn())
    const page = onePage(TODAY, <OutlookMail entry={entry("outlook_mail")} />, { ...base, mail_app_accounts: () => boxes, integration_token_page: { ready: true, url: null }, integration_sign_in: { result: { url: "https://login.microsoft.com/x" }, command_id: null, generation: 0 } })
    const button = await screen.findByRole("button", { name: "Sign in with Outlook" })
    await vi.waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false))
    await userEvent.setup().click(button)
    await screen.findByText(/^Finish on Outlook's page/)
    const now = async (after: object[]) => {
      boxes = after
      await act(async () => void (await page.client.refetchQueries({ queryKey: ["mail_app_accounts"] })))
    }
    return { now, still: () => !!screen.queryByText(/^Finish on Outlook's page/) }
  }

  it("stops waiting once the mailbox that asked for it reads again", async () => {
    const { now, still } = await waiting([outlook({ last_error: "Sign in again" })])
    await now([outlook({ last_error: "Sign in again" })])
    expect(still()).toBe(true)
    await now([outlook({ last_error: null, last_sync: null })])
    await vi.waitFor(() => expect(still()).toBe(false))
  })

  it("stops for one with nothing wrong too: it's to be read again", async () => {
    const { now, still } = await waiting([outlook({})])
    await now([outlook({ last_sync: `${TODAY}T08:30` })]) // its usual reading: not the sign-in
    expect(still()).toBe(true)
    await now([outlook({ last_sync: null })])
    await vi.waitFor(() => expect(still()).toBe(false))
  })

  it("stops for a new mailbox, though another went meanwhile", async () => {
    const { now, still } = await waiting([outlook({})])
    await now([outlook({ address: "b@outlook.com", last_sync: null })])
    await vi.waitFor(() => expect(still()).toBe(false))
  })
})
