// @vitest-environment happy-dom
// A box's least width is its hint's, as the page draws it (lib/fitHint.ts; 6 Dec: three hints cut off by 3 to 11px on
// debian's Chrome, which draws the system's font wider than a Mac; 7 Dec: measured with a canvas, Linux's font wasn't
// the one measured). The hint is measured in a hidden line with the box's font: its width there, the box's padding and
// border, and 2px to spare, against the room the box has inside its padding as drawn. The test page draws nothing, so
// a line's width is stood in for (7px a character), and the box's width and room (7 Dec: Chrome's box 200px wide had
// 182px inside its border).
import { afterEach, describe, expect, it, vi } from "vitest"
import { fitHint, hintWidth } from "./fitHint"

const lines: { text: string; font: string; family: string }[] = []

function drawsText() {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (this.tagName === "SPAN") lines.push({ text: this.textContent ?? "", font: this.style.fontSize, family: this.style.fontFamily })
    const width = this.tagName === "SPAN" ? (this.textContent ?? "").length * 7 : 0
    return { width, height: 16, x: 0, y: 0, top: 0, left: 0, right: width, bottom: 16, toJSON: () => ({}) } as DOMRect
  })
}

function box(placeholder: string, style: string, drawn = { width: 200, inside: 182 }): HTMLInputElement {
  const b = document.createElement("input")
  b.placeholder = placeholder
  b.style.cssText = style
  Object.defineProperty(b, "offsetWidth", { get: () => drawn.width })
  Object.defineProperty(b, "clientWidth", { get: () => drawn.inside })
  document.body.appendChild(b)
  return b
}

describe("a box as wide as its hint", () => {
  afterEach(() => (vi.restoreAllMocks(), (lines.length = 0), (document.body.innerHTML = "")))

  it("measures the hint in a line with the box's own font, keeping its padding and border", () => {
    drawsText()
    // 175px of hint, 182 - 16 = 166 inside its padding: 9px short, so 200 + 9 + 2
    const b = box("New kind, e.g. Lab report", "font-size: 14px; font-family: system-ui, Inter; padding: 5px 8px; border: 1px solid black; width: 200px")
    expect(hintWidth(b)).toBe(211)
    fitHint(b)
    expect(b.style.minWidth).toBe("211px")
    expect(lines.at(-1)).toEqual({ text: "New kind, e.g. Lab report", font: "14px", family: "system-ui, Inter" })
    expect(document.querySelectorAll("span").length).toBe(0) // the line is taken away again
  })

  // 7 Dec: Chrome's computed `font` is empty for a box whose font features the shorthand can't say; measuring needs
  // only its parts
  it("measures from the font's parts when the font shorthand is empty", () => {
    drawsText()
    const real = window.getComputedStyle.bind(window)
    vi.spyOn(window, "getComputedStyle").mockImplementation(((el: Element) => new Proxy(real(el), { get: (t, k) => (k === "font" ? "" : Reflect.get(t, k)) })) as typeof window.getComputedStyle)
    const b = box("New pace, e.g. Exam week", "font-size: 13px; font-family: Inter; padding: 5px 8px; border: 1px solid black")
    expect(hintWidth(b)).toBe(200 + (24 * 7 - 166) + 2)
  })

  it("leaves a box whose hint fits as it is, however often it's measured", () => {
    drawsText()
    const b = box("Short", "padding: 5px 8px", { width: 200, inside: 182 })
    expect(hintWidth(b)).toBe(0)
    fitHint(b)
    fitHint(b)
    expect(b.style.minWidth).toBe("")
  })

  it("leaves a box with no hint, off the page, or where nothing is drawn, as it is", () => {
    const empty = box("", "width: 100px")
    fitHint(empty)
    const off = document.createElement("input")
    off.placeholder = "Off the page"
    fitHint(off)
    const drawnNothing = box("Nothing drawn here", "width: 100px") // happy-dom draws no text: width 0
    fitHint(drawnNothing)
    fitHint(null)
    expect([empty, off, drawnNothing].map((b) => b.style.minWidth)).toEqual(["", "", ""])
  })
})
