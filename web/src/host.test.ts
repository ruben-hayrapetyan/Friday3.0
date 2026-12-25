// Friday for Linux's words (host.ts, H251): keys as a Linux keyboard has them, "this computer" for "this
// Mac", and on a Mac every word exactly as before.
import { describe, expect, it } from "vitest"
import { computerWords, keyWords, leftOut, MAC_ONLY, thisComputer } from "./host"

describe("keys on Linux", () => {
  it.each([
    ["Search (⌘K)", "Search (Ctrl+K)"],
    ["⌥⌘3", "Ctrl+Alt+3"],
    ["Hidden ones come back under Show (⌥⌘1–9).", "Hidden ones come back under Show (Ctrl+Alt+1–9)."],
    ["⌘↩ saves · Esc closes", "Ctrl+Enter saves · Esc closes"],
    ["⌘-click or Shift-click", "Ctrl-click or Shift-click"],
    ["Moved 2 to-dos to Short term. ⌘Z undoes it", "Moved 2 to-dos to Short term. Ctrl+Z undoes it"],
    ["(⌘A), paste (⌘V) and press Save (⌘S).", "(Ctrl+A), paste (Ctrl+V) and press Save (Ctrl+S)."],
    ["⌃Space", "Ctrl+Space"],
    ["No keys here", "No keys here"],
  ])("%s → %s", (mac, linux) => {
    expect(keyWords(mac, true)).toBe(linux)
    expect(keyWords(mac, false)).toBe(mac)
  })
})

describe("the computer on Linux", () => {
  it.each([
    ["Your data stays on this Mac.", "Your data stays on this computer."],
    ["This Mac isn't on Tailscale.", "This computer isn't on Tailscale."],
    ["Your Mac must be awake", "Your computer must be awake"],
    ["On this Mac", "On this computer"],
    ["add it to your Mac's Calendar instead", "add it to your Google Calendar instead"],
    ["Friday's Mac app reads it", "Friday's Mac app reads it"],
    ["The Mac doesn't let you", "This computer doesn't let you"],
    ["add it to the Mac", "add it to this computer"],
    ["once the Mac app runs", "once the Mac app runs"],
    ["Macintosh, this Machine", "Macintosh, this Machine"],
  ])("%s → %s", (mac, linux) => {
    expect(computerWords(mac, true)).toBe(linux)
    expect(computerWords(mac, false)).toBe(mac)
  })

  it("names it", () => {
    expect(thisComputer(true)).toBe("this computer")
    expect(thisComputer(false)).toBe("this Mac")
  })

  it("leaves out only what the Mac app connects", () => {
    expect([...MAC_ONLY].sort()).toEqual(["mac-calendars", "mac-plan", "reminders", "things"])
    for (const id of MAC_ONLY) {
      expect(leftOut(id, true, false)).toBe(true)
      expect(leftOut(id, true, true)).toBe(id !== "mac-calendars") // the desktop's own calendars, where it has them
      expect(leftOut(id, false, false)).toBe(false)
    }
    expect(leftOut("google", true, false)).toBe(false)
  })
})
