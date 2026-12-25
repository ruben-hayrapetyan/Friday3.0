// The keys kept in step with Settings → Shortcuts, as the Mac's ShortcutKeeper (Mac/Tests/main.swift).
import assert from "node:assert/strict"
import { test } from "node:test"
import { KeyKeeper } from "../keys.js"

function desk({ taken = [] } = {}) {
  const d = {
    kept: { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA" },
    held: new Map(), sent: [], registered: 0, off: false, refuses: false, taken: new Set(taken), did: [],
  }
  d.keeper = new KeyKeeper({
    settings: async () => (d.off ? null : { shortcuts: d.kept }),
    send: async (name, body) => (d.refuses ? false : (d.sent.push([name, body]), true)),
    register: (key, action) => (d.taken.has(key) ? false : (d.registered++, d.held.set(key, action), true)),
    letGo: () => d.held.clear(),
    actions: { open: () => d.did.push("open"), new_event: () => d.did.push("new_event"), ask_claude: () => d.did.push("ask_claude") },
  })
  return d
}
const last = (d) => d.sent.at(-1)?.[1].taken

test("all three taken, each doing its own, and Friday told none was refused", async () => {
  const d = desk()
  await d.keeper.refresh(0)
  assert.deepEqual([...d.held.keys()].sort(), ["Control+Alt+Super+A", "Control+Alt+Super+F", "Control+Alt+Super+N"])
  d.held.get("Control+Alt+Super+N")()
  assert.deepEqual(d.did, ["new_event"])
  assert.deepEqual(d.sent, [["shortcuts_report", { taken: {} }]])
  await d.keeper.refresh(60_000)
  assert.equal(d.registered, 3, "nothing changed: not taken again")
  assert.equal(d.sent.length, 1, "and said once")
})

test("changed in Settings: the old one let go of, the new one taken", async () => {
  const d = desk()
  await d.keeper.refresh(0)
  d.kept = { ...d.kept, open: "ctrl+alt+KeyO" }
  await d.keeper.refresh(1000)
  assert.ok(d.held.has("Control+Alt+O") && !d.held.has("Control+Alt+Super+F"))
  d.kept = { ...d.kept, anywhere: false }
  await d.keeper.refresh(2000)
  assert.equal(d.held.size, 0, "switched off: none held")
})

test("one another app has: said so, tried again each time, and taken once it's free", async () => {
  const d = desk({ taken: ["Control+Alt+Super+F"] })
  await d.keeper.refresh(0)
  assert.deepEqual(last(d), { open: { key: "ctrl+alt+cmd+KeyF", why: "this desktop or another app uses it" } })
  assert.equal(d.held.size, 2)
  // 22 Dec, the review: the two that work were let go of and taken again each minute, and a press just then was lost
  let dropped = 0
  const { clear } = d.held
  d.held.clear = () => (dropped++, clear.call(d.held))
  await d.keeper.refresh(60_000)
  assert.deepEqual([d.registered, dropped], [2, 0], "only the refused one is asked for again")
  d.taken.clear()
  await d.keeper.refresh(120_000)
  assert.deepEqual([d.held.size, d.registered, dropped], [3, 3, 0])
  assert.deepEqual(last(d), {})
})

test("while Settings waits for new keys they're let go of, for a minute at most", async () => {
  const d = desk()
  await d.keeper.refresh(0)
  d.keeper.recording(true, 1000)
  assert.equal(d.held.size, 0)
  await d.keeper.refresh(30_000)
  assert.equal(d.held.size, 0, "a look meanwhile takes nothing")
  await d.keeper.refresh(61_001)
  assert.equal(d.held.size, 3, "a page that went away can't say it's done")
  d.keeper.recording(true, 70_000)
  d.keeper.recording(false, 71_000)
  await d.keeper.refresh(71_001)
  assert.equal(d.held.size, 3)
})

test("Friday not answering: what's held stays; a report that didn't arrive is said again", async () => {
  const d = desk()
  await d.keeper.refresh(0)
  d.off = true
  await d.keeper.refresh(1000)
  assert.equal(d.held.size, 3)
  const e = desk()
  e.refuses = true
  await e.keeper.refresh(0)
  assert.equal(e.sent.length, 0)
  e.refuses = false
  await e.keeper.refresh(1000)
  assert.equal(e.sent.length, 1)
})

test("two looks at once take each key once", async () => {
  const d = desk()
  await Promise.all([d.keeper.refresh(0), d.keeper.refresh(0)])
  assert.equal(d.registered, 3)
})
