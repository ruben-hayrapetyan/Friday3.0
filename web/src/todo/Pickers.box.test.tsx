// @vitest-environment happy-dom
// The pickers' boxes by hand (23 Dec, the audit).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { DuePicker, LengthField, LengthInput, RepeatPicker } from "./Pickers"

afterEach(cleanup)

describe("a length field's Or type box", () => {
  const open = async (value: number | null = 60) => {
    const picked = vi.fn()
    const user = userEvent.setup()
    render(<LengthField label="Length" value={value} onPick={picked} />)
    const button = screen.getByRole("button", { name: /^Length: / })
    await user.click(button)
    return { user, picked, button, box: screen.getByRole("textbox", { name: "Length, typed" }) as HTMLInputElement }
  }
  // it saved the length typed: the focus going back to the button left the box, which settles what's in it
  it("Escape closes it and leaves the length as it was", async () => {
    const { user, picked, button } = await open()
    await user.type(screen.getByRole("textbox", { name: "Length, typed" }), "100h{Escape}")
    expect(button.getAttribute("aria-expanded")).toBe("false")
    expect(picked).not.toHaveBeenCalled()
    await user.click(button) // and typed again, it's taken
    await user.type(screen.getByRole("textbox", { name: "Length, typed" }), "2h{Enter}")
    expect(picked.mock.calls).toEqual([[120]])
  })
  // "10m" read back "→ 10m", then Enter emptied the box and nothing was saved or said
  it("under 15 minutes says the least it takes, and keeps what you typed", async () => {
    const { user, picked, button, box } = await open()
    await user.type(box, "10m")
    expect(screen.getByText("At least 15m")).toBeTruthy()
    expect(screen.queryByText("→ 10m")).toBeNull()
    await user.keyboard("{Enter}")
    expect(box.value).toBe("10m")
    expect(button.getAttribute("aria-expanded")).toBe("true")
    expect(picked).not.toHaveBeenCalled()
    await user.clear(box)
    await user.type(box, "15m{Enter}")
    expect(picked.mock.calls).toEqual([[15]])
  })
})

describe("a length box on its own", () => {
  it("takes any length, and Escape puts back the one there was", async () => {
    const picked = vi.fn()
    const user = userEvent.setup()
    render(<LengthInput value={90} onPick={picked} />)
    const box = screen.getByRole("textbox", { name: "Length" }) as HTMLInputElement
    await user.clear(box)
    await user.type(box, "3h{Escape}")
    expect(box.value).toBe("1h 30m")
    fireEvent.blur(box)
    expect(picked).not.toHaveBeenCalled()
    await user.clear(box)
    await user.type(box, "5m{Enter}")
    expect(picked.mock.calls).toEqual([[5]])
  })
})

describe("a due box", () => {
  const TODAY = "2026-12-23"
  it("for several with dues of their own says so, and lights nothing", () => {
    const { rerender } = render(<DuePicker mixed value={null} today={TODAY} onPick={() => {}} />)
    expect(screen.getByText("Each its own.")).toBeTruthy()
    const lit = () => screen.getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") === "true")
    expect(lit()).toEqual([])
    rerender(<DuePicker value={null} today={TODAY} onPick={() => {}} />) // none of them has one
    expect(screen.getByText("No due date yet.")).toBeTruthy()
    expect(lit().map((b) => b.textContent)).toEqual(["No due date"])
  })
  it("empty, leaves Escape to what it's in; with words in it, clears those first", async () => {
    const outside = vi.fn()
    const user = userEvent.setup()
    render(
      <div onKeyDown={(e) => e.key === "Escape" && outside()}>
        <DuePicker value={null} today={TODAY} onPick={() => {}} />
      </div>,
    )
    await user.type(screen.getByRole("textbox", { name: "Due" }), "fri{Escape}")
    expect(outside).not.toHaveBeenCalled()
    await user.keyboard("{Escape}")
    await waitFor(() => expect(outside).toHaveBeenCalledTimes(1))
  })
})

describe("the repeat picker", () => {
  const lit = (name: string) => {
    const b = screen.getByRole("button", { name })
    return b.getAttribute("aria-pressed") === "true"
  }
  it("shows every other week and a last day as they are, and keeps both when a day is pressed", async () => {
    const picked = vi.fn()
    const user = userEvent.setup()
    render(<RepeatPicker value={{ every: "rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU;UNTIL=20261230T235959", perWindow: null }} onPick={picked} />)
    expect(lit("Never")).toBe(false)
    expect(screen.getByText("Every other Tue, until Dec 30.")).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Thursday" }))
    expect(picked).toHaveBeenLastCalledWith({ every: "rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH;UNTIL=20261230T235959", perWindow: null })
    await user.click(screen.getByRole("button", { name: "Never" }))
    expect(picked).toHaveBeenLastCalledWith({ every: "rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU", perWindow: null })
    await user.click(screen.getByRole("button", { name: "After 5 times" }))
    expect(picked).toHaveBeenLastCalledWith({ every: "rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU;COUNT=5", perWindow: null })
  })
})
