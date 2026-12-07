// @vitest-environment happy-dom
// A box's least width is its hint's, as the browser draws it (lib/fitHint.ts; 6 Dec: three hints cut off by 3 to 11px
// on debian's Chrome, which draws Friday's fonts a little wider than a Mac): the hint measured in the box's font, with
// its padding and border, and 2px to spare.
import { afterEach, describe, expect, it, vi } from "vitest"

describe("a box as wide as its hint", () => {
  afterEach(() => vi.restoreAllMocks())

  it("measures the hint in the box's own font and keeps its padding and border", async () => {
    const fonts: string[] = []
    const made = document.createElement.bind(document)
    vi.spyOn(document, "createElement").mockImplementation(((tag: string) =>
      tag === "canvas"
        ? ({ getContext: () => ({ set font(f: string) { fonts.push(f) }, measureText: (t: string) => ({ width: t.length * 7 }) }) } as unknown as HTMLCanvasElement)
        : made(tag)) as typeof document.createElement)
    const { fitHint, hintWidth } = await import("./fitHint")
    const box = document.createElement("input")
    box.placeholder = "New kind, e.g. Lab report" // 25 characters, 175px in the stand-in font
    box.style.cssText = "font: 13px Inter; padding: 5px 8px; border: 1px solid black; width: 100px"
    document.body.appendChild(box)
    expect(hintWidth(box)).toBe(175 + 16 + 2 + 2)
    fitHint(box)
    expect(box.style.minWidth).toBe("195px")
    expect(fonts.at(-1)).toContain("Inter")
  })

  it("leaves a box with no hint, or nothing to measure with, as it is", async () => {
    const { fitHint, hintWidth } = await import("./fitHint")
    const box = document.createElement("input")
    expect(hintWidth(box)).toBe(0)
    fitHint(box)
    fitHint(null)
    expect(box.style.minWidth).toBe("")
  })
})
