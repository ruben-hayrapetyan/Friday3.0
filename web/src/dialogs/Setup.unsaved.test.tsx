// @vitest-environment happy-dom
// A key, a link or a password pasted in one of Setup's boxes and not saved yet (24 Dec, the audit): Next stop threw it
// away without a word, and Setup ended with nothing connected. Moving on stops, and says what to do with it.
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { type Answers, SetupDialog } from "./Setup"
import { keep } from "./setupKept"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

const ANSWERS = { wake: "07:00", bedtime: "23:00", weekend_wake: "09:00", weekend_bedtime: "23:00", normal_hours: 6, most_hours: 10, focus_hours: 3, evening_free: 2, evening_from: "18:00", weekend_free: 4, finish_early_days: 1, brief: true, school: true, calendars: [] } as Answers
const ok = (message = "Saved") => ({ result: { message }, command_id: 1, generation: 0 })

/** Setup the first time Friday opens, at this step. */
async function at(id: "ai" | "bring", more: Record<string, unknown> = {}) {
  keep({ id, answers: ANSWERS })
  let key = false
  const page = onePage("2026-12-23", <SetupDialog onClose={() => {}} />, {
    setup: { done: false, toured: false, answers: ANSWERS, events: {} },
    setup_save: ok(),
    settings: { llm: { provider: "openai", model: "", small_model: "", base_url: null, daily_calls: 50, daily_tokens: 0, via: "key" }, gmail: { enabled: false } },
    status: { demo: false, config_keys: [] },
    inbox: () => ({ suggestions: [], sources: [], llm: { provider: "openai", name: "GPT", ready: key, key, cli: false, command: null, via: "key", why: "Needs a key" } }),
    ai_models: { models: [], error: null },
    ai_key_set: () => ((key = true), ok("Key saved")),
    source_add: ok("Added"),
    gmail_app_accounts: [],
    google_connect_status: { state: "idle", client_file: false, calendar: false, gmail: false, events: false, accounts: [] },
    mac_calendars: [],
    documents: [],
    ...more,
  })
  const user = userEvent.setup()
  const title = { ai: "Which AI should Friday read with?", bring: "Where are your classes and deadlines now?" }
  const here = (step: "ai" | "bring") => screen.queryByRole("heading", { name: title[step] })
  await waitFor(() => expect(here(id)).toBeTruthy())
  return { ...page, user, here, press: (name: string) => user.click(screen.getByRole("button", { name })) }
}

describe("something pasted and not saved", () => {
  it("an AI key: Next stop, Back and Return stay, and say to save it", async () => {
    const { user, here, press } = await at("ai")
    const box = await screen.findByPlaceholderText("Paste the key")
    await user.type(box, "sk-123")
    for (const way of ["Next stop", "Back"]) {
      await press(way)
      expect(here("ai"), way).toBeTruthy()
      expect(screen.getByRole("alert").textContent).toBe("Save the key first, or clear the box.")
      expect((box as HTMLInputElement).value).toBe("sk-123")
    }
    await user.type(box, "4") // it's being seen to: the words go
    expect(screen.queryByRole("alert")).toBeNull()
    await press("Save key")
    await screen.findByText(/A key is saved/)
    await press("Next stop")
    await waitFor(() => expect(here("bring")).toBeTruthy())
  })

  it("Skip, which would close Setup, stays too", async () => {
    const { user, here, press, asked } = await at("ai")
    await user.type(await screen.findByPlaceholderText("Paste the key"), "sk-123")
    await press("Skip")
    expect(here("ai")).toBeTruthy()
    expect(asked.filter((a) => a.name === "setup_save")).toEqual([])
  })

  it("cleared, or spaces alone, it goes on", async () => {
    const { user, here, press } = await at("ai")
    const box = await screen.findByPlaceholderText("Paste the key")
    await user.type(box, "sk")
    await press("Next stop")
    await user.clear(box)
    await user.type(box, "  ")
    await press("Next stop")
    await waitFor(() => expect(here("bring")).toBeTruthy())
  })

  it("a calendar link", async () => {
    const { user, here, press } = await at("bring")
    const box = (await screen.findAllByRole("textbox", { name: "Calendar link" }))[0]
    await user.type(box, "https://canvas.edu/f.ics")
    await press("Next stop")
    expect(here("bring")).toBeTruthy()
    expect(screen.getByRole("alert").textContent).toBe("Add the calendar link first, or clear the box.")
    await user.type(box, "{Enter}")
    await waitFor(() => expect((box as HTMLInputElement).value).toBe(""))
    await press("Next stop")
    await waitFor(() => expect(here("bring")).toBeNull())
  })

  it("a Gmail and its app password, while Gmail checks them too", async () => {
    let answer!: (x: unknown) => void
    const { user, here, press } = await at("bring", { gmail_app_set: () => new Promise((go) => (answer = go)) })
    await user.type(await screen.findByRole("textbox", { name: "Gmail address" }), "a@gmail.com")
    await user.type(screen.getByLabelText("App password"), "abcd")
    await press("Next stop")
    expect(screen.getByRole("alert").textContent).toBe("Connect this Gmail first, or clear its boxes.")
    await press("Connect")
    await press("Next stop")
    expect(here("bring")).toBeTruthy()
    expect(screen.getByRole("alert").textContent).toBe("Gmail is still checking the password: one moment.")
    await act(async () => answer(ok("Connected")))
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull())
    await press("Next stop")
    await waitFor(() => expect(here("bring")).toBeNull())
  })
})
