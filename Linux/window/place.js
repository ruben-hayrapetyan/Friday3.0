// Where Friday's window opens, and how big: where you left it, always whole on a screen that's there.

const FIRST = { width: 1280, height: 840 }
const TITLE_BAR = 40 // the desktop draws it around the window, outside these sizes

/** The window's place from what was `kept` ({x, y, width, height}) and each screen's part apps may use; no x and y:
 * the middle of the screen it's opened on (`here`). */
export function placeOf(kept, screens, here) {
  const { x, y, width, height } = kept ?? {}
  if (!(width >= 360 && height >= 300)) return fit(FIRST, here)
  const on = screens.find((s) => x < s.x + s.width - 80 && x + width > s.x + 80 && y >= s.y - 10 && y < s.y + s.height - 80)
  if (!on || !Number.isFinite(x) || !Number.isFinite(y)) return fit({ width, height }, here)
  const size = fit({ width, height }, on)
  return size.width === width && size.height === height ? { x, y, ...size } : size
}

function fit({ width, height }, screen) {
  return { width: Math.min(width, screen.width), height: Math.min(height, screen.height - TITLE_BAR) }
}
