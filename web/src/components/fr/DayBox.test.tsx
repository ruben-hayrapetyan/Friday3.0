// @vitest-environment happy-dom
// 23 Dec, the audit: a browser gives a date box's date at every key that makes one, so typing 21 over an exam's day
// saved the 2nd first and pulled its prep there, and typing a year saved the years 2, 20 and 202. One rule for every
// box that's saved as it's changed (DayBox, and useTyped for the others): what's typed is saved once, when it's
// finished: on Enter, on leaving the box, or at once when it's picked and not typed.
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { DayBox, useTyped } from "./DayBox"
import { DateTimeInput } from "./TimeInput"

afterEach(cleanup)

const type = (box: HTMLElement, ...halves: string[]) => {
  for (const value of halves) {
    fireEvent.keyDown(box, { key: "2" })
    fireEvent.change(box, { target: { value } })
  }
}

function Day({ onSave, min }: { onSave: (day: string) => void; min?: string }) {
  const [day, setDay] = useState("2026-12-14")
  return <DayBox label="Day" value={day} min={min} onSave={(d) => (setDay(d), onSave(d))} />
}

describe("a day typed in a date box", () => {
  const open = (min?: string) => {
    const saved = vi.fn()
    const view = render(<Day onSave={saved} min={min} />)
    return { saved, box: screen.getByLabelText("Day") as HTMLInputElement, ...view }
  }

  it("is saved once, whole, on Enter: not the half-typed days on the way", () => {
    const { saved, box } = open()
    type(box, "2026-12-02", "2026-12-21")
    expect(box.value).toBe("2026-12-21")
    expect(saved).not.toHaveBeenCalled()
    fireEvent.keyDown(box, { key: "Enter" })
    fireEvent.blur(box)
    expect(saved.mock.calls).toEqual([["2026-12-21"]])
  })

  it("is saved on leaving the box, and on what holds it going away", () => {
    const first = open()
    type(first.box, "0002-12-14", "0020-12-14", "0202-12-14", "2027-12-14")
    fireEvent.blur(first.box)
    expect(first.saved.mock.calls).toEqual([["2027-12-14"]])
    cleanup()
    const gone = open()
    type(gone.box, "2026-12-16")
    gone.unmount()
    expect(gone.saved.mock.calls).toEqual([["2026-12-16"]])
  })

  it("picked from the box's calendar is saved at once, after typing too", () => {
    const { saved, box } = open()
    fireEvent.pointerDown(box)
    fireEvent.change(box, { target: { value: "2026-12-18" } })
    expect(saved.mock.calls).toEqual([["2026-12-18"]])
    type(box, "2026-12-01")
    fireEvent.pointerDown(box)
    fireEvent.change(box, { target: { value: "2026-12-19" } })
    fireEvent.blur(box)
    expect(saved.mock.calls).toEqual([["2026-12-18"], ["2026-12-19"]])
  })

  it("before the first day it takes, or left blank, goes back as it was, nothing saved", () => {
    const { saved, box } = open("2026-11-12")
    for (const bad of ["0002-12-14", "2026-11-11", ""]) {
      type(box, bad)
      fireEvent.keyDown(box, { key: "Enter" })
      expect(box.value).toBe("2026-12-14")
    }
    expect(saved).not.toHaveBeenCalled()
  })

  it("then Escape puts the day back and goes no further; the next Escape is what it's in's", () => {
    const { saved, box } = open()
    const outside = vi.fn()
    window.addEventListener("keydown", outside)
    try {
      type(box, "2026-12-02")
      outside.mockClear()
      fireEvent.keyDown(box, { key: "Escape" })
      expect(box.value).toBe("2026-12-14")
      expect(outside).not.toHaveBeenCalled()
      fireEvent.keyDown(box, { key: "Escape" })
      expect(outside).toHaveBeenCalledTimes(1)
      fireEvent.blur(box)
      expect(saved).not.toHaveBeenCalled()
    } finally {
      window.removeEventListener("keydown", outside)
    }
  })
})

describe("the same rule for another box", () => {
  function Hours({ onSave }: { onSave: (n: number) => void }) {
    const [hours, setHours] = useState(8)
    const typed = useTyped(String(hours), (v) => (setHours(Number(v)), onSave(Number(v))), (v) => Number(v) >= 1 && Number(v) <= 24)
    return <input type="number" aria-label="Hours" {...typed} />
  }
  it("a number typed is saved whole, one that can't be isn't, and its arrows save at once", () => {
    const saved = vi.fn()
    render(<Hours onSave={saved} />)
    const box = screen.getByLabelText("Hours") as HTMLInputElement
    type(box, "1", "12")
    expect(saved).not.toHaveBeenCalled()
    fireEvent.blur(box)
    type(box, "120")
    fireEvent.blur(box)
    expect(box.value).toBe("12")
    fireEvent.pointerDown(box)
    fireEvent.change(box, { target: { value: "13" } })
    expect(saved.mock.calls).toEqual([[12], [13]])
  })
})

