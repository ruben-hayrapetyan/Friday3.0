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

// 24 Dec, the audit: Escape in a length box of a dialog put the length back and closed the dialog too, with what you
// had filled in lost (a native dialog closes on an Escape nothing took).
describe("Escape in a length box in a dialog", () => {
  it("puts back what was there first, and only then is the dialog's", async () => {
    const user = userEvent.setup()
    render(<LengthInput value={90} onPick={vi.fn()} />)
    const box = screen.getByRole("textbox", { name: "Length" }) as HTMLInputElement
    await user.clear(box)
    await user.type(box, "3h")
    expect(fireEvent.keyDown(box, { key: "Escape" })).toBe(false) // taken
    expect(box.value).toBe("1h 30m")
    expect(fireEvent.keyDown(box, { key: "Escape" })).toBe(true) // the dialog's
  })
})

// 24 Dec, the audit: 80h typed for an ongoing project read "→ 80h" and was saved as 60h with nothing said
describe("the most a length can be", () => {
  it("is said, and what's over it isn't saved", async () => {
    const picked = vi.fn()
    const user = userEvent.setup()
    render(<LengthInput value={null} onPick={picked} most={60 * 60} />)
    const box = screen.getByRole("textbox", { name: "Length" }) as HTMLInputElement
    await user.type(box, "80h{Enter}")
    expect(screen.getByText("At most 60h")).toBeTruthy()
    expect(box.value).toBe("80h")
    expect(box.getAttribute("aria-invalid")).toBe("true")
    fireEvent.blur(box)
    expect(picked).not.toHaveBeenCalled()
    await user.type(box, "60h{Enter}")
    expect(picked.mock.calls).toEqual([[3600]])
  })

  it("in a field's Or type box too", async () => {
    const picked = vi.fn()
    const user = userEvent.setup()
    render(<LengthField label="Hours a week" value={60} onPick={picked} most={60 * 60} />)
    await user.click(screen.getByRole("button", { name: /^Hours a week: / }))
    await user.type(screen.getByRole("textbox", { name: "Hours a week, typed" }), "61h{Enter}")
    expect(screen.getByText("At most 60h")).toBeTruthy()
    expect(picked).not.toHaveBeenCalled()
  })
})

// 24 Dec, the audit: a bare time already past today was moved to tomorrow twice, by Friday's own reading and again
// here, so "3pm" typed at 3:05pm on the 23rd was read as the 25th; and a slow answer for what was typed before showed
// for what's typed now.
describe("a due as Friday reads it", () => {
  function reads() {
    const waiting = new Map<string, (due: string) => void>()
    vi.stubGlobal("fetch", vi.fn((url: string) => new Promise<Response>((go) => {
      const text = new URL(String(url), "http://friday.test").searchParams.get("text") as string
      waiting.set(text, (due) => go(new Response(JSON.stringify({ fields: { due_local: due }, spans: [], warnings: [] }))))
    })))
    return waiting
  }
  const due = () => document.querySelector("[data-due-reading]")?.textContent
  afterEach(() => (vi.unstubAllGlobals(), vi.useRealTimers()))

  it("is the day it says, not the day after it", async () => {
    vi.useFakeTimers({ toFake: ["Date"] })
    vi.setSystemTime(new Date(2026, 11, 23, 15, 5))
    const waiting = reads()
    const user = userEvent.setup()
    render(<DuePicker value={null} today="2026-12-23" onPick={vi.fn()} />)
    await user.type(screen.getByLabelText("Due"), "dec 23 3pm")
    await waitFor(() => expect(waiting.has("x due dec 23 3pm")).toBe(true))
    waiting.get("x due dec 23 3pm")?.("2026-12-23T15:00")
    await waitFor(() => expect(due()).toMatch(/3pm/))
    expect(due()).toMatch(/\(today\)/)
  })

  it("is of the words there now, not an answer for the ones before", async () => {
    const waiting = reads()
    const user = userEvent.setup()
    render(<DuePicker value={null} today="2026-12-23" onPick={vi.fn()} />)
    const box = screen.getByLabelText("Due")
    await user.type(box, "dec 30")
    await waitFor(() => expect(waiting.has("x due dec 30")).toBe(true))
    await user.type(box, " 5pm")
    await waitFor(() => expect(waiting.has("x due dec 30 5pm")).toBe(true))
    waiting.get("x due dec 30 5pm")?.("2026-12-30T17:00")
    await waitFor(() => expect(due()).toMatch(/5pm/))
    waiting.get("x due dec 30")?.("2026-12-30T23:59")
    await new Promise((go) => setTimeout(go, 30))
    expect(due()).toMatch(/5pm/)
  })
})
