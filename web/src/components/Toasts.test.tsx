// @vitest-environment happy-dom
// 23 Dec, the audit: a to-do named by a long web address, ticked off, ran its message out of the box that says it.
import { act, cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { type Toast, Toasts, useToast } from "./Toasts"

afterEach(cleanup)

describe("a message", () => {
  it("wraps anywhere, so a word longer than its box stays in it", () => {
    let say: (toast: Toast) => void = () => {}
    const Page = () => ((say = useToast()), null)
    render(
      <Toasts>
        <Page />
      </Toasts>,
    )
    const message = `https://example.com/${"a".repeat(200)}: done`
    act(() => say({ message, action: { label: "Undo", run: () => {} } }))
    const said = screen.getByText(message)
    expect([said.style.overflowWrap, Number.parseFloat(said.style.minWidth)]).toEqual(["anywhere", 0])
  })
})
