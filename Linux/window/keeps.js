// How Friday's window looks and is laid out (its glow, its Now bar, the drawer's width, where its splits sit) is kept
// by the page at Friday's address. When another program has Friday's port, Friday starts at the next one, and the window
// opened there with none of it (24 Dec, the user's answer: keep a copy; Mac/Sources/WindowKeeps.swift is the Mac's). The
// page tells the window each time one changes (web/src/lib/windowKeeps.ts); preload.cjs puts them back.

/** The names the page keeps them under: nothing else it stores is copied, so a key or a half-done Setup never is. */
export const MINE = /^friday-(look-v8|drawer-width|drawer-view|ui|split-.+)$/

const looks = (said) => Object.entries(said).filter(([name, value]) => MINE.test(name) && typeof value === "string" && value.length < 20_000)

/** The page saying all it keeps, at `port`: the copy to keep. Null: not about that. */
export function heard(message, port) {
  const said = message.window
  if (typeof said !== "object" || said === null || Array.isArray(said)) return null
  return { port, kept: Object.fromEntries(looks(said)) }
}

/** What a page at `port` starts with: the window as it was, when the `copy` is from another. */
export function putBack(copy, port) {
  if (typeof copy?.kept !== "object" || copy.kept === null || copy.port === port) return null
  const kept = looks(copy.kept)
  return kept.length ? Object.fromEntries(kept) : null
}
