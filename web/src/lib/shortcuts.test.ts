// Friday's shortcuts, as kept and as pressed (21 Dec, approved: UI/shortcuts/index.html).
import { describe, expect, it } from "vitest"
import { ANYWHERE, actionOf, asInApp, caps, clash, FIXED, IN_APP, keymap, ONLY_MODIFIERS, placed, pressed, said, stays } from "./shortcuts"

describe("the in-app keys", () => {
  it("are Friday's until you change one", () => {
    const map = keymap(undefined)
    expect(map.quickAdd).toBe("n")
    expect(map.palette).toBe("cmd+k")
    expect(map.three).toBe("3")
    expect(keymap({ quickAdd: "q" }).quickAdd).toBe("q")
    expect(keymap({ quickAdd: "q" }).shove).toBe("s")
    expect(new Set(IN_APP.map((k) => k.key)).size).toBe(IN_APP.length) // each its own
  })

  it("are read as typed, ⌘ or Ctrl the same", () => {
    expect(pressed({ key: "N" })).toBe("n")
    expect(pressed({ key: " " })).toBe("space")
    expect(pressed({ key: "k", metaKey: true })).toBe("cmd+k")
    expect(pressed({ key: "k", ctrlKey: true })).toBe("cmd+k")
    expect(pressed({ key: "x", altKey: true, metaKey: true })).toBe("alt+cmd+x")
    expect(actionOf(keymap({ quickAdd: "q" }), "q")).toBe("quickAdd")
    expect(actionOf(keymap({ quickAdd: "q" }), "n")).toBeNull() // moved: no longer N
  })

  it("say which other one a key is already", () => {
    const map = keymap(undefined)
    expect(clash(map, "three", "w")).toBe("week")
    expect(clash(map, "three", "3")).toBeNull() // its own
    expect(clash(map, "three", "y")).toBeNull()
  })
})

describe("an in-app press as the keyboard has it (22 Dec)", () => {
  it("with ⌥ is the key, not the character it types on a Mac", () => {
    expect(pressed({ key: "ß", altKey: true, keyCode: 83 })).toBe("alt+s") // "⌥SS" on its row before
    expect(pressed({ key: "Dead", altKey: true, keyCode: 69 })).toBe("alt+e")
    expect(pressed({ key: "¡", altKey: true, metaKey: true, keyCode: 49 })).toBe("alt+cmd+1")
    expect(pressed({ key: "ArrowUp", altKey: true, keyCode: 38 })).toBe("alt+arrowup")
  })

  it("+ is a key like the others, though + joins them", () => {
    expect(pressed({ key: "+", metaKey: true })).toBe("cmd+plus")
    expect(caps("cmd+plus")).toEqual(["⌘", "+"])
  })
})

// 24 Dec, the audit: on a German keyboard AltGr+8 types "[", and the shortcut was saved as "altgraph" the moment AltGr
// went down (Linux's browsers name it so)
describe("a key that only modifies", () => {
  it("is no shortcut yet: AltGr waits for its character, as ⇧ does", () => {
    for (const key of ["Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock", "NumLock", "ScrollLock", "Fn"]) expect(ONLY_MODIFIERS.has(key), key).toBe(true)
    expect(ONLY_MODIFIERS.has("[")).toBe(false)
    expect(pressed({ key: "[", code: "Digit8" })).toBe("[")
  })
})

describe("the keys that stay as they are (22 Dec)", () => {
  it("can't be another's: the page would do theirs, whatever the row said", () => {
    expect(stays("day", "enter")).toBe("Open the selected block's to-do")
    expect(stays("shove", "cmd+f")).toBe("Search everything, as on a Mac")
    expect(stays("pace", "arrowup")).toBe("Move the selected block by 15 minutes")
    expect(stays("undo", "alt+cmd+3")).toBe("Show or hide a hidden calendar")
    expect(stays("shove", "x")).toBeNull()
  })

  it("the Inbox's 1–4, J and K only for what works there too", () => {
    expect(stays("inboxAccept", "1")).toBe("Answer how much of a task you did, in the Inbox")
    expect(stays("quickAdd", "j")).toBe("The next or previous message in the Inbox")
    expect(stays("day", "1")).toBeNull() // the calendar's own keys: the Inbox isn't open
    expect(stays("three", "3")).toBeNull()
  })

  it("none is one of Friday's own keys to begin with", () => {
    for (const k of IN_APP) expect(stays(k.action, k.key), k.label).toBeNull()
    expect(FIXED.every((f) => f.keys.length > 0)).toBe(true)
  })
})

describe("the keys from any app", () => {
  it("are kept by their place on the keyboard, with every modifier", () => {
    expect(placed({ code: "KeyF", key: "ƒ", ctrlKey: true, altKey: true, metaKey: true })).toBe("ctrl+alt+cmd+KeyF")
    expect(placed({ code: "Space", key: " ", ctrlKey: true })).toBe("ctrl+Space")
    expect(placed({ code: "Digit3", key: "#", shiftKey: true, metaKey: true })).toBe("shift+cmd+Digit3")
    expect(ANYWHERE.map((a) => a.key)).toEqual(["ctrl+alt+cmd+KeyF", "ctrl+alt+cmd+KeyN", "ctrl+alt+cmd+KeyA"])
  })
})

