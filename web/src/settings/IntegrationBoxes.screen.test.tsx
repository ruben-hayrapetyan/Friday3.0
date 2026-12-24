// The integration boxes as the audit of 23 Dec found them: what a box said or did that wasn't so. On this Mac opens the
// models without taking the AI you have away; what can't be undone asks first; a mail box has its own filters; a broken
// calendar link takes a new one in its row; pressed twice, one thing; and each error in Friday's words. Answers a real
// service would give are stood in for: nothing here reaches one.

import { cleanup, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { friday, holdCommand, sent, waitForSent } from "@/test/friday"
import { answer, answered, done, openIntegration, refused } from "./screen.test.helpers"

// A sign-in page is never opened here
window.open = (() => null) as typeof window.open

const undo: (() => void)[] = []
afterEach(() => {
  while (undo.length) undo.pop()!()
  vi.restoreAllMocks()
})

const openBox = (box: string | RegExp, dialog = String(box).split(", ")[0]) => openIntegration(box, dialog)
const sends = (name: string) => sent.filter((s) => s.name === name)

type Inbox = { sources: Record<string, unknown>[]; llm: Record<string, unknown> } & Record<string, unknown>
const inbox = () => friday.q<Inbox>("inbox")
const source = (over: Record<string, unknown>) => ({ id: 900, kind: "gmail", name: "Gmail", trusted: false, enabled: true, last_sync: null, last_error: null, service: null, account: null, ...over })
/** The Inbox's answer with these sources (and AI) in place of the sample's. */
async function withSources(sources: Record<string, unknown>[], llm: Record<string, unknown> = {}) {
  const real = await inbox()
  undo.push(answer("inbox", () => ({ json: { ...real, sources, llm: { ...real.llm, ...llm } } })))
}

const OFFLINE = "OSError: [Errno 8] nodename nor servname provided, or not known"
const OFFLINE_SAID = "Couldn't reach the internet; reads again once you're online"

const catalog = [{ name: "gemma3:4b", label: "Gemma 3 4B (Google)", size_gb: 3.3, note: "", here: false, friday: false }]
const running = { running: true, warning: "Runs on this Mac.", catalog, others: [], download: null as unknown, active: null }

describe("On this Mac, for the AI", () => {
  // 23 Dec, the audit: the click alone switched Claude off, so mail waited unread while the page said "until then the AI
  // you had stays"
  it("only opens the models: the AI you had stays until a model is in use, and going back sends nothing", async () => {
    let download: unknown = null
    undo.push(answer("local_models", () => ({ json: { ...running, download } })))
    undo.push(answer("local_model_use", () => ((download = { name: "gemma3:4b", status: "downloading", completed: 1e9, total: 3.3e9, error: null }), done({ message: "Downloading" }))))
    const { user, dialog, client } = await openBox("AI, Ready")
    const which = within(dialog).getByRole("radiogroup", { name: "Which AI" })
    const local = within(which).getByRole("radio", { name: /^On this Mac/ })
    sent.length = 0
    await user.click(local)
    expect(await within(dialog).findByText("Gemma 3 4B (Google)")).toBeTruthy()
    expect(local.getAttribute("aria-checked")).toBe("true")
    expect(within(dialog).getByText("Friday reads with Claude.")).toBeTruthy()
    expect(sends("settings_set")).toHaveLength(0)
    // back to Claude: nothing was switched, so nothing is asked or sent
    await user.click(within(which).getByRole("radio", { name: /^Claude/ }))
    expect(within(dialog).queryByRole("alertdialog")).toBeNull()
    expect(within(dialog).queryByText("Gemma 3 4B (Google)")).toBeNull()
    expect(sends("settings_set")).toHaveLength(0)
    // a model chosen: Friday switches to it itself, once it's here
    await user.click(local)
    await user.click(await within(dialog).findByRole("button", { name: "Download · 3.3 GB" }))
    expect((await waitForSent("local_model_use")).body).toEqual({ name: "gemma3:4b" })
    await answered(client)
    expect(await within(dialog).findByText(/until then the AI you had stays/)).toBeTruthy()
    download = { ...(download as object), status: "failed", error: "no space left on device" }
    await client.invalidateQueries({ queryKey: ["local_models"] })
    expect(await within(dialog).findByText(/no space left on device\. The AI you had stays\./)).toBeTruthy()
    expect(sends("settings_set")).toHaveLength(0)
    expect((await friday.q<{ llm: { provider: string } }>("settings")).llm.provider).toBe("claude")
  })

  it("doesn't check the AI you had under the models, nor say its problem there", async () => {
    undo.push(answer("local_models", () => ({ json: running })))
    await withSources([], { ready: false, why: "Add an Anthropic API key in Settings → Integrations → AI" })
    const { user, dialog } = await openBox("AI, Not set up")
    expect(within(dialog).getByText("Add an Anthropic API key")).toBeTruthy()
    await user.click(within(dialog).getByRole("radio", { name: /^On this Mac/ }))
    await within(dialog).findByText("Gemma 3 4B (Google)")
    expect(within(dialog).queryByText("Add an Anthropic API key")).toBeNull()
    expect(within(dialog).queryByRole("button", { name: "Check it works" })).toBeNull()
  })
})

describe("what can't be undone asks first", () => {
  // 23 Dec, the audit: one click on Remove deleted an app password, a sign-in or a key, and no Undo could bring it back
  it("the AI's key: Keep keeps it, Remove removes it; and a key being replaced can be left as it is", async () => {
    await friday.c("ai_key_set", { provider: "claude", key: "sk-ant-test-0000" })
    const { user, dialog } = await openBox("AI, Ready")
    sent.length = 0
    await user.click(await within(dialog).findByRole("button", { name: "Remove" }))
    expect(within(dialog).getByText(/^Remove this key\? /)).toBeTruthy()
    expect(sends("ai_key_set")).toHaveLength(0)
    await user.click(within(dialog).getByRole("button", { name: "Keep" }))
    expect(within(dialog).queryByText(/^Remove this key\? /)).toBeNull()
    // Replace, then Cancel: the key saved stays, and what was typed is gone (23 Dec, the audit: no way back)
    await user.click(within(dialog).getByRole("button", { name: "Replace" }))
    await user.type(within(dialog).getByLabelText("Anthropic API key"), "sk-half")
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }))
    expect(within(dialog).getByText(/^A key is saved/)).toBeTruthy()
    await user.click(within(dialog).getByRole("button", { name: "Replace" }))
    expect((within(dialog).getByLabelText("Anthropic API key") as HTMLInputElement).value).toBe("")
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }))
    expect(sends("ai_key_set")).toHaveLength(0)
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    expect((await waitForSent("ai_key_set")).body).toEqual({ provider: "claude", key: "" })
    // with no key saved there's nothing to cancel back to
    expect(await within(dialog).findByLabelText("Anthropic API key")).toBeTruthy()
    expect(within(dialog).queryByRole("button", { name: "Cancel" })).toBeNull()
  })

  it("a Gmail's app password", async () => {
    undo.push(answer("gmail_app_accounts", () => ({ json: ["alex@gmail.com"] })))
    undo.push(answer("gmail_app_set", () => done({ message: "Removed" })))
    const { user, dialog } = await openBox("Gmail, Connected")
    sent.length = 0
    await user.click(await within(dialog).findByRole("button", { name: "Remove" }))
    expect(within(dialog).getByText(/^Remove alex@gmail\.com\? .*app password/)).toBeTruthy()
    await user.click(within(dialog).getByRole("button", { name: "Keep" }))
    expect(sends("gmail_app_set")).toHaveLength(0)
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    expect((await waitForSent("gmail_app_set")).body).toEqual({ address: "alex@gmail.com", password: "" })
  })

  it("another mailbox's app password, and Outlook's sign-in", async () => {
    undo.push(answer("mail_app_accounts", () => ({ json: [{ provider: "icloud", name: "iCloud Mail", address: "alex@icloud.com" }, { provider: "outlook", name: "Outlook", address: "alex@outlook.com" }] })))
    undo.push(answer("mail_app_forget", () => done({ message: "Removed" })))
    const first = await openBox("iCloud Mail, Connected")
    sent.length = 0
    await first.user.click(within(first.dialog).getByRole("button", { name: "Stop reading" }))
    expect(within(first.dialog).getByText(/^Stop reading alex@icloud\.com\? .*app password/)).toBeTruthy()
    expect(sends("mail_app_forget")).toHaveLength(0)
    await first.user.click(within(first.dialog).getByRole("button", { name: "Stop reading" }))
    expect((await waitForSent("mail_app_forget")).body).toEqual({ address: "alex@icloud.com" })
    first.unmount()
    const { user, dialog } = await openBox("Outlook, Connected")
    sent.length = 0
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    expect(within(dialog).getByText(/^Remove alex@outlook\.com\? .*sign-in/)).toBeTruthy()
    await user.click(within(dialog).getByRole("button", { name: "Keep" }))
    expect(sends("mail_app_forget")).toHaveLength(0)
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    await user.click(within(dialog).getByRole("button", { name: "Remove" }))
    expect((await waitForSent("mail_app_forget")).body).toEqual({ address: "alex@outlook.com" })
  })
})

