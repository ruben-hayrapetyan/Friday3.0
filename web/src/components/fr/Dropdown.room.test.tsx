// @vitest-environment happy-dom
// 23 Dec, the audit: the Plan, Show and More menus had no greatest height, so on a short window their last rows were
// past its edge with no way to them. They take the room there is, up or down, and scroll.
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { ShellProvider } from "@/shell/ShellContext"
import { Dropdown } from "./Dropdown"

afterEach(() => (cleanup(), vi.restoreAllMocks()))

function opened(tall: number, button: { top: number; bottom: number }, up = false) {
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(tall)
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(100, button.top, 80, button.bottom - button.top))
  const { container } = render(
    <ShellProvider today="2026-12-23">
      <Dropdown icon="list" label="Show" up={up}>{() => <span>Rows</span>}</Dropdown>
    </ShellProvider>,
  )
  fireEvent.click(screen.getByRole("button", { name: "Show" }))
  return container.querySelector("[data-menu]") as HTMLElement
}

it("one taller than the room below its button scrolls inside it", () => {
  const menu = opened(5000, { top: 20, bottom: 52 })
  expect(menu.style.maxHeight).toBe(`${window.innerHeight - 52 - 18}px`)
  expect(menu.style.overflowY).toBe("auto")
})

it("one that opens up takes the room above", () => {
  const menu = opened(5000, { top: 300, bottom: 332 }, true)
  expect(menu.style.maxHeight).toBe("282px")
  expect(menu.style.overflowY).toBe("auto")
})

it("one with room enough is as it was", () => {
  const menu = opened(200, { top: 20, bottom: 52 })
  expect(menu.style.maxHeight).toBe("")
  expect(menu.style.overflowY).toBe("")
})
