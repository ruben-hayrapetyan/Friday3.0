// Wherever a page names a key, it's the one you have (22 Dec: every shortcut can be changed in Settings → Shortcuts, and
// a "⌘K" or "⌘Z undoes it" written into a page would be wrong from then on).
import { QueryClient } from "@tanstack/react-query"
import { screen, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { friday, openFriday } from "@/test/friday"
import { undoes } from "./useKeys"

const FRIDAYS = { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} }
const change = (keys: Record<string, string>) => friday.c("settings_set", { key: "shortcuts", value: { ...FRIDAYS, keys } })

// happy-dom lays nothing out: a box for each element, as Tour.screen.test.tsx gives, or the ? has nothing to list
const measure = Element.prototype.getBoundingClientRect
beforeEach(() => {
  Element.prototype.getBoundingClientRect = () => ({ left: 300, top: 200, width: 120, height: 32, right: 420, bottom: 232, x: 300, y: 200, toJSON: () => ({}) }) as DOMRect
})
afterEach(async () => {
  Element.prototype.getBoundingClientRect = measure
  await change({})
})

describe("the keys a page names", () => {
  it("are yours: Search, the to-do list, and what they open", async () => {
    await change({ palette: "cmd+p", drawer: "y" })
    const { user } = await openFriday("/")
    expect(await screen.findByRole("button", { name: "Search (⌘P)" }, { timeout: 10_000 })).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Search (⌘K)" })).toBeNull()
    expect(document.querySelector('[title="To-do list (Y)"]')).toBeTruthy()
    await user.click(screen.getAllByRole("button", { name: "What's on this page" })[0])
    expect(within(await screen.findByRole("dialog", { name: "What's on this page" })).getByText("Find anything: to-dos, events, settings (⌘P)")).toBeTruthy()
  })

  it("are yours in the Inbox, on its buttons and in what they do", async () => {
    await change({ inboxEdit: "x" })
    const { user } = await openFriday("/inbox")
    const list = await screen.findByRole("list", { name: "Waiting for you" })
    await user.click(await within(list).findByText(/PHYS 1112 practice prelim/, {}, { timeout: 10_000 }))
    const edit = await screen.findByRole("button", { name: /^Edit/ })
    expect(edit.querySelector("kbd")?.textContent).toBe("X")
    await user.keyboard("e") // Friday's, no longer yours
    expect(screen.queryByRole("button", { name: /^Done editing/ })).toBeNull()
    await user.keyboard("x")
    expect(await screen.findByRole("button", { name: /^Done editing/ })).toBeTruthy()
  })

  it("are yours in what a toast says undoes it", () => {
    const client = new QueryClient()
    expect(undoes(client)).toBe("⌘Z undoes it")
    client.setQueryData(["settings"], { shortcuts: { ...FRIDAYS, keys: { undo: "cmd+u" } } })
    expect(undoes(client)).toBe("⌘U undoes it")
  })
})
