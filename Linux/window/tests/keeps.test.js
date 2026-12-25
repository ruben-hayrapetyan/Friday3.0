// How Friday's window looks, kept when Friday moves to another port (keeps.js, preload.cjs, main.js): the Mac app's
// WindowKeeps (Mac/Sources/WindowKeeps.swift), on Linux.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { test } from "node:test"
import vm from "node:vm"
import { heard, MINE, putBack } from "../keeps.js"
import { opened, until } from "./desktop.js"

const REPO = join(import.meta.dirname, "../../..")
const LOOK = { "friday-look-v8": '{"glow":"Dusk"}', "friday-drawer-width": "420", "friday-split-todo": "0.4" }

test("a copy goes back at another port, and only there", () => {
  const copy = heard({ window: LOOK }, 8765)
  assert.deepEqual(putBack(copy, 8766), LOOK)
  assert.equal(putBack(copy, 8765), null, "the page has it already")
  assert.equal(putBack(undefined, 8766), null, "nothing kept yet")
  assert.equal(putBack(heard({ window: {} }, 8765), 8766), null)
})

test("only how the window looks is copied: never a key, a half-done Setup or anything too big", () => {
  const said = { ...LOOK, "friday-setup": "half", token: "secret", "friday-ui": 5, "friday-drawer-view": "x".repeat(30_000) }
  assert.deepEqual(heard({ window: said }, 8765).kept, LOOK)
  for (const other of [{ quit: true }, { window: null }, { window: "look" }, { window: [1] }]) assert.equal(heard(other, 8765), null)
})

test("a file changed by hand puts nothing odd back", () => {
  for (const copy of [5, "x", {}, { port: 8765 }, { port: 8765, kept: "look" }, { port: 8765, kept: { token: "x" } }]) assert.equal(putBack(copy, 8766), null)
})

test("the page, the Mac app and this window know the same names", () => {
  const page = readFileSync(join(REPO, "web/src/lib/windowKeeps.ts"), "utf8")
  const mac = readFileSync(join(REPO, "Mac/Sources/WindowKeeps.swift"), "utf8")
  assert.ok(page.includes(`const MINE = /${MINE.source}/`), "web/src/lib/windowKeeps.ts")
  assert.ok(mac.includes(`/${MINE.source}/`), "Mac/Sources/WindowKeeps.swift")
})

/** preload.cjs run for a page at `address`, whose storage holds `there`; what main.js answers it. */
function preloaded(address, there, answer) {
  const store = new Map(Object.entries(there))
  const localStorage = new Proxy({ getItem: (n) => store.get(n) ?? null, setItem: (n, v) => void store.set(n, v), removeItem: (n) => void store.delete(n) }, {
    ownKeys: () => [...store.keys()],
    getOwnPropertyDescriptor: () => ({ enumerable: true, configurable: true }),
  })
  const asked = []
  const electron = { contextBridge: { exposeInMainWorld() {} }, ipcRenderer: { send() {}, invoke() {}, sendSync: (what) => (asked.push(what), answer()) } }
  const code = readFileSync(join(REPO, "Linux/window/preload.cjs"), "utf8")
  vm.runInNewContext(code, { require: () => electron, location: new URL(address), localStorage, RegExp, Object })
  return { asked, there: Object.fromEntries(store) }
}

test("the page starts with the window as it was, whatever this port kept from before", () => {
  const before = { "friday-look-v8": "old", "friday-split-plan": "0.9", "friday-setup": "half" }
  const { there } = preloaded("http://127.0.0.1:8766/#/todo", before, () => ({ kept: LOOK, mine: MINE.source }))
  assert.deepEqual(there, { ...LOOK, "friday-setup": "half" })
})

test("nothing to put back leaves the page as it is, and the starting page never asks", () => {
  assert.deepEqual(preloaded("http://127.0.0.1:8765/", LOOK, () => null).there, LOOK)
  assert.deepEqual(preloaded("file:///opt/friday/window/starting.html", {}, () => assert.fail("asked")).asked, [])
  const broken = preloaded("http://127.0.0.1:8765/", LOOK, () => { throw new Error("gone") })
  assert.deepEqual(broken.there, LOOK, "a window that can't say is no reason for no page")
})

test("told by the page, kept across starts, and given to the page at the next port", async (t) => {
  const w = await opened(t)
  await until("Friday's page", () => w.did.loads.at(-1)?.startsWith("http"))
  const page = w.did.loads.at(-1)
  const said = (what, body, url = page) => {
    const event = { senderFrame: { url } }
    w.electron.ipcMain.emit(what, event, body)
    return event.returnValue
  }
  said("friday", { window: LOOK })
  assert.equal(said("friday:window"), null, "at the port it's from")
  const file = join(process.env.XDG_CONFIG_HOME, "friday-window/friday-window.json")
  assert.deepEqual(JSON.parse(readFileSync(file, "utf8")).look, { port: Number(process.env.FRIDAY_PORT), kept: LOOK })
  process.env.FRIDAY_PORT = "8899"
  assert.deepEqual(said("friday:window", undefined, "http://127.0.0.1:8899/"), { kept: LOOK, mine: MINE.source })
  assert.equal(said("friday:window", undefined, "https://example.com/"), null, "Friday's page only")
})
