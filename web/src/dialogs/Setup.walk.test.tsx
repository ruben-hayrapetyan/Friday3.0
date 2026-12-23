// @vitest-environment happy-dom
// What Setup tells the walk of the AI you chose, and what its screen in the post office says (23 Dec, the audit: while a
// model downloaded, the screen named the one before it, or "AI").
import { cleanup, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { type Answers, SetupDialog } from "./Setup"
import { drawAi } from "./walk/places"

const told = vi.hoisted(() => [] as { ai: { model?: string; progress?: number | null } | null }[])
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
