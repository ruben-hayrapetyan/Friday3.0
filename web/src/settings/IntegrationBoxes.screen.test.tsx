// The integration boxes as the audit of 23 Dec found them: what a box said or did that wasn't so. On this Mac opens the
// models without taking the AI you have away; what can't be undone asks first; a mail box has its own filters; a broken
// calendar link takes a new one in its row; pressed twice, one thing; and each error in Friday's words. Answers a real
// service would give are stood in for: nothing here reaches one.

import { screen, waitFor, within } from "@testing-library/react"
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
