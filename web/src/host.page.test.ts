// The same words where Friday runs in a page of its own (change 1), which may be a phone's: "this device", whatever
// computer it's on, and only what a page can do. (The whole app is read for them in e2e/in-page.mjs.)
import { describe, expect, it, vi } from "vitest"

vi.mock("@/api/wire", async (original) => ({ ...(await original<object>()), IN_PAGE: true }))
const { AI_HERE, computerWords, isHere, thisComputer } = await import("./host")

describe("Friday in a page", () => {
  it.each([
    ["Your data stays on this Mac.", "Your data stays on this device."],
    ["Your Mac must be awake", "Your device must be awake"],
    ["The Mac doesn't let you", "This device doesn't let you"],
    ["once the Mac app runs", "once the Mac app runs"],
  ])("%s → %s", (mac, page) => {
    for (const keysLikeLinux of [true, false]) expect(computerWords(mac, keysLikeLinux)).toBe(page)
  })

  it("names it alike on every keyboard", () => {
    expect([thisComputer(true), thisComputer(false)]).toEqual(["this device", "this device"])
  })

  it("has no AI, and leaves out what needs a server or another site, and nothing else", () => {
    expect(AI_HERE).toBe(false)
    for (const gone of ["notifications", "phone", "tokens", "updates", "ai", "bring"]) expect(isHere(gone), gone).toBe(false)
    for (const kept of ["devices", "appearance", "calendars", "schedule", "advanced", "wake", "school", "brief"]) expect(isHere(kept), kept).toBe(true)
  })
})
