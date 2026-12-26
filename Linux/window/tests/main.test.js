// main.js itself, run beside a stand-in for Electron (desktop.js): what it does with Friday's answers, links, Quit, the
// startup file and downloads.
import assert from "node:assert/strict"
import { EventEmitter } from "node:events"
import { writeFileSync } from "node:fs"
import { test } from "node:test"
import { opened, until, wait } from "./desktop.js"

const TIMING = { ready: true, timer: { item_id: 4, title: "Essay", elapsed_s: 1800 }, alongside: [] }
const ESSAY = { item: { title: "Essay", amount: "estimate", done_min: 30, remaining_min: 60 } }

// ---- the top bar while Friday is busy

test("a Friday that's only busy keeps what the top bar shows; one that has gone is said", async (t) => {
  // 24 Dec, the audit: a look that wasn't answered in five seconds said "Friday isn't running", with Pause and Done gone
  const waiting = [{ key: "suggestion:9", title: "Lab report" }]
  const w = await opened(t, { args: ["--hidden"], answers: { status: TIMING, item: ESSAY, notifications: { inbox: true, clock: "12h", events: [], waiting } } })
  const timing = ["Essay · 30m", "Pause", "Done", "Inbox", "Open Friday", "New to-do…", "Quit Friday"]
  await until("the menu", () => w.menu().length)
  assert.deepEqual(w.menu(), timing)
  const ring = w.did.icon
  for (const late of ["status", "item", "notifications"]) {
    const { [late]: said } = w.friday.answers
    w.friday.answers[late] = undefined
    await w.look()
    assert.deepEqual(w.menu(), timing, `${late} late`)
    assert.equal(w.did.icon, ring, `the ring, ${late} late`)
    w.friday.answers[late] = said
  }
  w.friday.answers.status = undefined
  w.later(70_000)
  await w.look()
  assert.deepEqual(w.menu()[0], "Friday isn't running", "a minute without a word")
  w.friday.answers.status = TIMING
  await w.look()
  assert.deepEqual(w.menu(), timing, "and back")
  w.friday.stop()
  await w.look()
  assert.deepEqual(w.menu(), ["Friday isn't running", "Open Friday", "New to-do…", "Quit Friday"], "nothing there: said at once")
})

test("several timed at once: each is paused or done by itself, and the menu goes on with the rest", async (t) => {
  const alongside = [{ item_id: 9, title: "Wash & fold", elapsed_s: 1482 }]
  const w = await opened(t, { args: ["--hidden"], answers: { status: { ...TIMING, alongside }, item: ESSAY } })
  await until("the menu", () => w.menu().length)
  assert.deepEqual(w.menu(), ["Essay · 30m", "Pause", "Done", "Wash && fold · 24m", "Pause", "Done", "Open Friday", "New to-do…", "Quit Friday"])
  w.friday.answers.status = TIMING
  w.press("Done", 1)
  await until("it's sent", () => w.friday.sent.some(([c]) => c === "stop"))
  assert.deepEqual(w.friday.sent.filter(([c]) => c === "stop").map(([, how]) => how), [{ id: 9, done: true }])
  await until("the other alone", () => w.menu().length === 6)
  assert.deepEqual(w.menu().slice(0, 3), ["Essay · 30m", "Pause", "Done"])
})

test("what's next stays while only that answer is late", async (t) => {
  const next = { title: "Dinner", start: "2099-01-01T18:00" }
  const w = await opened(t, { args: ["--hidden"], answers: { now: { current: null, next } } })
  await until("the menu", () => w.menu().length)
  assert.equal(w.menu()[0], "Next: Dinner · Jan 1, 6pm")
  w.friday.answers.now = undefined
  await w.look()
  assert.equal(w.menu()[0], "Next: Dinner · Jan 1, 6pm")
  w.friday.answers.now = { current: null, next: null }
  await w.look()
  assert.equal(w.menu()[0], "Nothing planned next")
})

// ---- Quit while Friday is still starting

const SLOW = 'sleep 1; systemctl --user restart friday.service; sleep 1; systemctl --user restart friday.service'

test("Quit while a new version is still starting: nothing starts it again", async (t) => {
  // 24 Dec, the audit: friday-open went on waiting after the window had gone, and started Friday again, up to twice
  const w = await opened(t, { answers: { status: { ready: false } }, serve: SLOW })
  await until("it's being started", () => w.ran().includes("friday-open --serve"))
  w.bar("Friday", "Quit Friday")
  await until("quit", () => w.did.ended === "quit")
  await wait(2500)
  assert.deepEqual(w.ran().filter((ran) => ran.startsWith("systemctl")), ["systemctl --user stop friday.service"])
  assert.ok(!w.did.loads.some((url) => url.includes("why=")), "nor is it said that it didn't start")
})

test("Quit before Friday has said whether it's there: it isn't started after", async (t) => {
  const w = await opened(t, { answers: { status: undefined }, serve: SLOW })
  await until("it's asked", () => w.friday.asked.includes("status"))
  w.bar("Friday", "Quit Friday")
  await until("quit", () => w.did.ended === "quit")
  await wait(2500)
  assert.deepEqual(w.ran().filter((ran) => !ran.startsWith("busctl")), ["systemctl --user stop friday.service"])
})

