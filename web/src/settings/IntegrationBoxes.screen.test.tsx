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