describe("the AI's check", () => {
  // 23 Dec, the audit: after another model was chosen, the last one's "works" stayed beside it
  it("is asked again once another AI or model is chosen", async () => {
    undo.push(answer("ai_check", () => ({ json: [{ model: "claude-sonnet-5-5", job: "Reads mail", ok: true, said: "" }] })))
    const { user, dialog, client } = await openBox("AI, Ready")
    await user.click(within(dialog).getByRole("button", { name: "Check it works" }))
    expect(await within(dialog).findByText(/: works$/)).toBeTruthy()
    await friday.c("settings_set", { key: "llm", value: { model: "claude-haiku-5-5" } })
    await client.invalidateQueries()
    await waitFor(() => expect(within(dialog).queryByText(/: works$/)).toBeNull())
    await friday.c("settings_set", { key: "llm", value: { model: "claude-sonnet-5-5" } })
  })
})

describe("a mail box's filters", () => {
  // 23 Dec, the audit: with only iCloud or Outlook its box sent you to the Gmail box for the words and senders, which
  // didn't show them, so mail skipped by the first words couldn't be found or read
  it("are in the box itself once a mailbox is read, with what it read and when", async () => {
    undo.push(answer("mail_app_accounts", () => ({ json: [{ provider: "icloud", name: "iCloud Mail", address: "alex@icloud.com", last_sync: "2026-11-11T08:15:00" }, { provider: "outlook", name: "Outlook", address: "alex@outlook.com" }] })))
    const real = await inbox()
    await withSources([...real.sources.filter((s) => s.kind !== "gmail"), source({ kind: "mail", name: "iCloud Mail", account: "alex@icloud.com", last_sync: "2026-11-11T08:15:00" })])
    const icloud = await openBox("iCloud Mail, Connected")
    expect(within(icloud.dialog).queryByText(/in the Gmail box/)).toBeNull()
    expect(await within(icloud.dialog).findByRole("textbox", { name: "Words" })).toBeTruthy()
    expect(await within(icloud.dialog).findByText(/^Recent mail · /)).toBeTruthy()
    expect(within(icloud.dialog).getByText(/^Last read .*8:15am/)).toBeTruthy()
    icloud.unmount()
    const outlook = await openBox("Outlook, Connected")
    expect(await within(outlook.dialog).findByRole("textbox", { name: "Always read mail from" })).toBeTruthy()
    outlook.unmount()
    const yahoo = await openBox("Yahoo Mail")
    expect(within(yahoo.dialog).queryByRole("textbox", { name: "Words" })).toBeNull() // nothing read here yet
  })
})