// ---- a to-do from a link

const DUE = "friday://add?text=due%20fri"

test("a to-do from a link Friday refuses comes back in the add box, with why", async (t) => {
  // 24 Dec, the audit: a notification said Friday didn't answer, and the words went with it
  const w = await opened(t, { args: [DUE], commands: { add: { status: 422, said: { field: "title", message: "give it a title: what is it?" } } } })
  const [asked] = await until("the page asked", () => w.did.heard.length && w.did.heard)
  assert.deepEqual(asked, { action: "newTodo", argument: "due fri", why: "“due fri” wasn't added. Give it a title: what is it?" })
  assert.ok(w.did.window.shown && w.friday.sent.filter(([c]) => c === "add").length === 1)
  assert.deepEqual(w.did.notifications, [])
})

test("one whose answer is late is added once, without a word", async (t) => {
  let asked = 0
  const w = await opened(t, { args: [DUE], commands: { add: () => (asked++ ? { status: 200, said: { result: {} } } : undefined) } })
  await until("the menu", () => w.menu().length)
  const adds = () => w.friday.sent.filter(([c]) => c === "add")
  await until("asked again", () => adds().length === 2)
  await wait(1500) // and no third
  assert.equal(adds().length, 2)
  assert.ok(adds()[0][2] && adds()[0][2] === adds()[1][2], "the same key: Friday adds it once")
  assert.deepEqual([w.did.notifications.length, w.did.window], [0, null])
})

test("one that came while Friday can't start says why, and pressing that brings the words back", async (t) => {
  const w = await opened(t, { args: [DUE], answers: { status: { ready: false } }, serve: 'echo "The disk is full." >&2; exit 1' })
  const [said] = await until("said", () => w.did.notifications.length && w.did.notifications)
  assert.equal(said.body, "“due fri” wasn't added. The disk is full.")
  w.friday.answers.status = { ready: true }
  said.emit("click")
  const [asked] = await until("the page asked", () => w.did.heard.length && w.did.heard)
  assert.deepEqual([asked.action, asked.argument, asked.why], ["newTodo", "due fri", said.body])
})

// ---- opening at login

test("switched off in the desktop's own startup settings, Settings says so", async (t) => {
  // 24 Dec, the audit: GNOME's Startup Applications leaves Hidden alone and writes a line of its own
  const w = await opened(t, { args: ["--hidden"] })
  await until("on from its first opening", () => w.exists(w.login))
  const says = async (...lines) => (writeFileSync(w.login, ["[Desktop Entry]", "Type=Application", "Name=Friday", ...lines, ""].join("\n")), (await w.here()).login)
  assert.equal(await says(), true)
  for (const off of ["X-GNOME-Autostart-enabled=false", "X-GNOME-Autostart-enabled = false", "X-MATE-Autostart-enabled=false", "Hidden=true", "Hidden = true"]) assert.equal(await says(off), false, off)
  for (const on of ["X-GNOME-Autostart-enabled=true", "Hidden=false", "X-GNOME-Autostart-Delay=5"]) assert.equal(await says(on), true, on)
})

// ---- the backup's download

/** A download as Electron tells of one. */
function coming() {
  const item = Object.assign(new EventEmitter(), { setSaveDialogOptions: (asked) => (item.asked = asked), getFilename: () => "friday-backup.db", canceled: 0 })
  item.cancel = () => (item.canceled++, item.emit("done", {}, "cancelled"))
  return item
}

test("a backup that couldn't be saved is said, once, and no part of it stays", async (t) => {
  // 24 Dec, the audit: with the disk full or the drive taken out nothing was said, on the Mac it is since 23 Dec
  const w = await opened(t, { args: ["--hidden"] })
  await until("the menu", () => w.menu().length)
  const broken = coming()
  w.download(broken)
  assert.equal(broken.asked.defaultPath, "/home/ana/downloads/friday-backup.db")
  broken.emit("updated", {}, "progressing")
  assert.equal(w.did.dialogs.length, 0)
  broken.emit("updated", {}, "interrupted") // it could go on, so it isn't "done": a full disk, a drive gone
  broken.emit("updated", {}, "interrupted")
  assert.equal(w.did.dialogs.length, 1)
  assert.equal(w.did.dialogs[0].message, "The backup wasn't saved")
  assert.match(w.did.dialogs[0].detail, /disk.*Download again/)
  assert.equal(broken.canceled, 1)
  const refused = coming()
  w.download(refused)
  refused.emit("done", {}, "interrupted")
  assert.equal(w.did.dialogs.length, 2)
  for (const fine of ["completed", "cancelled"]) {
    const item = coming()
    w.download(item)
    item.emit("done", {}, fine)
  }
  assert.equal(w.did.dialogs.length, 2, "one that came whole, or that you stopped, needs no word")
})
