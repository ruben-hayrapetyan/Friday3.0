// A text box at least as wide as its hint, measured in the font the browser draws it in (6 Dec: on debian's Chrome,
// which draws Friday's fonts a little wider than a Mac does, three hints were cut off by 3 to 11px: the due box's "fri
// 5pm, tomorrow, oct 30, in 3 days…", "New kind, e.g. Lab report" and "New pace, e.g. Exam week"; a Linux test user's
// browser would cut them too). Measured again once the page's own fonts have loaded. Use it as the box's ref.

let canvas: CanvasRenderingContext2D | null | undefined

/** How wide the box must be for its whole hint: the hint in its font, its padding and its border, and 2px to spare. */
export function hintWidth(box: HTMLInputElement): number {
  if (!box.placeholder) return 0
  canvas ??= document.createElement("canvas").getContext("2d")
  const css = getComputedStyle(box)
  if (!canvas || !css.font) return 0 // a test page without a canvas: nothing to measure with
  canvas.font = css.font
  const sides = ["paddingLeft", "paddingRight", "borderLeftWidth", "borderRightWidth"] as const
  return Math.ceil(canvas.measureText(box.placeholder).width + sides.reduce((n, k) => n + (parseFloat(css[k]) || 0), 0)) + 2
}

/** The box's ref: its least width is its hint's. */
export function fitHint(box: HTMLInputElement | null): void {
  if (!box || typeof document === "undefined") return
  const fit = () => {
    const width = hintWidth(box)
    if (width > 0) box.style.minWidth = `${width}px`
  }
  fit()
  void document.fonts?.ready.then(fit)
}