describe("a calendar link that stopped working", () => {
  // 23 Dec, the audit: Paste new link asked through the browser's own prompt, which the Mac app's window doesn't have:
  // nothing happened there, and in a browser a webcal link or any text was saved and never worked
  it("takes its new link in its row, as adding one does, and Cancel leaves it", async () => {
    await withSources([source({ id: 41, kind: "ics", name: "canvas", last_error: "Canvas said: 404" }), source({ id: 42, kind: "ics", name: "piazza", last_sync: "2026-11-11T08:00:00" })])
    undo.push(answer("source_edit", () => done({ message: "Saved" })))
    window.prompt = () => null // the Mac app's answer
    const { user, dialog } = await openBox(/^Calendar links/, "Calendar links")
    expect(within(dialog).getAllByRole("button", { name: "Paste new link" })).toHaveLength(1) // only the broken one's
    sent.length = 0
    await user.click(within(dialog).getByRole("button", { name: "Paste new link" }))
    let box = within(dialog).getByRole("textbox", { name: "New link for canvas" })
    expect(document.activeElement).toBe(box)
    await user.type(box, "https://canvas.example/old")
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }))
    expect(within(dialog).queryByRole("textbox", { name: "New link for canvas" })).toBeNull()
    expect(within(dialog).getByText("Canvas said: 404")).toBeTruthy()
    await user.click(within(dialog).getByRole("button", { name: "Paste new link" }))
    box = within(dialog).getByRole("textbox", { name: "New link for canvas" })
    const save = within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement
    await user.type(box, "hello{Enter}")
    expect(save.disabled).toBe(true)
    expect(sends("source_edit")).toHaveLength(0)
    await user.clear(box)
    await user.type(box, " webcal://canvas.example/new.ics{Enter}")
    expect((await waitForSent("source_edit")).body).toEqual({ id: 41, url: "https://canvas.example/new.ics" })
    await waitFor(() => expect(within(dialog).queryByRole("textbox", { name: "New link for canvas" })).toBeNull())
  })

  it("keeps a link Friday refuses in the box to correct, and Escape closes the box, not the popup", async () => {
    await withSources([source({ id: 41, kind: "ics", name: "canvas", last_error: "Canvas said: 404" })])
    undo.push(answer("source_edit", () => refused("url", "that isn't a calendar link")))
    const { user, dialog } = await openBox(/^Calendar links/, "Calendar links")
    await user.click(within(dialog).getByRole("button", { name: "Paste new link" }))
    const box = within(dialog).getByRole("textbox", { name: "New link for canvas" }) as HTMLInputElement
    await user.type(box, "https://canvas.example/x")
    await user.click(within(dialog).getByRole("button", { name: "Save" }))
    await waitForSent("source_edit")
    await waitFor(() => expect((within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(false))
    expect(box.value).toBe("https://canvas.example/x")
    await user.click(box)
    await user.keyboard("{Escape}")
    expect(within(dialog).queryByRole("textbox", { name: "New link for canvas" })).toBeNull()
    expect(screen.getByRole("dialog", { name: "Calendar links" })).toBe(dialog)
  })
})

