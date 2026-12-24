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

describe("an invite's Join this Mac, pressed while Setup is open", () => {
  it("joins, says so, and leaves you in Setup (it was dropped without a word)", async () => {
    const { shell, at, invites } = open()
    act(() => shell().setDialog("setup"))
    await host("join", { argument: INVITE })
    await waitFor(() => expect(invites()).toEqual([{ invite: INVITE }]))
    expect(await screen.findByText(/test user/)).toBeTruthy()
    expect([shell().dialog, at()]).toEqual(["setup", "/"])
  })
  it("refused, says why", async () => {
    const { shell, at } = open({ update_test_invite: refused("That invite was used already") })
    act(() => shell().setDialog("setup"))
    await host("join", { argument: INVITE })
    expect(await screen.findByText("That invite was used already")).toBeTruthy()
    expect(screen.queryByText(/test user/)).toBeNull()
    expect([shell().dialog, at()]).toEqual(["setup", "/"])
  })
  it("with Setup done, shows it where test users are, as before", async () => {
    const { at, invites } = open()
    await host("join", { argument: INVITE })
    await waitFor(() => expect(invites()).toHaveLength(1))
    expect(at()).toBe("/settings/updates")
  })
})

describe("a link's to-do Friday refused, while Setup is open", () => {
  it("says why, and opens nothing over Setup", async () => {
    const { shell, at } = open()
    act(() => shell().setDialog("setup"))
    await host("newTodo", { argument: "due fri", why: "It has no title" })
    expect(await screen.findByText("It has no title")).toBeTruthy()
    expect([shell().dialog, shell().drawer, at()]).toEqual(["setup", false, "/"])
  })
  it("a menu's New to-do does nothing there, as nothing else does", async () => {
    const { shell } = open()
    act(() => shell().setDialog("setup"))
    await host("newTodo")
    await host("newEvent")
    await host("search")
    expect([shell().dialog, shell().drawer, shell().event]).toEqual(["setup", false, null])
  })
})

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

describe("what was asked before the page was there (the terms on screen, or its first answers to come)", () => {
  it("is done once it is: the last thing asked, not every menu item pressed meanwhile", async () => {
    await host("newEvent")
    await host("search")
    await host("tour")
    await host("go", { argument: "/rules" })
    const { shell, at } = open()
    await waitFor(() => expect(at()).toBe("/rules"))
    expect([shell().event, shell().dialog, shell().tour]).toEqual([null, null, false])
  })
  it("an invite and a refused to-do are never lost to a later one", async () => {
    await host("join", { argument: INVITE })
    await host("newTodo", { argument: "due fri", why: "It has no title" })
    await host("search")
    const { shell, invites } = open()
    await waitFor(() => expect(invites()).toEqual([{ invite: INVITE }]))
    expect(await screen.findByText("It has no title")).toBeTruthy()
    expect(shell().dialog).toBe("search")
  })
})
