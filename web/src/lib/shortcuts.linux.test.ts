// @vitest-environment happy-dom
// A shortcut as Friday for Linux names it (H254, and 22 Dec: every key is said through lib/shortcuts since you can
// change them): Ctrl where a Mac has ⌘, wherever the page says one.
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import { setOnLinux } from "@/host"
import { undoes } from "@/hooks/useKeys"
import { ANYWHERE, asCaps, FIXED, said } from "./shortcuts"

describe("a shortcut on Linux's keyboard", () => {
  it("is Ctrl where the Mac has ⌘, Ctrl first, joined with +; the Mac's stays as it was", () => {
    expect([said("cmd+k", true), said("alt+cmd+1", true), said("n", true), said("cmd+plus", true)]).toEqual(["Ctrl+K", "Ctrl+Alt+1", "N", "Ctrl++"])
    expect([said("cmd+k", false), said("alt+cmd+1", false)]).toEqual(["⌘K", "⌥⌘1"])
    expect(asCaps(["⌥", "⌘", "1–9"], true)).toEqual(["Ctrl", "Alt", "1–9"])
    for (const f of FIXED) expect(asCaps(f.keys, true).join("")).not.toMatch(/[⌘⌥⌃⇧]/)
  })

  it("one from any app has the Super key where the Mac has ⌘: Ctrl is a key of its own there (22 Dec)", () => {
    expect(said("ctrl+alt+cmd+KeyF", true)).toBe("Ctrl+Alt+Super+F")
    expect([said("cmd+Space", true), said("shift+cmd+Digit3", true), said("ctrl+ArrowUp", true)]).toEqual(["Super+Space", "Shift+Super+3", "Ctrl+↑"])
    for (const k of ANYWHERE) expect(said(k.key, true)).not.toMatch(/Ctrl.*Ctrl|[⌘⌥⌃⇧]/)
    expect(said("ctrl+alt+cmd+KeyF", false)).toBe("⌃⌥⌘F")
  })

  it("is said so where words are made outside a component: a toast's Undo", () => {
    setOnLinux(true)
    expect(undoes(new QueryClient())).toBe("Ctrl+Z undoes it")
    setOnLinux(false)
    expect(undoes(new QueryClient())).toBe("⌘Z undoes it")
  })
})
