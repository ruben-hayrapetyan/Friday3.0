// @vitest-environment happy-dom
// Try elsewhere and History when Friday can't say (23 Dec, the audit): a question that failed was answered "Nowhere
// else is better.", which nobody had worked out, and History opened to nothing at all; and its lines said raw names,
// "sitting_edit · You".
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Block } from "@/api/client"
import { never, onePage, refused } from "@/test/onePage"
import { didWords, Elsewhere } from "./Elsewhere"

const DAY = "2026-12-22"
const BLOCK = { key: `T5@${DAY}T16:00`, item_id: 5, title: "Essay", start: `${DAY}T16:00`, end: `${DAY}T17:00`, cost: {} } as Block
const open = (name: string, answers: Record<string, unknown>) => {
  const page = onePage(DAY, <Elsewhere block={BLOCK} onMoved={() => {}} />, { rules: [], ...answers })
  fireEvent.click(screen.getByRole("button", { name }))
  return page
}
const NOWHERE = { key: BLOCK.key, to_start: null, wall: null, difference: {}, total: 0 }
const entry = (id: number, command: string) => ({ id, at: `${DAY}T09:00`, actor: "you", command, input: {}, undone_by: null })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("Try elsewhere, refused", () => {
  it("says why, in Friday's words, and asks again when told to", async () => {
    let answers = () => refused("there's no block there in the current plan") as unknown
    const { asked } = open("Try elsewhere", { why_not: () => answers() })
    expect(await screen.findByText("There's no block there in the current plan")).toBeTruthy()
    expect(document.body.textContent).not.toContain("Nowhere else")
    answers = () => NOWHERE
    fireEvent.click(screen.getByRole("button", { name: "Try again" }))
    expect(await screen.findByText("Nowhere else is better.")).toBeTruthy()
    expect(asked.filter((a) => a.name === "why_not")).toHaveLength(2)
  })
})

describe("History", () => {
  it("says it's reading, then that it couldn't, and reads again when told to", async () => {
    open("History", { log_list: never })
    expect(await screen.findByText("Reading what was done…")).toBeTruthy()
    cleanup()
    let answers = () => refused("Something went wrong inside Friday.", 500) as unknown
    open("History", { log_list: () => answers() })
    expect(await screen.findByText("Something went wrong inside Friday.")).toBeTruthy()
    answers = () => []
    fireEvent.click(screen.getByRole("button", { name: "Try again" }))
    expect(await screen.findByText("Nothing done here yet.")).toBeTruthy()
  })
  it("says each thing done in words, one it has none for yet too", async () => {
    open("History", { log_list: [entry(3, "sitting_edit"), entry(2, "add"), entry(1, "some_new_thing")] })
    await waitFor(() => expect(document.body.textContent).toContain("Added · You"))
    expect(document.body.textContent).toContain("Some new thing · You")
    expect(document.body.textContent).not.toMatch(/[a-z]_[a-z]/)
  })
  it("has words of its own for every change to a to-do or an event that Friday logs", () => {
    const logged = ["add", "edit", "done", "drop", "reopen", "pin", "unpin", "start", "started_at", "stop", "progress", "log", "skip", "stuck", "depend", "undepend", "settle", "sitting_edit", "sitting_delete", "event_choice", "event_hold", "event_keep", "event_category", "event_calendar", "repeat", "review_task", "step_waits", "step_any_time", "archived_ok", "archived_restore", "unshove", "suggestion_accept"]
    const made = (c: string) => (c[0].toUpperCase() + c.slice(1)).replaceAll("_", " ")
    const itself = ["progress", "stuck"] // the word is the thing done
    const bare = logged.filter((c) => [c, made(c)].includes(didWords(c)) && !itself.includes(c))
    expect(bare).toEqual([])
  })
})
