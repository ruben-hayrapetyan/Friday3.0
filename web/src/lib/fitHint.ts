// A text box at least as wide as its hint, measured as the page draws it (6 Dec: on debian's Chrome three hints were
// cut off by 3 to 11px: the due box's "fri 5pm, tomorrow, oct 30, in 3 days…", "New kind, e.g. Lab report" and "New
// pace, e.g. Exam week"; a Linux test user's browser would cut them too). The boxes are in the system's own font
// (system-ui), which Linux draws wider than a Mac. The hint is measured in a hidden line of the page with the box's
// font, so the page's own font choice and shaping measure it (7 Dec: a canvas, the first fix, didn't pick the same
// font on Linux and measured it short). Measured again once the page's own fonts have loaded. Use it as the box's ref.

const FONT = ["fontStyle", "fontWeight", "fontSize", "fontFamily", "fontStretch", "letterSpacing", "wordSpacing",
  "fontFeatureSettings", "fontVariationSettings", "textTransform"] as const // prettier-ignore

/** How wide the box must be for its whole hint: as wide as it is, and as much wider as its hint doesn't fit in the room
 * inside its padding, and 2px to spare; 0 when the hint fits, or there's nothing to measure (no hint, not drawn yet,
 * a test page that draws nothing). The room is the box's own, as drawn (7 Dec: a box 200px wide had 182px inside its
 * border in Chrome, not the 198 its border alone leaves: a width summed from its parts came out short). */
export function hintWidth(box: HTMLInputElement): number {
  if (!box.placeholder || !box.isConnected || !box.offsetWidth) return 0
  const css = getComputedStyle(box)
  const line = document.createElement("span")
  line.textContent = box.placeholder
  for (const k of FONT) line.style[k] = css[k]
  Object.assign(line.style, { position: "absolute", visibility: "hidden", whiteSpace: "pre", left: "-10000px", top: "0" })
  document.body.appendChild(line)
  const text = line.getBoundingClientRect().width
  line.remove()
  const room = box.clientWidth - (parseFloat(css.paddingLeft) || 0) - (parseFloat(css.paddingRight) || 0)
  return text && text > room ? Math.ceil(box.offsetWidth + text - room) + 2 : 0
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
