// On a phone the title row scrolls sideways, so it cuts off whatever hangs below it: its menus are drawn over the page
// (23 Dec, the audit: To-do's View options and Settings' Change a Setup answer showed their top few pixels).
import { act, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { openFriday } from "@/test/friday"

const wide = window.innerWidth
const width = (w: number) => act(() => ((window.innerWidth = w), void window.dispatchEvent(new Event("resize"))))
afterEach(() => width(wide))

async function openNarrow(route: string) {
  const friday = await openFriday(route)
  width(390)
  await waitFor(() => expect(screen.queryByRole("button", { name: "Settings" })).toBeNull()) // the wide bar is gone
  return friday
}

/** The menu a control is in: what floats, not what it sits in. */
const floats = (el: HTMLElement) => {
  let at: HTMLElement | null = el
  while (at && !["absolute", "fixed"].includes(at.style.position)) at = at.parentElement
  return at?.style.position
}

describe("a title row's menus, on a phone", () => {
  it("To-do's View options opens over the page", async () => {
    const { user } = await openNarrow("/todo")
    await user.click(await screen.findByRole("button", { name: "View options" }))
    const menu = document.querySelector<HTMLElement>("[data-menu]")!
    expect(menu.style.position).toBe("fixed")
    expect(within(menu).getAllByRole("button").length).toBeGreaterThan(0)
    await user.keyboard("{Escape}")
    await waitFor(() => expect(document.querySelector("[data-menu]")).toBeNull())
  })

  it("so does Change a Setup answer, and it opens that question", async () => {
    const { user } = await openNarrow("/settings/appearance")
    await user.click(await screen.findByRole("button", { name: /Change a Setup answer/ }))
    const answer = await screen.findByRole("menuitem", { name: "When you get up" })
    expect(floats(answer)).toBe("fixed")
    await user.click(answer)
    await waitFor(() => expect(screen.queryByRole("menuitem", { name: "When you get up" })).toBeNull())
  })
})