describe("a day beside a time (DateTimeInput)", () => {
  function When({ onChange }: { onChange: (v: string | null) => void }) {
    const [at, setAt] = useState<string | null>("2026-12-14T09:00")
    return <DateTimeInput label="Start" value={at} onChange={(v) => (setAt(v), onChange(v))} />
  }
  it("takes the typed day once it's finished, and a day taken out is none", () => {
    const changed = vi.fn()
    render(<When onChange={changed} />)
    const box = screen.getByLabelText("Start day") as HTMLInputElement
    type(box, "2026-12-02", "2026-12-21")
    expect(changed).not.toHaveBeenCalled()
    fireEvent.blur(box)
    type(box, "")
    fireEvent.blur(box)
    expect(changed.mock.calls).toEqual([["2026-12-21T09:00"], [null]])
  })
})

describe("words that come with no key pressed", () => {
  const Words = ({ onSave }: { onSave: (v: string) => void }) => {
    const [value, setValue] = useState("2h")
    return <input aria-label="Length" {...useTyped(value, (v) => (setValue(v), onSave(v)))} />
  }
  const open = () => {
    const saved = vi.fn()
    render(<Words onSave={saved} />)
    return { saved, box: screen.getByLabelText("Length") as HTMLInputElement }
  }
  /** What the browser does for dictation, a menu's Paste or Cut: the change says what kind it is, and no key goes with it. */
  const comes = (box: HTMLInputElement, value: string, inputType: string) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(box, value)
    fireEvent(box, new InputEvent("input", { bubbles: true, inputType }))
  }

  it("dictated, are saved once they're finished, not half said", () => {
    const { saved, box } = open()
    comes(box, "1", "insertText")
    comes(box, "1 hour", "insertDictationResult")
    comes(box, "1 hour 30", "insertReplacementText")
    expect([box.value, saved.mock.calls]).toEqual(["1 hour 30", []])
    fireEvent.blur(box)
    expect(saved.mock.calls).toEqual([["1 hour 30"]])
  })

  it("cut from a menu, leave the box empty to paste into, and it isn't put back", () => {
    const { saved, box } = open()
    fireEvent.pointerDown(box)
    comes(box, "", "deleteByCut")
    expect(box.value).toBe("")
    comes(box, "45m", "insertFromPaste")
    expect(saved).not.toHaveBeenCalled()
    fireEvent.keyDown(box, { key: "Enter" })
    expect(saved.mock.calls).toEqual([["45m"]])
  })

  it("a number's arrows still save at once: such a change says no kind", () => {
    const { saved, box } = open()
    fireEvent.pointerDown(box)
    fireEvent.change(box, { target: { value: "3h" } })
    expect(saved.mock.calls).toEqual([["3h"]])
  })
})

// 24 Dec, the audit: with half of a due retyped, Return took the due out (the browser gives half a date as blank), where
// leaving the box put the old one back. The same however you finish, and nothing you cleared whole is put back.
describe("half a date", () => {
  const open = () => {
    const saved = vi.fn()
    const view = render(<DateTimeInput label="Due" value="2026-12-14T17:00" onChange={saved} />)
    const box = screen.getByLabelText("Due day") as HTMLInputElement
    const half = (badInput: boolean) => {
      Object.defineProperty(box, "validity", { configurable: true, value: { badInput } })
      type(box, "")
    }
    return { saved, box, half, ...view }
  }
  it.each([
    ["Return", ({ box }: ReturnType<typeof open>) => fireEvent.keyDown(box, { key: "Enter" })],
    ["leaving the box", ({ box }: ReturnType<typeof open>) => fireEvent.blur(box)],
    ["what holds it going away", ({ unmount }: ReturnType<typeof open>) => unmount()],
  ])("is put back, not taken out, by %s", (_, finish) => {
    const at = open()
    at.half(true)
    finish(at)
    expect(at.saved).not.toHaveBeenCalled()
  })
  it("a day cleared whole, then Return, is none", () => {
    const { saved, box, half } = open()
    half(false)
    fireEvent.keyDown(box, { key: "Enter" })
    expect(saved).toHaveBeenCalledTimes(1)
  })
})
