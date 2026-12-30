// The same words in Friday's iPhone app (26 Dec: Settings "Behind the eye"): it's your Mac's, so it says "your Mac", and
// holds only what the phone may do there.
import { afterEach, describe, expect, it, vi } from "vitest"

const inTheApp = async (app = true) => {
  vi.resetModules()
  vi.doMock("@/api/wire", async (original) => ({ ...(await original<object>()), IN_THE_APP: app }))
  return import("./host")
}
afterEach(() => vi.unstubAllGlobals())

describe("Friday's pages in its iPhone app", () => {
  it.each([
    ["Your data stays on this Mac.", "Your data stays on your Mac."],
    ["Your Mac must be awake", "Your Mac must be awake"],
    ["The Mac doesn't let you", "The Mac doesn't let you"],
  ])("%s → %s", async (mac, app) => {
    const { computerWords } = await inTheApp()
    for (const keysLikeLinux of [true, false]) expect(computerWords(mac, keysLikeLinux)).toBe(app)
  })

  it("leaves what connects your Mac, and what's that computer's own, there", async () => {
    const { AI_HERE, isHere } = await inTheApp()
    expect(AI_HERE).toBe(false)
    for (const there of ["integrations", "devices", "phone", "tokens", "shortcuts", "updates", "advanced"]) expect(isHere(there), there).toBe(false)
    for (const here of ["appearance", "calendars", "schedule", "breaks", "repeating"]) expect(isHere(here), here).toBe(true)
  })
})

describe("what a sentence says to do", () => {
  it.each([
    [true, false, "Tap"], // the app
    [false, true, "Tap"], // a phone's browser
    [false, false, "Click"],
  ])("in the app %s, by finger %s: %s", async (app, finger, word) => {
    vi.stubGlobal("matchMedia", (asked: string) => ({ matches: finger && asked === "(pointer: coarse)" }))
    expect((await inTheApp(app)).PRESS).toBe(word)
  })
})
