// @vitest-environment happy-dom
// Friday's own menus answer the arrow keys (24 Dec, the audit: each said it was a list box, where the arrows are how you
// choose, and only Tab went through it, one option at a time).
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { PigmentMenu } from "@/settings/CalendarsSection"
import { PIGMENTS } from "@/lib/pigments"
import { Menu } from "./controls"

vi.mock("@/theme/LookProvider", () => ({ useLook: () => ({ light: true }) }))
afterEach(cleanup)

const KINDS = ["Reading", "Assignment", "Errand"]
const on = () => document.activeElement?.textContent

function menu(value = "Assignment") {
  const picked = vi.fn()
  const outer = vi.fn()
  render(<div onKeyDown={outer}><Menu label="Kind" options={KINDS.map((k) => ({ value: k, label: k }))} value={value} onPick={picked} /></div>)
  return { picked, outer, user: userEvent.setup(), button: screen.getByRole("button", { name: "Kind" }) }
}

describe("a menu's arrow keys", () => {
  it("start from the option chosen, and stop at the ends", async () => {
    const { user, button, picked } = menu()
    button.focus()
    await user.keyboard("{Enter}")
    expect(on()).toBe("Assignment")
    await user.keyboard("{ArrowDown}")
    expect(on()).toBe("Errand")
    await user.keyboard("{ArrowDown}")
    expect(on()).toBe("Errand")
    await user.keyboard("{Home}")
    expect(on()).toBe("Reading")
    await user.keyboard("{ArrowUp}")
    expect(on()).toBe("Reading")
    await user.keyboard("{End}")
    expect(on()).toBe("Errand")
    expect(picked).not.toHaveBeenCalled() // only moved
    await user.keyboard("{Enter}")
    expect(picked.mock.calls).toEqual([["Errand"]])
    expect(screen.queryByRole("listbox")).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it("start from the first when none is chosen", async () => {
    const { user, button } = menu("Something else")
    await user.click(button)
    expect(on()).toBe("Reading")
  })

  it("are the menu's alone while it's open: the page neither scrolls nor moves its day", async () => {
    const { user, button, outer } = menu()
    await user.click(button)
    outer.mockClear()
    expect(fireEvent.keyDown(document.activeElement as Element, { key: "ArrowDown" })).toBe(false)
    expect(outer).not.toHaveBeenCalled()
    await user.keyboard("{Escape}")
    expect(document.activeElement).toBe(button)
    expect(fireEvent.keyDown(button, { key: "ArrowDown" })).toBe(true) // closed, it's the page's
    expect(outer).toHaveBeenCalled()
  })

  it("the pigment menu's too", async () => {
    const picked = vi.fn()
    const user = userEvent.setup()
    render(<PigmentMenu value={PIGMENTS[0].id} onPick={picked} />)
    await user.click(document.querySelector('button[aria-haspopup="listbox"]') as HTMLElement)
    expect(on()).toBe(PIGMENTS[0].name)
    await user.keyboard("{ArrowDown}{Enter}")
    expect(picked.mock.calls).toEqual([[PIGMENTS[1].id]])
  })
})
