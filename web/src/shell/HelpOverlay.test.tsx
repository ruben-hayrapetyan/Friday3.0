// @vitest-environment happy-dom
// The ? over a page has the keys while it's open, as any dialog of Friday's (24 Dec, the audit: after a click on its
// text, Space started the timer under it, and Tab walked out into the page).
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { useKeys } from "@/hooks/useKeys"
import { onePage } from "@/test/onePage"
import { HelpOverlay } from "./HelpOverlay"
import { useShell } from "./ShellContext"

afterEach(() => (cleanup(), vi.restoreAllMocks()))

const did: string[] = []
function Page() {
  const { help, setHelp } = useShell()
  useKeys({ timer: () => void did.push("timer"), shove: () => void did.push("shove"), quickAdd: () => void did.push("quickAdd") })
  return (
    <>
      <button onClick={() => setHelp(true)}>?</button>
      <button>Behind</button>
      {help && <HelpOverlay />}
    </>
  )
}
const help = () => screen.queryByRole("dialog", { name: "What's on this page" })

describe("the help over the page", () => {
  it("keeps the page's keys waiting, the focus on none of its buttons too", async () => {
    did.length = 0
    onePage("2026-12-24", <Page />, { settings: {} })
    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: "?" }))
    act(() => (document.activeElement as HTMLElement).blur()) // as a click on its text leaves it
    for (const key of [" ", "s", "n"]) fireEvent.keyDown(document.body, { key })
    expect(did).toEqual([])
    fireEvent.keyDown(document.body, { key: "Escape" })
    expect(help()).toBeNull()
    for (const key of ["s"]) fireEvent.keyDown(document.body, { key })
    expect(did).toEqual(["shove"]) // and has them back once it's closed
  })
  it("keeps Tab inside it, both ways", async () => {
    onePage("2026-12-24", <Page />, { settings: {} })
    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: "?" }))
    expect(document.activeElement?.textContent).toBe("Close")
    await user.tab()
    expect(document.activeElement?.textContent).toBe("Take the tour")
    await user.tab({ shift: true })
    expect(document.activeElement?.textContent).toBe("Close")
  })
})
