import { describe, expect, it } from "vitest"
import { keyAction } from "./useKeys"

const press = (key: string, extra: Partial<{ meta: boolean; alt: boolean; busy: boolean; modal: boolean }> = {}) =>
  keyAction({ key, meta: false, alt: false, busy: false, ...extra })

describe("shortcuts", () => {
  it("map single keys to their actions", () => {
    expect([press("n"), press("w"), press("m"), press("]"), press(" "), press("ArrowDown")]).toEqual([
      "quickAdd",
      "week",
      "month",
      "next",
      "timer",
      "later",
    ])
  })

  it("leave typing alone, except for the palette", () => {
    expect(press("n", { busy: true })).toBeNull()
    expect(press("z", { meta: true, busy: true })).toBeNull()
    expect(press("k", { meta: true, busy: true })).toBe("palette")
    expect(press("f", { meta: true })).toBe("palette")
  })

  it("read ⌘Z as undo and ignore other modified keys", () => {
    expect(press("z", { meta: true })).toBe("undo")
    expect(press("w", { meta: true })).toBeNull()
    expect(press("3", { meta: true })).toBeNull()
    expect(press("3")).toBe("three") // the 3 days view
  })

  // 24 Dec, the user's answer: ⌃⌘1 to 6 are the Mac app's pages, so ⌃ and ⌘ together are never ⌘'s own
  it("⌃⌘ with a key does nothing ⌘ with it does", () => {
    const both = (key: string, keys?: object) => press(key, { meta: true, both: true, keys } as never)
    expect(["1", "z", "k", "f", "3"].map((key) => both(key))).toEqual([null, null, null, null, null])
    expect(both("1", { day: "cmd+1" })).toBeNull()
    expect(press("1", { meta: true, keys: { day: "cmd+1" } } as never)).toBe("day")
    expect(both("g", { shove: "ctrl+cmd+g" })).toBe("shove") // one you chose
    expect(both("ArrowUp")).toBeNull()
  })

  // 24 Dec, the audit: ⌘Z then ⌘⇧Z, to have it back as everywhere else, took one more change back
  it("⌘⇧Z, Redo everywhere else, undoes nothing: Friday has no redo", () => {
    const shifted = (key: string, extra: object = {}) => press(key, { meta: true, shift: true, ...extra } as never)
    expect([shifted("Z"), shifted("z")]).toEqual([null, null])
    expect(shifted("Z", { keys: { shove: "cmd+z", undo: "cmd+u" } })).toBeNull() // whatever ⌘Z is
    expect(press("z", { meta: true, shift: false } as never)).toBe("undo")
    expect(press("Z", { meta: true })).toBe("undo") // Caps Lock is no Shift
    expect(shifted("+", { keys: { shove: "cmd+plus" } })).toBe("shove") // a character that needs ⇧ goes on working
    expect(shifted("K")).toBe("palette")
  })

  it("follow the keys you changed in Settings → Shortcuts (21 Dec)", () => {
    const keys = { quickAdd: "q", palette: "cmd+p", three: "y" }
    expect(press("q", { keys } as never)).toBe("quickAdd")
    expect(press("n", { keys } as never)).toBeNull() // moved: N no longer adds
    expect(press("p", { meta: true, busy: true, keys } as never)).toBe("palette") // even while typing, as ⌘K was
    expect(press("k", { meta: true, keys } as never)).toBeNull()
    expect(press("f", { meta: true, keys } as never)).toBe("palette") // ⌘F stays, as on a Mac
    expect(press("y", { keys } as never)).toBe("three")
    expect(press("a")).toBeNull() // the Inbox's keys are the Inbox's
    expect(press("ArrowUp")).toBe("earlier")
  })

  it("with ⌥ follow the key, whatever it types on a Mac (22 Dec)", () => {
    const keys = { shove: "alt+s" }
    expect(press("ß", { alt: true, keyCode: 83, keys } as never)).toBe("shove")
  })

  it("wait while setup or a dialog is open over the page, even ⌘K", () => {
    // the audit, 31 Oct: under setup, Space ran the timer and ⌘K swapped setup for search
    expect(press(" ", { modal: true })).toBeNull()
    expect(press("k", { meta: true, modal: true })).toBeNull()
    expect(press("z", { meta: true, modal: true })).toBeNull()
  })

  it("let Search's own key through when Search is what's open, to close it (23 Dec, the audit)", () => {
    // Search is a dialog like any other, so its key waited under it: ⌘K again never closed it, as asked on 27 Oct
    const search = { meta: true, busy: true, modal: true, searching: true } as never
    expect(press("k", search)).toBe("palette")
    expect(press("f", search)).toBe("palette")
    expect(press("z", search)).toBeNull() // every other key waits, as under any dialog
    expect(press(" ", { modal: true, searching: true } as never)).toBeNull()
    expect(press("k", { meta: true, busy: true, modal: true, searching: false } as never)).toBeNull()
  })
})