describe("caps", () => {
  it("as the Mac writes them", () => {
    expect(caps("ctrl+alt+cmd+KeyF")).toEqual(["⌃", "⌥", "⌘", "F"])
    expect(caps("ctrl+Space")).toEqual(["⌃", "Space"])
    expect(caps("cmd+k")).toEqual(["⌘", "K"])
    expect(caps("space")).toEqual(["Space"])
    expect(caps("[")).toEqual(["["])
    expect(caps("shift+cmd+Digit3")).toEqual(["⇧", "⌘", "3"])
    expect(caps("arrowup")).toEqual(["↑"])
    expect(said("cmd+k")).toBe("⌘K") // in a sentence
    expect(said("t")).toBe("T")
  })
})

// 24 Dec, the user's answer: in the Mac app ⌥⌘1 to 6 were both the Go menu's pages and the plan's calendars. The
// calendars keep them; the pages are ⌃⌘1 to 6, which the page around them must not read as ⌘1.
describe("⌃ and ⌘ held together", () => {
  it("is neither's own: ⌃⌘1 isn't ⌘1, nor ⌃⌥⌘1 a calendar's ⌥⌘1", () => {
    expect(pressed({ key: "1", ctrlKey: true, metaKey: true })).toBe("ctrl+cmd+1")
    expect(pressed({ key: "¡", ctrlKey: true, altKey: true, metaKey: true, keyCode: 49 })).toBe("ctrl+alt+cmd+1")
    expect(actionOf(keymap({ day: "cmd+1" }), pressed({ key: "1", ctrlKey: true, metaKey: true }))).toBeNull()
    expect(actionOf(keymap({ day: "cmd+1" }), pressed({ key: "1", metaKey: true }))).toBe("day")
    expect(said("ctrl+cmd+1")).toBe("⌃⌘1")
  })

  it("with 1 to 6 opens the Mac app's pages: listed, and nobody else's, from any app or in Friday", () => {
    const pages = "Plan, To-do, Projects, Inbox, Insights, Rules"
    expect(FIXED.find((f) => f.label === pages)?.keys).toEqual(["⌃", "⌘", "1–6"])
    for (const n of ["1", "2", "3", "4", "5", "6"]) {
      expect(stays("shove", `ctrl+cmd+${n}`)).toBe(pages)
      expect(asInApp(`ctrl+cmd+Digit${n}`)).toBe(`ctrl+cmd+${n}`)
      expect(stays("palette", `alt+cmd+${n}`)).toBe("Show or hide a hidden calendar")
    }
    expect(stays("shove", "ctrl+cmd+7")).toBeNull()
  })
})

describe("one from any app, as the same press is in Friday (22 Dec: the two were never compared)", () => {
  it("on a Mac: with ⌘ or ⌥, and ⌃ beside ⌘; never with ⌃ alone or ⇧, which Friday's own don't tell apart", () => {
    expect(asInApp("cmd+KeyK")).toBe("cmd+k")
    expect(asInApp("alt+cmd+Digit1")).toBe("alt+cmd+1")
    expect(asInApp("alt+cmd+Space")).toBe("alt+cmd+space")
    expect(asInApp("cmd+BracketLeft")).toBe("cmd+[")
    expect(asInApp("cmd+ArrowUp")).toBe("cmd+arrowup")
    expect(asInApp("ctrl+alt+cmd+KeyF")).toBe("ctrl+alt+cmd+f") // told from ⌥⌘F since ⌃⌘1–6 are the pages' (24 Dec)
    for (const key of ["ctrl+KeyK", "ctrl+alt+KeyK", "shift+cmd+KeyK", "ctrl+shift+cmd+KeyK", "cmd+F5"]) expect(asInApp(key), key).toBeNull()
  })

  it("on Linux: with Ctrl or Alt, never with Super", () => {
    expect(asInApp("ctrl+KeyK", true)).toBe("cmd+k")
    expect(asInApp("ctrl+alt+Digit1", true)).toBe("alt+cmd+1") // Ctrl+Alt+1, a hidden calendar's
    for (const key of ["ctrl+alt+cmd+KeyF", "cmd+KeyK", "ctrl+shift+KeyK"]) expect(asInApp(key, true), key).toBeNull()
  })

  it("the Go menu's are the Mac app's alone: nothing holds them on Linux, whose menus have none", () => {
    expect(stays("undo", "ctrl+cmd+1", false)).toMatch(/^Plan, To-do/)
    expect(stays("undo", "ctrl+cmd+1", true)).toBeNull()
    expect(stays("undo", "alt+cmd+1", true)).toMatch(/hidden calendar/)
  })

  it("every one of Friday's own is free of every in-app key", () => {
    const mine = [...IN_APP.map((k) => k.key), ...FIXED.flatMap((f) => f.holds)]
    expect(ANYWHERE.filter((a) => mine.includes(asInApp(a.key) ?? ""))).toEqual([])
  })
})
