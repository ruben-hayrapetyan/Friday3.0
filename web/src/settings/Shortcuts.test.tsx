// @vitest-environment happy-dom
// Changing a shortcut waits for its keys only while you're at it (24 Dec, the audit): after a click elsewhere, or in
// another app, the next key pressed was taken as the shortcut, and typed nothing.
import { act, cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Shortcuts } from "./Shortcuts"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const kept = { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} }
async function changing() {
  const user = userEvent.setup()
  const page = onePage("2026-11-12", <><Shortcuts /><input aria-label="Elsewhere" /></>, { settings: { shortcuts: kept }, settings_set: { result: {}, command_id: 1, generation: 0 } })
  await user.click(await screen.findByRole("button", { name: "Change Add a to-do" }))
  expect(screen.getByText(/Press the new keys/)).toBeTruthy()
  return { user, saves: () => page.asked.filter((a) => a.name === "settings_set") }
}

describe("a shortcut being changed", () => {
  it("is let be by a click elsewhere, and what you type goes where you type it", async () => {
    const { user, saves } = await changing()
    await user.click(screen.getByLabelText("Elsewhere"))
    expect(screen.queryByText(/Press the new keys/)).toBeNull()
    await user.keyboard("q")
    expect((screen.getByLabelText("Elsewhere") as HTMLInputElement).value).toBe("q")
    expect(saves()).toEqual([])
  })

  it("is let be when you go to another app, its hint with it", async () => {
    const { user, saves } = await changing()
    await user.keyboard("{Enter}") // one that stays: a hint
    expect(screen.getByText(/which stays: press another/)).toBeTruthy()
    act(() => void window.dispatchEvent(new Event("blur")))
    expect(screen.queryByText(/Press the new keys/)).toBeNull()
    expect(screen.queryByText(/which stays: press another/)).toBeNull()
    await user.keyboard("q")
    expect(saves()).toEqual([])
  })

  it("goes on after a click in its own row", async () => {
    const { user, saves } = await changing()
    await user.click(screen.getByText(/Press the new keys/))
    await user.keyboard("q")
    await vi.waitFor(() => expect(saves()[0]?.body).toMatchObject({ value: { keys: { quickAdd: "q" } } }))
  })

  it("moves to another when its Change is clicked", async () => {
    const { user, saves } = await changing()
    await user.click(screen.getByRole("button", { name: "Change Change pace" }))
    expect(screen.getAllByText(/Press the new keys/)).toHaveLength(1)
    await user.keyboard("x")
    await vi.waitFor(() => expect(saves()[0]?.body).toMatchObject({ value: { keys: { pace: "x" } } }))
  })
})
