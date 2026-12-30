// You removed this device on another of yours, and Friday erased all it had here (src/friday/server/erasing.py). What this
// browser keeps beside it goes too: what you were writing, how the page was arranged, and the answers the service worker
// has for when Friday is away (sw.ts).
const ANSWERS = "friday-data"

export async function forgetAll(): Promise<void> {
  try {
    localStorage.clear()
    sessionStorage.clear()
  } catch {
    // storage blocked: nothing kept
  }
  await globalThis.caches?.delete(ANSWERS).catch(() => undefined)
}
