// @vitest-environment happy-dom
// What Setup tells the walk of the AI you chose, and what its screen in the post office says (23 Dec, the audit: while a
// model downloaded, the screen named the one before it, or "AI").
import { cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { type Answers, SetupDialog } from "./Setup"
import { drawAi } from "./walk/places"

const told = vi.hoisted(() => [] as { ai: { provider?: string; model?: string; progress?: number | null } | null }[])
vi.mock("./walk/World", () => ({
  World: class {
    resize() {}
    setShift() {}
    go() {}
    update() {}
    dispose() {}
    setExtra(extra: (typeof told)[number]) {
      told.push(extra)
    }
  },
}))

afterEach(() => {
  cleanup()
  told.length = 0
  vi.restoreAllMocks()
})

const ANSWERS = { wake: "07:00", bedtime: "23:00", weekend_wake: "09:00", weekend_bedtime: "23:00", normal_hours: 6, most_hours: 10, focus_hours: 3, evening_free: 2, evening_from: "18:00", weekend_free: 4, finish_early_days: 1, brief: true, school: true, calendars: [] } as Answers

it("names the model being downloaded while it is, and the one in use after", async () => {
  let download: unknown = { name: "gemma3:4b", status: "downloading", completed: 25, total: 100, message: null }
  const { client } = onePage("2026-12-23", <SetupDialog only="ai" onClose={() => {}} />, {
    setup: { done: true, toured: true, answers: ANSWERS, events: {} },
    inbox: { sources: [], llm: { provider: "local", name: "AI", ready: true, model: "llama3.2" } },
    local_models: () => ({ running: true, warning: "", catalog: [], others: [], download, active: "llama3.2" }),
  })
  await screen.findByRole("heading", { name: "Which AI should Friday read with?" })
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ model: "gemma3:4b", progress: 0.25 }))
  download = { name: "gemma3:4b", status: "cancelled", completed: 25, total: 100, message: null }
  await client.invalidateQueries({ queryKey: ["local_models"] })
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ model: "llama3.2", progress: null }))
})

it("shows a first model downloading, though Friday reads with another AI until it's here", async () => {
  // 24 Dec: choosing On this Mac no longer switches before there's a model, and the screen went on showing Claude's chat
  let download: unknown = null
  const { client } = onePage("2026-12-23", <SetupDialog only="ai" onClose={() => {}} />, {
    setup: { done: true, toured: true, answers: ANSWERS, events: {} },
    inbox: { sources: [], llm: { provider: "claude", name: "Claude", ready: true, model: "claude" } },
    settings: { llm: { provider: "claude", model: "claude", base_url: null } },
    local_models: () => ({ running: true, warning: "", catalog: [], others: [], download, active: null }),
  })
  await screen.findByRole("heading", { name: "Which AI should Friday read with?" })
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ provider: "claude", progress: null }))
  await userEvent.click(await screen.findByRole("radio", { name: /On this Mac/ }))
  download = { name: "gemma3:4b", status: "downloading", completed: 25, total: 100, message: null }
  await client.invalidateQueries({ queryKey: ["local_models"] })
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ provider: "local", model: "gemma3:4b", progress: 0.25 }))
  download = { name: "gemma3:4b", status: "downloading", completed: 50, total: 100, message: null }
  await userEvent.click(screen.getByRole("radio", { name: /^Claude/ })) // its box closed: the bar still moves
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ provider: "local", progress: 0.5 }), { timeout: 4000 })
  download = { name: "gemma3:4b", status: "cancelled", completed: 50, total: 100, message: null }
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ provider: "claude", model: "claude", progress: null }), { timeout: 4000 })
})

it("the screen says an open model until one is chosen", () => {
  const written = (ai: { model?: string; ready: boolean }, progress: number | null) => {
    const words: string[] = []
    const ctx = new Proxy({}, { get: (_, key) => (key === "fillText" ? (text: string) => void words.push(text) : key === "measureText" ? () => ({ width: 10 }) : () => {}), set: () => true })
    drawAi(ctx as CanvasRenderingContext2D, 512, 320, { provider: "local", name: "AI", ...ai } as never, progress)
    return words
  }
  expect(written({ ready: false }, null)).toContain("an open model")
  expect(written({ ready: false }, null)).not.toContain("AI")
  expect(written({ ready: false, model: "gemma3:4b" }, 0.5)).toEqual(expect.arrayContaining(["Installing", "gemma3:4b"]))
})

// 24 Dec, the user's answer: None is a choice of its own, and what a new person has who skips the AI
const NONE = { provider: "none", name: "AI", ready: false, key: false, cli: false, command: null, via: "command", why: "No AI is chosen: choose one in Settings → Integrations → AI" }
const noAi = {
  settings: { llm: { provider: "none", model: "", small_model: "", base_url: null, via: "command" }, gmail: null },
  inbox: { suggestions: [], sources: [], llm: NONE },
  status: { demo: false, config_keys: [] },
  documents: [],
  mac_calendars: [],
  google_calendars: { calendars: [], error: null },
}

it("the AI step has None chosen for a new person, and says what waits", async () => {
  onePage("2026-12-24", <SetupDialog only="ai" onClose={() => {}} />, { ...noAi, setup: { done: true, toured: true, answers: ANSWERS, events: {} } })
  const none = await screen.findByRole("radio", { name: /^None/ })
  await waitFor(() => expect(none.getAttribute("aria-checked")).toBe("true"))
  expect(screen.getAllByRole("radio", { checked: true })).toEqual([none]) // not Claude too
  expect(screen.getByText("Mail, documents, Slack and Ask wait until you choose one.")).toBeTruthy()
  expect(screen.queryByText(/Friday reads with/)).toBeNull()
  await waitFor(() => expect(told.at(-1)?.ai).toMatchObject({ provider: "none" }))
})

it("the next step says a syllabus waits, with the way back to the AI's", async () => {
  window.localStorage.setItem("friday-setup", JSON.stringify({ id: "bring", answers: ANSWERS }))
  onePage("2026-12-24", <SetupDialog onClose={() => {}} />, { ...noAi, setup: { done: false, toured: false, answers: ANSWERS, events: {} } })
  await screen.findByRole("heading", { name: "Where are your classes and deadlines now?" })
  expect(await screen.findByText("No AI is chosen, so it waits unread.")).toBeTruthy()
  await userEvent.click(screen.getAllByRole("button", { name: "Choose an AI" })[0])
  await screen.findByRole("heading", { name: "Which AI should Friday read with?" })
  window.localStorage.clear()
})

it("the screen at the post office says to choose one, never that None isn't signed in", () => {
  const words: string[] = []
  const ctx = new Proxy({}, { get: (_, key) => (key === "fillText" ? (text: string) => void words.push(text) : key === "measureText" ? () => ({ width: 10 }) : () => {}), set: () => true })
  drawAi(ctx as CanvasRenderingContext2D, 512, 320, { provider: "none", name: "AI", ready: false } as never, null)
  expect(words).toContain("Claude") // one of the four to choose from
  expect(words).not.toContain("Not signed in yet")
})
