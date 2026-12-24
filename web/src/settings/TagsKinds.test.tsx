// @vitest-environment happy-dom
// Settings → Tags/Kinds (24 Dec, the audit): an order that says what the plan does with it, whether or not you've set one,
// kinds that are out of sight kept in their place, and the buffer's words.
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { never, onePage, refused } from "@/test/onePage"
import { TagsKinds } from "./TagsKinds"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const KINDS = ["Task", "Assignment", "Exam prep", "Errand", "Event"]
const presets = Object.fromEntries(KINDS.map((k) => [k, { when: k === "Event" ? "fixed" : "flexible" }]))
const settings = (over: object = {}) => ({ presets, kind_order: [], school: true, rules: [], ...over })
const page = (s: object, answers: Record<string, unknown> = {}) =>
  onePage("2026-11-12", <TagsKinds />, { settings: s, areas: [{ id: 1, name: "Home", color: null, archived: false }], week_review: { areas: [{ area: "Home", actual_h: 3 }] }, settings_set: () => never(), ...answers })
/** The kinds in the order shown, each with its number, if it has one. */
const shown = () => screen.getAllByRole("button", { name: "Move up" }).map((b) => (b.closest(".fr-row") as HTMLElement).textContent!.match(/^(\d*)(Task|Assignment|Exam prep|Errand|Event)/)!.slice(1, 3).join(" ").trim())
const down = (kind: string) => screen.getAllByRole("button", { name: "Move down" })[shown().findIndex((s) => s.replace(/^\d+ /, "") === kind)]
const saved = (asked: { name: string; body: Record<string, unknown> }[]) => asked.filter((a) => a.name === "settings_set" && a.body.key === "kind_order").map((a) => a.body.value)

describe("kinds before you've put them in order", () => {
  it("aren't numbered, and the page says they all count the same", async () => {
    page(settings())
    await screen.findByText(/All count the same until you move one/)
    expect(shown()).toEqual(KINDS)
  })

  it("are numbered once one is moved, at once", async () => {
    const { asked } = page(settings())
    await screen.findByText("Errand", { selector: "span" })
    await userEvent.setup().click(down("Task"))
    await vi.waitFor(() => expect(shown()).toEqual(["1 Assignment", "2 Task", "3 Exam prep", "4 Errand", "5 Event"]))
    expect(saved(asked)).toEqual([["Assignment", "Task", "Exam prep", "Errand", "Event"]])
    expect(screen.queryByText(/All count the same/)).toBeNull()
  })

  it("one that isn't in your order yet has no number: it counts after the last", async () => {
    page(settings({ kind_order: ["Exam prep", "Task"] }))
    await screen.findByText("Errand", { selector: "span" })
    expect(shown()).toEqual(["1 Exam prep", "2 Task", "Assignment", "Errand", "Event"])
  })
})

describe("moving a kind out of school", () => {
  it("keeps the school kinds where they were", async () => {
    const { asked } = page(settings({ school: false, kind_order: ["Exam prep", "Assignment", "Task", "Errand", "Event"] }))
    await screen.findByText("Errand", { selector: "span" })
    await userEvent.setup().click(down("Task"))
    await vi.waitFor(() => expect(saved(asked)).toEqual([["Exam prep", "Assignment", "Errand", "Task", "Event"]]))
  })

  it("puts in every kind when you'd none in order", async () => {
    const { asked } = page(settings({ school: false }))
    await screen.findByText("Errand", { selector: "span" })
    await userEvent.setup().click(down("Task"))
    await vi.waitFor(() => expect(saved(asked)).toEqual([["Errand", "Assignment", "Exam prep", "Task", "Event"]]))
  })
})

it("a new kind works like one that's still there, once the one picked is gone", async () => {
  const { client } = page(settings())
  const user = userEvent.setup()
  await user.click(await screen.findByRole("button", { name: /^Starts as a copy of/ }))
  await user.click(screen.getByRole("option", { name: "Errand" }))
  expect(screen.getByRole("button", { name: /^Starts as a copy of/ }).textContent).toContain("Errand")
  const { Errand: _, ...left } = presets
  client.setQueryData(["settings"], settings({ presets: left }))
  await vi.waitFor(() => expect(screen.getByRole("button", { name: /^Starts as a copy of/ }).textContent).toContain("Assignment"))
})

it("says how the buffers combine: the largest of the three is the one used", async () => {
  page(settings({ rules: [{ type: "buffer", name: "buffer", weight: 3, params: { minutes: "30m", by_area: {}, by_preset: {} } }] }))
  expect(await screen.findByText(/The largest of Schedule’s buffer, the tag’s and the kind’s is used/)).toBeTruthy()
})

describe("a tag's hours this week", () => {
  it("are said once they're known, and never as 0 before", async () => {
    page(settings(), { week_review: never })
    await screen.findByDisplayValue("Home")
    expect(screen.queryByText(/h this week/)).toBeNull()
  })

  it("aren't said when they couldn't be read", async () => {
    const { client } = page(settings(), { week_review: () => refused("no", 500) })
    await screen.findByDisplayValue("Home")
    await vi.waitFor(() => expect(client.isFetching()).toBe(0))
    expect(screen.queryByText(/h this week/)).toBeNull()
  })

  it("are 0 for a tag nothing was done in", async () => {
    page(settings(), { week_review: { areas: [] } })
    expect(await screen.findByText("0 h this week")).toBeTruthy()
  })
})