describe("pressed twice, once", () => {
  // 23 Dec, the audit: "Apple Reminders" and "Apple Reminders 2", and a school link refused although it was added
  it("connects what the Mac app reads one time", async () => {
    vi.spyOn(window.navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 FridayMac/1.0")
    undo.push(answer("integration_connect", () => done({ message: "Connected", source: null })))
    const held = holdCommand("integration_connect")
    try {
      const { user, dialog } = await openBox("Things")
      sent.length = 0
      const connect = within(dialog).getByRole("button", { name: "Connect" }) as HTMLButtonElement
      await user.dblClick(connect)
      expect(connect.disabled).toBe(true)
      held.release()
      await waitFor(() => expect(connect.disabled).toBe(false))
      expect(sends("integration_connect")).toHaveLength(1)
    } finally {
      held.restore()
    }
  })

  it("adds a school's link one time", async () => {
    undo.push(answer("source_add", () => done({ message: "Added" })))
    const held = holdCommand("source_add")
    try {
      const { user, dialog } = await openBox("Moodle")
      sent.length = 0
      const box = within(dialog).getByLabelText("Moodle's calendar link")
      await user.type(box, "https://moodle.example/cal.ics{Enter}{Enter}")
      expect((within(dialog).getByRole("button", { name: "Add" }) as HTMLButtonElement).disabled).toBe(true)
      held.release()
      await waitFor(() => expect((box as HTMLInputElement).value).toBe(""))
      expect(sends("source_add")).toHaveLength(1)
    } finally {
      held.restore()
    }
  })
})

describe("where to go, said as it's called", () => {
  // 23 Dec, the audit: "the AI card below" in a popup with nothing below, and "Course feeds", which no box is called
  it("the Gmail box opens the AI's box when there's no AI", async () => {
    const real = await inbox()
    await withSources(real.sources, { ready: false, why: "No AI yet" })
    const { user, dialog } = await openBox("Gmail, Connected")
    expect(within(dialog).queryByText(/card below/)).toBeNull()
    expect(within(dialog).getByText(/Friday reads mail with an AI, and none is set up yet/)).toBeTruthy()
    await user.click(within(dialog).getByRole("button", { name: "Choose one in the AI box" }))
    expect(await screen.findByRole("dialog", { name: "AI" })).toBeTruthy()
    expect(screen.queryByRole("dialog", { name: "Gmail" })).toBeNull()
  })

  it("a calendar's private link goes in Calendar links, and that box says so inside", async () => {
    const mac = await openBox(/^Calendars on this Mac/, "Calendars on this Mac")
    expect(within(mac.dialog).getByText(/paste a calendar’s private link under Calendar links/)).toBeTruthy()
    mac.unmount()
    const { dialog } = await openBox(/^Calendar links/, "Calendar links")
    expect(within(dialog).queryByText("Course feeds")).toBeNull()
    expect(within(dialog).getAllByText("Calendar links").length).toBe(2) // the popup's heading and its card
  })
})

describe("a Gmail's row", () => {
  // 23 Dec, the audit: with two Gmails the first one's trouble was never shown, ann@ was given joann@'s, and one read
  // through Google said "Off"
  it("says its own trouble, matched by its account", async () => {
    undo.push(answer("gmail_app_accounts", () => ({ json: ["alex@gmail.com", "ann@gmail.com", "joann@gmail.com"] })))
    const real = await inbox()
    await withSources([
      ...real.sources.filter((s) => s.kind !== "gmail"),
      source({ id: 1, name: "Gmail", account: "alex@gmail.com", last_error: "Gmail refused the app password" }),
      source({ id: 2, name: "Gmail (joann@gmail.com)", account: "joann@gmail.com", last_error: OFFLINE }),
      source({ id: 3, name: "Gmail (ann@gmail.com)", account: "ann@gmail.com" }),
      source({ id: 4, name: "Gmail (gone@gmail.com)", account: "gone@gmail.com", enabled: false, last_error: "old trouble" }),
    ])
    const { dialog } = await openBox(/^Gmail/, "Gmail")
    const row = async (a: string) => (await within(dialog).findByText(a)).parentElement as HTMLElement
    expect((await row("alex@gmail.com")).textContent).toBe("alex@gmail.comGmail refused the app password")
    // no internet in words, not the program's (23 Dec, the audit: "OSError: [Errno 8] nodename nor servname…")
    expect((await row("joann@gmail.com")).textContent).toBe(`joann@gmail.com${OFFLINE_SAID}`)
    expect(within(await row("joann@gmail.com")).getByText(OFFLINE_SAID).style.color).toBe("var(--fr-warn)")
    expect((await row("ann@gmail.com")).textContent).toBe("ann@gmail.com")
    expect(await within(dialog).findByText("Trouble reading")).toBeTruthy()
  })

  it("only one mailbox left: an older source without its account still says its trouble", async () => {
    undo.push(answer("gmail_app_accounts", () => ({ json: ["alex@gmail.com"] })))
    await withSources([source({ id: 1, last_error: "Gmail refused the app password" })])
    const { dialog } = await openBox(/^Gmail/, "Gmail")
    expect(await within(dialog).findByText("Gmail refused the app password")).toBeTruthy()
  })

  it("one read through Google's connection says so, not Off, with the way to that box", async () => {
    const { user, dialog } = await openBox("Gmail, Connected") // Alex's, read through Google
    expect(within(dialog).queryByText("Off")).toBeNull() // nor for the moment before Google's accounts are read
    expect(await within(dialog).findByText("aj452@cornell.edu")).toBeTruthy()
    expect(within(dialog).getByText("Reading")).toBeTruthy()
    expect(within(dialog).queryByText("Off")).toBeNull()
    await user.click(within(dialog).getByRole("button", { name: "Read through Google’s connection" }))
    expect(await screen.findByRole("dialog", { name: "Google Calendar" })).toBeTruthy()
  })

  it("in Google's box, one read by app password isn't waiting for Google's OK", async () => {
    const access = await friday.q<{ accounts: { email: string }[] }>("google_connect_status")
    const [first] = access.accounts
    undo.push(answer("google_connect_status", () => ({ json: { ...access, client_file: true, accounts: [first, { ...first, email: "Alex@gmail.com", gmail: false }, { ...first, email: "sam@gmail.com", gmail: false }] } })))
    undo.push(answer("gmail_app_accounts", () => ({ json: ["alex@gmail.com"] })))
    const { dialog } = await openBox("Google Calendar, 7 connected")
    expect(await within(dialog).findByText(/Its mail is read with an app password\./)).toBeTruthy()
    // only the other one's waits, in its row and under Gmail
    expect(within(dialog).getAllByText(/Its mail isn't allowed yet/)).toHaveLength(2)
    expect(within(dialog).getAllByRole("button", { name: "Allow Gmail" })).toHaveLength(1)
  })
})

describe("mail read without Google's sign-in", () => {
  // 23 Dec, the audit: the mail setting is every mailbox's, so with only an app password's Gmail, iCloud or Outlook read,
  // a Google account connected for its calendars was said to need Google's OK for mail nobody asked of it
  const withMailboxes = async (gmail: string[], others: Record<string, string>[], allowed = false) => {
    const access = await friday.q<{ accounts: Record<string, unknown>[] }>("google_connect_status")
    const accounts = [{ ...access.accounts[0], gmail: false }, ...(allowed ? [{ ...access.accounts[0], email: "sam@school.edu", gmail: true }] : [])]
    undo.push(answer("google_connect_status", () => ({ json: { ...access, client_file: true, gmail: allowed, accounts } })))
    undo.push(answer("gmail_app_accounts", () => ({ json: gmail })))
    undo.push(answer("mail_app_accounts", () => ({ json: others })))
    const { dialog } = await openBox("Google Calendar, 7 connected")
    return { dialog, card: (await within(dialog).findByText("Gmail through Google's connection")).parentElement as HTMLElement }
  }

  it.each([
    ["another Gmail, by app password", ["alex@gmail.com"], []],
    ["iCloud Mail", [], [{ provider: "icloud", name: "iCloud Mail", address: "alex@icloud.com" }]],
    ["Outlook", [], [{ provider: "outlook", name: "Outlook", address: "alex@outlook.com" }]],
  ])("%s read: a Google account isn't waiting for Google's OK, and can still be allowed", async (_, gmail, others) => {
    const { dialog, card } = await withMailboxes(gmail, others as Record<string, string>[])
    expect(await within(card).findByText("Not used")).toBeTruthy()
    expect(within(dialog).getByText("Its mail isn't read")).toBeTruthy()
    expect(within(dialog).queryByText(/isn't allowed yet|Needs Google's OK/)).toBeNull()
    expect(within(dialog).getByRole("button", { name: "Allow Gmail" })).toBeTruthy()
  })

  it("with no other mailbox, or another Google account's mail read, its OK is still what's missing", async () => {
    const none = await withMailboxes([], [])
    expect(await within(none.card).findByText("Needs Google's OK")).toBeTruthy()
    expect(within(none.dialog).getAllByText(/Its mail isn't allowed yet/)).toHaveLength(2) // in its row and under Gmail
    cleanup()
    const { dialog, card } = await withMailboxes(["alex@gmail.com"], [], true)
    expect(await within(card).findByText("Reading")).toBeTruthy()
    expect(within(dialog).getAllByText(/Its mail isn't allowed yet/)).toHaveLength(2)
  })
})

describe("a school's calendar link", () => {
  it("says no internet in words", async () => {
    await withSources([source({ id: 7, kind: "ics", name: "Moodle", service: "moodle", last_error: OFFLINE })])
    const { dialog } = await openBox(/^Moodle/, "Moodle")
    expect(within(dialog).getByText(`Moodle: ${OFFLINE_SAID}`)).toBeTruthy()
  })
})

describe("signing in again after a disconnect was undone", () => {
  // 23 Dec, the audit: the row asking for it was already there, so the wait ended as it began, and the box could go on
  // asking to sign in after it had worked
  it("waits until the row itself is signed in", async () => {
    const row = { id: 5, kind: "microsoft_todo", name: "Microsoft To Do", arrival: "inbox_first", last_sync: null, last_error: null, made: 0, waiting: 0, lists: false, off_removes: false, reading: false, signs_in: true, needs_sign_in: true, trusted: false, enabled: true, account: "" }
    let now: Omit<typeof row, "last_sync"> & { last_sync: string | null } = row
    undo.push(answer("integrations", () => ({ json: [now] })))
    undo.push(answer("integration_token_page", () => ({ json: { url: null, ready: true } })))
    undo.push(answer("integration_sign_in", () => done({ url: "https://login.example/x" })))
    const { user, dialog } = await openBox(/^Microsoft To Do/, "Microsoft To Do")
    const sign = await within(dialog).findByRole("button", { name: "Sign in with Microsoft" })
    await waitFor(() => expect((sign as HTMLButtonElement).disabled).toBe(false))
    await user.click(sign)
    expect(await within(dialog).findByText(/Finish on Microsoft To Do's page/)).toBeTruthy()
    await new Promise((r) => setTimeout(r, 300))
    expect(within(dialog).getByText(/Finish on Microsoft To Do's page/)).toBeTruthy()
    now = { ...row, needs_sign_in: false, last_sync: "2026-11-11T09:00:00" }
    // asked every second and a half while it waits: the box turns connected by itself
    await waitFor(() => expect(within(dialog).queryByRole("button", { name: "Sign in with Microsoft" })).toBeNull(), { timeout: 8000 })
  })
})

describe("the daily limit's number", () => {
  // 23 Dec, the audit: the number beside a slider stayed at the saved one while it was dragged
  it("follows the slider as it's dragged", async () => {
    const { fireEvent } = await import("@testing-library/react")
    const { dialog } = await openBox("AI, Ready")
    const slider = within(dialog).getByRole("slider", { name: "Daily reads" })
    const was = (slider as HTMLInputElement).value
    fireEvent.change(slider, { target: { value: "120" } })
    expect(within(dialog).getByText("120 reads")).toBeTruthy()
    fireEvent.change(slider, { target: { value: was } })
    fireEvent.pointerUp(slider)
    expect(within(dialog).getByText(`${was} reads`)).toBeTruthy()
  })
})
