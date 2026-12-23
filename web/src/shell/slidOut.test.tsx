// @vitest-environment happy-dom
// 23 Dec, the audit: in a narrow window the sidebar, slid out, closed only with a press beside it, and the keyboard
// stayed on the page under it. Escape closes it, as every menu; Tab starts in it and stays there; closed, the focus goes
// back to what opened it.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, describe, expect, it } from "vitest"
import { SlidOut } from "./SlidOut"

afterEach(cleanup)

function Page() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button onClick={() => setOpen(true)}>Menu</button>
      {open && (
        <SlidOut width="200px" onClose={() => setOpen(false)}>
          <a href="#plan">Plan</a>
          <button>Settings</button>
        </SlidOut>
      )}
    </>
  )
}

describe("the slid-out sidebar", () => {
  it("closes with Escape or a press beside it, giving the focus back", () => {
    render(<Page />)
    const menu = screen.getByRole("button", { name: "Menu" })
    menu.focus()
    fireEvent.click(menu)
    const sheet = screen.getByRole("dialog", { name: "Menu" })
    expect(sheet.contains(document.activeElement)).toBe(true)
    fireEvent.keyDown(document.activeElement as Element, { key: "Escape" })
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(document.activeElement).toBe(menu)
    fireEvent.click(menu)
    act(() => (screen.getByRole("dialog", { name: "Menu" }).previousElementSibling as HTMLElement).click())
    expect(screen.queryByRole("dialog")).toBeNull()
  })
  it("closes once a page is picked in it, the one you're on too, but not on a press between", () => {
    render(<Page />)
    fireEvent.click(screen.getByRole("button", { name: "Menu" }))
    fireEvent.click(screen.getByRole("button", { name: "Settings" }))
    fireEvent.click(screen.getByRole("dialog"))
    expect(screen.queryByRole("dialog")).not.toBeNull()
    fireEvent.click(screen.getByRole("link", { name: "Plan" }))
    expect(screen.queryByRole("dialog")).toBeNull()
  })
  it("keeps Tab inside", () => {
    render(<Page />)
    fireEvent.click(screen.getByRole("button", { name: "Menu" }))
    screen.getByRole("button", { name: "Settings" }).focus()
    fireEvent.keyDown(document.activeElement as Element, { key: "Tab" })
    expect(document.activeElement).toBe(screen.getByRole("link", { name: "Plan" }))
  })
})
