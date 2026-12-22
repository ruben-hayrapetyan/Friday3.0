// The keys from any app on Linux: kept as the Mac keeps them (Mac/Sources/Shortcuts.swift), said to Linux.
import assert from "node:assert/strict"
import { test } from "node:test"
import { acceleratorOf, take, wanted } from "../keys.js"

test("a kept key as Linux registers it: cmd is the Super key", () => {
  assert.equal(acceleratorOf("ctrl+alt+cmd+KeyF"), "Control+Alt+Super+F")
  assert.equal(acceleratorOf("ctrl+Space"), "Control+Space")
  assert.equal(acceleratorOf("shift+cmd+Digit3"), "Shift+Super+3")
  assert.equal(acceleratorOf("ctrl+BracketLeft"), "Control+[")
  assert.equal(acceleratorOf("ctrl+ArrowUp"), "Control+Up")
  assert.equal(acceleratorOf("ctrl+alt+F12"), "Control+Alt+F12")
  assert.equal(acceleratorOf("ctrl+Numpad4"), "Control+num4")
})

test("not a key", () => {
  for (const no of ["ctrl+Nope", "", "hyper+KeyF", "KeyF", "shift+KeyF", "alt+KeyF", null, undefined, "ctrl+", "ctrl+constructor"]) {
    assert.equal(acceleratorOf(no), null, String(no))
  }
})

const kept = { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} }

test("which are wanted: none while they're switched off", () => {
  assert.deepEqual(wanted(kept), { open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA" })
  assert.deepEqual(wanted({ ...kept, anywhere: false }), {})
  assert.deepEqual(wanted(undefined), {})
})

test("each registered; what wasn't, and why", () => {
  const got = []
  const refused = take(wanted(kept), (action, key) => (got.push([action, key]), action !== "new_event"))
  assert.deepEqual(got.map((g) => g[0]), ["ask_claude", "new_event", "open"])
  assert.deepEqual(refused, { new_event: { key: "ctrl+alt+cmd+KeyN", why: "this desktop or another app uses it" } })
  assert.deepEqual(take({ open: "ctrl+Nope" }, () => true), { open: { key: "ctrl+Nope", why: "it doesn't work from any app" } })
})

test("one that throws is refused, and the rest are still taken", () => {
  const refused = take(wanted(kept), (action) => {
    if (action === "ask_claude") throw new TypeError("conversion failure")
    return true
  })
  assert.deepEqual(Object.keys(refused), ["ask_claude"])
})
