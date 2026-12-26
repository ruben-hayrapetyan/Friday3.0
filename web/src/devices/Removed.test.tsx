// @vitest-environment happy-dom
// The page on a device you removed (27 Dec): it says what happened, and nothing of the week is left in the browser.
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Removed } from "./Removed"

const dropped = vi.fn(async (_: string) => true)
beforeEach(() => {
  localStorage.setItem("friday-plate", "Chem lab due Friday")
  sessionStorage.setItem("friday-tasks", "Chem lab")
  vi.stubGlobal("caches", { delete: dropped })
})
afterEach(() => (cleanup(), vi.unstubAllGlobals(), dropped.mockClear()))

const open = () => onePage("2026-12-27", <Removed by="Laptop" />, { begin: { joined: false, id: null, here: null, others: [], reached: null } })

it("says which device it was removed on, and what that did", () => {
  open()
  screen.getByText(/^This (phone|tablet|computer) was removed$/)
  expect(document.body.textContent).toContain("You removed it on your Laptop, so Friday erased everything it had here. Your other devices still have your week.")
})

it("leaves nothing of the week in the browser", async () => {
  open()
  await waitFor(() => expect([localStorage.length, sessionStorage.length]).toEqual([0, 0]))
  expect(dropped.mock.calls).toEqual([["friday-data"]]) // what the service worker keeps for when Friday is away
})

it("starts a new week", async () => {
  const { asked } = open()
  fireEvent.click(screen.getByRole("button", { name: "Start a new week" }))
  await waitFor(() => expect(asked.map((a) => a.name)).toContain("begin"))
})

it("joins your others again right there, with nine new words", async () => {
  const { asked } = open()
  fireEvent.click(screen.getByRole("button", { name: "Join with nine words" }))
  screen.getByLabelText("Already use Friday on another device?")
  expect(asked.map((a) => a.name)).not.toContain("begin") // joining does that
  fireEvent.click(screen.getByRole("button", { name: "Back" }))
  screen.getByRole("button", { name: "Start a new week" })
})
