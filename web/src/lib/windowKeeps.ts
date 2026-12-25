// What this window keeps for itself: its glow, its Now bar, the drawer's width, where its splits sit. The browser keeps
// them at Friday's address, so in Friday's own window, moved to another port, they were gone (24 Dec, the user's answer:
// keep a copy). Each is written here, and told to the window, which puts them back at the new address before the page
// starts (Mac/Sources/WindowKeeps.swift and Linux/window/keeps.js, which know the same names).

const MINE = /^friday-(look-v8|drawer-width|drawer-view|ui|split-.+)$/

type App = { webkit?: { messageHandlers?: { friday?: { postMessage: (m: unknown) => void } } } }

/** Keep one of them for this window; null puts it back to where it starts. */
export function keep(name: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(name)
    else localStorage.setItem(name, value)
  } catch {
    return // private mode: it lasts this visit
  }
  tellWindow()
}

/** All of them, to Friday's own window: as one changes, and as it opens. */
export function tellWindow(): void {
  const app = (window as unknown as App).webkit?.messageHandlers?.friday
  if (!app) return
  try {
    const names = Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i)).filter((n): n is string => !!n && MINE.test(n))
    app.postMessage({ window: Object.fromEntries(names.map((n) => [n, localStorage.getItem(n) ?? ""])) })
  } catch {
    // storage blocked: nothing kept, nothing to tell
  }
}
