// @vitest-environment happy-dom
// What the drawer's frame says of itself, for what stands beside it (24 Dec, the audit: the toasts stood over its ✕).
import { cleanup } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { DrawerFrame } from "./Drawer"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  window.localStorage.clear()
  window.innerWidth = 1440
})
const room = () => document.documentElement.style.getPropertyValue("--fr-drawer-room")
const frame = (width: number) => {
  window.innerWidth = width
  return onePage("2026-12-23", <DrawerFrame>Dinner</DrawerFrame>, { "*": {} })
}
const at = () => document.querySelector("aside.fr-drawer") as HTMLElement

describe("the drawer's frame", () => {
  it("beside the calendar, says how much of the right it takes", () => {
    const { unmount } = frame(1440)
    expect(at().hasAttribute("data-over")).toBe(false)
    expect(room()).toBe("352px") // 340 wide, 12 from the edge
    unmount()
    expect(room()).toBe("")
  })
  it("over the calendar, says so", () => {
    frame(900)
    expect(at().hasAttribute("data-over")).toBe(true)
  })
})
