// @vitest-environment happy-dom
// 24 Dec, the audit: with the week chosen and the window too narrow for one, Plan shows a day, and the Mac app's
// Previous and Next went seven days while the page's own arrows went one.
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { never, onePage } from "@/test/onePage"
import { Shell } from "./Shell"

const TODAY = "2026-12-22"
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 10, 0))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})
const menu = (action: string) => act(() => void window.dispatchEvent(new CustomEvent("friday:host", { detail: { action } })))

it("the Mac app's Next and Previous go as far as the page's arrows, in a narrow window and a wide one", () => {
  for (const [width, days] of [[700, ["2026-12-23", "2026-12-21"]], [1440, ["2026-12-29", "2026-12-15"]]] as const) {
    window.innerWidth = width
    const { shell } = onePage(TODAY, <Shell />, { "*": never })
    const goes = (press: () => void) => {
      press()
      const at = shell().place
      act(() => shell().setPlace({ view: 7, first: null }))
      return at
    }
    const [next, previous] = days.map((first) => ({ view: 7, first })) // the week is still what's chosen, for a wider window
    expect([goes(() => menu("next")), goes(() => menu("previous"))], `${width}px`).toEqual([next, previous])
    expect([goes(() => fireEvent.click(screen.getByRole("button", { name: "Next" }))), goes(() => fireEvent.click(screen.getByRole("button", { name: "Previous" })))]).toEqual([next, previous])
    cleanup()
  }
})
