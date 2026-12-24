// @vitest-environment happy-dom
// What the Mac app and the Linux window ask of the page (24 Dec, the audit): an invite or a refused link's to-do while
// Setup is open, New event and To-do Drawer asked from another page, and what was asked before the page was there.
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import { useLocation, useNavigate } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage, refused } from "@/test/onePage"
import { draftAt } from "./eventDraft"
import { useHostActions } from "./Shell"

const INVITE = "Inv1te-abcdefghijklmnop"
const host = (action: string, more: object = {}) => act(() => void window.dispatchEvent(new CustomEvent("friday:host", { detail: { action, ...more } })))

let go: (to: string) => void
function Page() {
  useHostActions()
  go = useNavigate()
  return <output>{useLocation().pathname}</output>
}
const joined = { command_id: null, result: { checks: true, state: "checking", test_user: { code: null, name: null, known: null, device: true } } }
function open(answers: Record<string, unknown> = {}) {
  const page = onePage("2026-12-24", <Page />, { update_test_invite: joined, ...answers })
  return { ...page, at: () => document.querySelector("output")?.textContent, to: (route: string) => act(() => go(route)), invites: () => page.asked.filter((a) => a.name === "update_test_invite").map((a) => a.body) }
}

afterEach(() => (cleanup(), vi.restoreAllMocks()))

describe("New event, asked from another page", () => {
  const typed = { ...draftAt("2026-12-25T14:00"), title: "Dentist" }
  it("brings back the one you were writing on Plan (it was thrown away, and nothing showed)", async () => {
    vi.spyOn(document, "hasFocus").mockReturnValue(true) // in front, where the same key closes what it opened
    const { shell, at, to } = open()
    act(() => shell().setEvent(typed))
    to("/todo")
    await host("newEvent")
    expect([at(), shell().event]).toEqual(["/", typed])
  })
  it("with none open, is a new one on Plan", async () => {
    const { shell, at, to } = open()
    to("/todo")
    await host("newEvent")
    expect(at()).toBe("/")
    expect(shell().event).toMatchObject({ id: null, title: "" })
  })
  it("with a saved one open there, is a new one", async () => {
    const { shell, to } = open()
    act(() => shell().setEvent({ ...typed, id: 7 }))
    to("/todo")
    await host("newEvent")
    expect(shell().event).toMatchObject({ id: null, title: "" })
  })
})

describe("To-do Drawer in the Mac's View menu", () => {
  it("asked from another page shows the list, though it was open on Plan; there again, closes it", async () => {
    const { shell, at, to } = open()
    act(() => shell().setDrawer(true))
    to("/insights")
    await host("drawer")
    expect([at(), shell().drawer]).toEqual(["/", true])
    await host("drawer")
    expect(shell().drawer).toBe(false)
  })
})
