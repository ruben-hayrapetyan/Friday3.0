// @vitest-environment happy-dom
// The card of repeating events found in your calendars (24 Dec, the audit): "Not now" holds until another turns up, and
// its menus offer only the tags and kinds you have.
import { cleanup, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { RepeatImport } from "./RepeatImport"

beforeEach(() => localStorage.clear())
afterEach(() => (cleanup(), vi.restoreAllMocks()))
const found = (batch: string, over: object = {}) => ({ batch, title: `Lab ${batch}`, pattern: "Every Mon", calendar: "Work", location: null, count: 9, tag: null, kind: "Event", ...over })
const settings = { school: false, presets: { Event: { when: "fixed" }, Class: { when: "fixed" }, Exam: { when: "fixed" }, Task: { when: "flexible" } } }
const areas = [{ id: 1, name: "Home", archived: false }, { id: 2, name: "Old job", archived: true }]
const page = (list: object[], over: object = {}) => onePage("2026-11-12", <RepeatImport />, { calendar_repeats: list, settings, areas, ...over })
const card = () => screen.queryByText(/repeating events? in your calendars/)

describe("Not now", () => {
  it("holds while no other turns up: one gone from the calendars doesn't bring it back", async () => {
    page([found("a"), found("b")])
    await userEvent.setup().click(await screen.findByRole("button", { name: "Not now" }))
    expect(card()).toBeNull()
    cleanup()
    for (const left of [[found("b")], [found("b"), found("a")]]) {
      const { client } = page(left)
      await vi.waitFor(() => expect(client.getQueryData(["calendar_repeats"])).toBeTruthy())
      expect(card()).toBeNull()
      cleanup()
    }
  })

  it("lets it back for a new one", async () => {
    page([found("a")])
    await userEvent.setup().click(await screen.findByRole("button", { name: "Not now" }))
    cleanup()
    page([found("a"), found("c")])
    expect(await screen.findByText("2 repeating events in your calendars")).toBeTruthy()
  })
})

describe("its menus", () => {
  const options = async (name: RegExp) => {
    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name }))
    return within(screen.getByRole("listbox")).getAllByRole("option").map((o) => o.textContent)
  }
  it("leave out the tags you archived, and out of school its kinds", async () => {
    const { client } = page([found("a")])
    await vi.waitFor(() => expect(client.isFetching()).toBe(0))
    expect(await options(/^Tag for/)).toEqual(["No tag", "Home"])
    cleanup()
    const again = page([found("a")])
    await vi.waitFor(() => expect(again.client.isFetching()).toBe(0))
    expect(await options(/^Kind for/)).toEqual(["Event"])
  })

  it("keep the tag and kind it came with, archived or out of school", async () => {
    const { client } = page([found("a", { tag: "Old job", kind: "Class" })])
    await vi.waitFor(() => expect(client.isFetching()).toBe(0))
    expect(await options(/^Tag for/)).toEqual(["No tag", "Home", "Old job"])
    cleanup()
    const again = page([found("a", { tag: "Old job", kind: "Class" })])
    await vi.waitFor(() => expect(again.client.isFetching()).toBe(0))
    expect(await options(/^Kind for/)).toEqual(["Event", "Class"])
  })
})
