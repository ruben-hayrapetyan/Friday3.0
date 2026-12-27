// What tests/linux/window.sh runs: the real friday-window beside a Friday that answers what each check says.
import assert from "node:assert/strict"
import { execFileSync, spawn } from "node:child_process"
import { existsSync, mkdirSync, readFileSync, readlinkSync, symlinkSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import path from "node:path"
import { fileURLToPath } from "node:url"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const { WORK, WINDOW, PART } = process.env
const RESULTS = path.join(HERE, "../results")
const wait = (ms) => new Promise((r) => setTimeout(r, ms))
async function until(what, holds, most = 12_000) {
  let last
  for (const end = Date.now() + most; Date.now() < end; await wait(100)) {
    try {
      last = await holds()
      if (last) return last
    } catch (why) {
      last = why
    }
  }
  throw new Error(`${what}: not within ${most / 1000} s (last: ${last instanceof Error ? last.message : JSON.stringify(last)})`)
}

// ---- Friday, answering what the check says
const today = (() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` })()
const friday = {
  up: true,
  slow: 0, // ms before it answers
  refuses: null, // what it says to a command it won't do
  sent: [], // commands, and what the page heard
  heard: [],
  pages: [], // each time the page was loaded: how much had been heard by then
  early: 0, // times it was loaded with Friday not set up
  ready: () => true, // whether it's set up
  answers: {
    status: { host: "linux", server_build: "one", timer: null, decisions: [], ready: true },
    now: { next: { title: "Problem set & reading", start: `${today}T13:00` } },
    notifications: { inbox: true, clock: "12h", events: [], waiting: [{ key: "suggestion:1", title: "Old" }] },
    settings: { shortcuts: { anywhere: true, open: "ctrl+alt+cmd+KeyF", new_event: "ctrl+alt+cmd+KeyN", ask_claude: "ctrl+alt+cmd+KeyA", keys: {} } },
    item: { item: { title: "Essay", amount: "estimate", done_min: 30, remaining_min: 90 } },
  },
}
const PAGE = `<!doctype html><title>Friday</title><div id="root"></div><a id="out" href="https://example.com/x">out</a>
<a id="blank" href="https://example.com/y" target="_blank">blank</a><a id="file" href="file:///etc/passwd">file</a>
<a id="nothing" href="/nothing">nothing</a><a id="here" href="#here">here</a><script>
setTimeout(() => { document.getElementById("root").innerHTML = "<h1>Friday</h1>" }, 700)
addEventListener("friday:host", (e) => fetch("/heard", { method: "POST", body: JSON.stringify(e.detail) }))
</script>`
/** Friday's answer: its notifications without an event's alert whose moment has come (commands/notifying.py). */
function answer(query) {
  const said = friday.answers[query] ?? null
  if (query === "status") return { ...said, ready: friday.ready() }
  if (query === "notifications") return { ...said, events: said.events.filter((e) => Date.parse(e.at) > Date.now()) }
  return said
}
const web = createServer((q, s) => {
  if (!friday.up) return q.socket.destroy()
  let body = ""
  q.on("data", (d) => (body += d)).on("end", () => {
    const { pathname } = new URL(q.url, "http://x")
    s.setHeader("content-type", "application/json")
    if (pathname === "/heard") return friday.heard.push(JSON.parse(body)), s.end("{}")
    if (pathname.startsWith("/api/q/")) return setTimeout(() => s.end(JSON.stringify(answer(pathname.slice(7)))), friday.slow)
    if (pathname.startsWith("/api/c/")) {
      friday.sent.push([pathname.slice(7), JSON.parse(body)])
      if (friday.refuses) s.statusCode = 422
      return s.end(JSON.stringify(friday.refuses ?? { result: {} }))
    }
    if (pathname === "/nothing") return (s.statusCode = 204), s.end() // a link that leaves the page as it is
    s.setHeader("content-type", "text/html")
    friday.pages.push(friday.heard.length)
    if (!friday.ready()) friday.early++
    s.end(PAGE)
  })
})
await new Promise((r) => web.listen(0, "127.0.0.1", r))
const PORT = String(web.address().port)

// ---- its folders, and what it would run on the computer, writing down instead
const HOME = path.join(WORK, "home")
const ROOT = path.join(HOME, ".local/share/friday-app")
const BIN = path.join(WORK, "bin")
const RAN = path.join(WORK, "ran.txt")
const AT_LOGIN = path.join(HOME, ".config/autostart/friday-window.desktop")
for (const d of [BIN, path.join(ROOT, "versions/1"), path.join(HOME, "Downloads")]) mkdirSync(d, { recursive: true })
// its own files, as setup.sh leaves them: Chrome names its program by where that really is
execFileSync("cp", ["-al", WINDOW, path.join(ROOT, "versions/1/window")])
symlinkSync("versions/1", path.join(ROOT, "current"))
writeFileSync(path.join(ROOT, "port"), `${PORT}\n`) // as run.sh leaves it: told by FRIDAY_PORT, the window never read it (22 Dec)
const script = (file, body) => writeFileSync(file, `#!/bin/bash\necho "$(basename "$0") $*" >> ${RAN}\n${body}\n`, { mode: 0o755 })
script(path.join(BIN, "systemctl"), "")
script(path.join(BIN, "xdg-open"), "")
const opener = (body) => script(path.join(ROOT, "friday-open"), body)
opener("exit 0")
writeFileSync(RAN, "")
const ran = () => readFileSync(RAN, "utf8")

// ---- the desktop
const LOG = path.join(WORK, "desktop.jsonl")
writeFileSync(LOG, "")
const wm = spawn("xfwm4", ["--compositor=off"], { stdio: "ignore" })
const desktop = spawn("python3", [path.join(HERE, "desktop.py"), LOG], { stdio: ["pipe", "inherit", "inherit"] })
const lines = () => readFileSync(LOG, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l))
async function ask(command) {
  const before = lines().length
  desktop.stdin.write(`${command}\n`)
  const said = await until(`the desktop's answer to ${command}`, () => lines().slice(before).find((l) => !l.notification && !l.icon && l.came_with === undefined))
  if (said.wrong) throw new Error(said.wrong)
  return said
}
await until("the desktop", () => lines().some((l) => l.ready))

// ---- the window's program
let app = null
let output = ""
const env = { ...process.env, HOME, PATH: `${BIN}:${process.env.PATH}`, XDG_CONFIG_HOME: path.join(HOME, ".config"), FRIDAY_APP_ROOT: ROOT, FRIDAY_UNIT: "friday" }
delete env.FRIDAY_PORT
const DEBUG = Number(process.env.DEBUG_PORT)
function start(...args) {
  const child = spawn(path.join(ROOT, "current/window/friday-window"), [`--remote-debugging-port=${DEBUG}`, ...args], { env, stdio: ["ignore", "pipe", "pipe"] })
  for (const s of [child.stdout, child.stderr]) s.on("data", (d) => (output += d))
  child.ended = new Promise((r) => child.once("exit", (code, signal) => r({ code, signal })))
  return child
}
const pages = async () => (await (await fetch(`http://127.0.0.1:${DEBUG}/json/list`)).json()).filter((p) => p.type === "page")
/** The page, asked as DevTools does. */
async function inPage(expression, method = "Runtime.evaluate", params = { expression, awaitPromise: true, returnByValue: true, userGesture: true }) {
  const [page] = await pages()
  const socket = new WebSocket(page.webSocketDebuggerUrl)
  await new Promise((r, no) => ((socket.onopen = r), (socket.onerror = no)))
  const said = new Promise((r) => (socket.onmessage = (m) => r(JSON.parse(m.data))))
  socket.send(JSON.stringify({ id: 1, method, params }))
  const answer = await Promise.race([said, wait(10_000)])
  socket.close()
  if (!answer) throw new Error(`the page never answered ${expression || method}`)
  const { result } = answer
  return method === "Runtime.evaluate" ? result.result?.value : result
}
const xprop = (...args) => new Promise((r) => { let o = ""; const c = spawn("xprop", args); c.stdout.on("data", (d) => (o += d)); c.on("close", () => r(o)); c.on("error", () => r("")) })
const focused = () => inPage("document.hasFocus()")
/** The windows a person sees, by the window manager's own list (one hidden isn't in it). */
async function seen() {
  const ids = [...(await xprop("-root", "_NET_CLIENT_LIST")).matchAll(/0x[0-9a-f]+/g)].map((m) => m[0])
  return (await Promise.all(ids.map(async (id) => ({ id, is: await xprop("-id", id, "WM_CLASS", "_NET_WM_NAME") })))).filter((w) => /friday/i.test(w.is))
}

/** The app's own processes, whichever version they're of: a window opened by another start isn't `app`. */
const running = () => new Promise((r) => { let o = ""; const c = spawn("pgrep", ["-f", `${ROOT}/(current|versions/[0-9]+)/window/friday-window`]); c.stdout.on("data", (d) => (o += d)); c.on("close", () => r(o.split("\n").filter(Boolean))) })

/** Closed by its X, as a person does: a page closing itself (window.close()) may take the answer to this with it. */
const closeIt = async () => ask(`close ${(await seen())[0].id}`)

// ---- the checks
let failed = 0
/** A check of this part (each part: tests/linux/window.sh), or of every one. */
async function check(part, name, body) {
  if (part !== "every" && part !== PART) return
  if (failed) return console.log(`SKIP ${name} (after a failure)`)
  const began = Date.now()
  try {
    await body()
    console.log(`OK ${name} (${((Date.now() - began) / 1000).toFixed(1)} s)`)
  } catch (why) {
    failed++
    console.log(`FAIL ${name}\n     ${why.stack?.split("\n").slice(0, 4).join("\n     ")}`)
  }
}

await check("every", "opens its own window on Friday's page, sandboxed", async () => {
  const began = Date.now()
  if (PART === "bar") {
    friday.slow = 700 // a computer busy with Friday's first start, until its icon is there
    friday.answers.notifications = { ...friday.answers.notifications, waiting: [] }
  }
  app = start()
  // a program of 200 MB, read from a disk others may be busy on: its time is said below, not judged here
  await until("the page", async () => (await inPage("document.querySelector('h1')?.textContent")) === "Friday", 60_000)
  console.log(`     the page drawn ${((Date.now() - began) / 1000).toFixed(1)} s after opening`)
  const [window] = await until("the window", async () => { const w = await seen(); return w.length && w })
  assert.match(window.is, /WM_CLASS\(STRING\) = "[^"]*", "friday"/i, window.is)
  assert.match(window.is, /_NET_WM_NAME\(UTF8_STRING\) = "Friday"/)
  assert.equal(await inPage("typeof require + typeof process"), "undefinedundefined", "the page reaches nothing of Node's")
  assert.doesNotMatch(output, /no-sandbox|sandbox.*(fail|not)/i)
})

await check("bar", "the icon in the top bar, and what's next in its menu", async () => {
  await until("the icon", () => lines().some((l) => l.icon))
  // Ubuntu's top bar reads it as the icon comes: an empty one was there for good, with no way to quit (22 Dec)
  assert.equal((await until("its menu read", () => lines().find((l) => l.came_with !== undefined))).came_with, 6)
  friday.slow = 0
  await until("the menu", async () => (await ask("menu")).menu.length > 0)
  assert.deepEqual((await ask("menu")).menu, ["Next: Problem set & reading · 1pm (off)", "—", "Open Friday", "New to-do…", "—", "Quit Friday"])
  const { now } = friday.answers
  friday.answers.now = { ...now, current: { title: "Lecture", start: `${today}T10:00`, end: `${today}T11:15` } }
  await until("what's on now", async () => (await ask("menu")).menu[0] === "Now: Lecture · until 11:15am (off)")
  friday.answers.now = now
  await until("what's next again", async () => (await ask("menu")).menu[0].startsWith("Next:"))
})

await check("bar", "timing: the ring fills, the menu says it and has Pause and Done; past the estimate the extra is red", async () => {
  const { pixels: idle } = await ask("icon")
  assert.equal(idle.red, 0)
  friday.answers.status = { ...friday.answers.status, timer: { item_id: 4, elapsed_s: 1800 } }
  await until("the timer's menu", async () => (await ask("menu")).menu[0] === "Essay · 30m (off)")
  assert.deepEqual((await ask("menu")).menu, ["Essay · 30m (off)", "—", "Pause", "Done", "—", "Open Friday", "New to-do…", "—", "Quit Friday"])
  const { pixels: half } = await ask("icon")
  assert.ok(half.solid > idle.solid && half.red === 0, JSON.stringify({ idle, half }))
  friday.answers.status = { ...friday.answers.status, timer: { item_id: 4, elapsed_s: 3 * 3600 } }
  await until("red past the estimate", async () => (await ask("icon")).pixels.red > 0)
  await ask("press Done")
  await until("Done sent", () => friday.sent.some(([c, b]) => c === "stop" && b.done === true))
  await ask("press Pause")
  await until("Pause sent", () => friday.sent.some(([c, b]) => c === "stop" && b.done === undefined))
  friday.answers.status = { ...friday.answers.status, timer: null }
  await until("the menu back to what's next", async () => (await ask("menu")).menu[0].startsWith("Next:"))
})

await check("bar", "Friday only busy: the menu keeps what it said, Pause and Done with it", async () => {
  // 24 Dec, the audit: answered later than the window waits, it was "Friday isn't running", with both gone
  friday.answers.status = { ...friday.answers.status, timer: { item_id: 4, elapsed_s: 1800 } }
  await until("the timer's menu", async () => (await ask("menu")).menu[0] === "Essay · 30m (off)")
  const { menu } = await ask("menu")
  const { pixels } = await ask("icon")
  friday.slow = 6000
  for (let i = 0; i < 12; i++) {
    await wait(1000)
    assert.deepEqual((await ask("menu")).menu, menu)
  }
  assert.deepEqual((await ask("icon")).pixels, pixels)
  friday.slow = 0
  friday.answers.status = { ...friday.answers.status, timer: null }
  await until("the menu back to what's next", async () => (await ask("menu")).menu[0].startsWith("Next:"))
})

await check("bar", "with two timed, each is in the menu by its name and time, with a Pause and a Done of its own", async () => {
  // 23 Dec, the audit: Done stopped whichever was started last, one begun on your phone since the menu was read too.
  // 27 Dec, a user: "you should be able to choose which task to "pause" or check off "done""
  const timing = (id, ...beside) => (friday.answers.status = { ...friday.answers.status, timer: id && { item_id: id, elapsed_s: 1800 }, alongside: beside.map((b) => ({ item_id: b, title: "Reading", elapsed_s: 60 })) })
  const pressed = async (label) => {
    const before = friday.sent.length
    await ask(`press ${label}`)
    return until(`${label} sent`, () => friday.sent[before])
  }
  timing(4, 8)
  await until("the other there too", async () => (await ask("menu")).menu.includes("Reading · 1m (off)"))
  assert.deepEqual((await ask("menu")).menu.slice(0, 8), ["Essay · 30m (off)", "Pause", "Done", "—", "Reading · 1m (off)", "Pause", "Done", "—"])
  assert.deepEqual(await pressed("Done"), ["stop", { id: 4, done: true }])
  assert.deepEqual(await pressed("Pause"), ["stop", { id: 4 }])
  assert.deepEqual(await pressed("2 Done"), ["stop", { id: 8, done: true }])
  assert.deepEqual(await pressed("2 Pause"), ["stop", { id: 8 }])
  timing(4)
  await until("alone again", async () => !(await ask("menu")).menu.includes("Reading · 1m (off)"))
  assert.deepEqual((await ask("menu")).menu.slice(0, 5), ["Essay · 30m (off)", "—", "Pause", "Done", "—"], "one alone is as it was")
  timing(5) // another of the same name, timed as long: the menu reads the same, and is for this one now
  await until("Done is for the new one", async () => (await pressed("Done"))[1].id === 5)
  timing(null)
  await until("the menu back to what's next", async () => (await ask("menu")).menu[0].startsWith("Next:"))
})

await check("bar", "something waiting in the Inbox, a suggestion too: a red dot, and the Inbox in the menu, with no number to differ from the page's", async () => {
  const { notifications } = friday.answers
  friday.answers.notifications = { ...notifications, waiting: [{ key: "suggestion:9", title: "Lab report" }] }
  await until("the Inbox in the menu", async () => (await ask("menu")).menu.includes("Inbox"))
  assert.ok((await ask("icon")).pixels.red > 0, "the dot")
  await ask("press Inbox")
  await until("the page asked", () => friday.heard.some((h) => h.action === "go" && h.argument === "/inbox"))
  friday.answers.notifications = notifications
  await until("gone with it", async () => !(await ask("menu")).menu.includes("Inbox") && (await ask("icon")).pixels.red === 0)
})

await check("bar", "links to other sites open in the browser, a file never", async () => {
  for (const id of ["out", "blank", "file"]) await inPage(`document.getElementById("${id}").click()`)
  await until("both opened outside", () => ran().includes("xdg-open https://example.com/x") && ran().includes("xdg-open https://example.com/y"))
  assert.doesNotMatch(ran(), /passwd/)
  assert.equal(await inPage("location.href"), `http://127.0.0.1:${PORT}/`)
  assert.equal((await pages()).length, 1)
})

await check("bar", "closing the window leaves Friday running; the menu opens it again, on the to-do box", async () => {
  assert.equal((await seen()).length, 1)
  await closeIt()
  await until("the window gone", async () => (await seen()).length === 0)
  assert.equal(app.exitCode, null, "still running")
  assert.doesNotMatch(ran(), /systemctl/)
  await ask("press New to-do…")
  await until("the window back", async () => (await seen()).length === 1)
  await until("the page asked", () => friday.heard.some((h) => h.action === "newTodo"))
})

await check("bar", "whatever link was clicked, the menu still reaches the page, once; a page starting again hears it when it's there", async () => {
  // 22 Dec: a link to another site was opened in the browser, and then the menu, the keys and the notifications brought
  // the window up and nothing more, until the page was loaded again
  for (const link of ["out", "blank", "file", "nothing", "here"]) {
    await inPage(`document.getElementById("${link}").click()`)
    await wait(300)
    const before = friday.heard.length
    await ask("press New to-do…")
    await until(`heard after the link "${link}"`, () => friday.heard.length > before, 5_000)
    await wait(200)
    assert.deepEqual(friday.heard.slice(before).map((h) => h.action), ["newTodo"], link)
  }
  const before = friday.heard.length
  await inPage("void location.reload()")
  await ask("press New to-do…")
  await until("heard by the page started again", () => friday.heard.length > before)
  await wait(1500)
  assert.equal(friday.heard.length, before + 1)
})

await check("bar", "closed and opened over and over, its page answers every time", async () => {
  for (let i = 0; i < 25; i++) {
    await closeIt()
    await until(`closed (${i})`, async () => (await seen()).length === 0)
    assert.equal(await inPage("1 + 1"), 2)
    await ask("press Open Friday")
    await until(`open (${i})`, async () => (await seen()).length === 1)
    assert.equal(await inPage("1 + 1"), 2)
  }
})

await check("keys", "the keys from any app: tuck away, open, new event, ask", async () => {
  await until("said none was refused", () => friday.sent.some(([c, b]) => c === "shortcuts_report" && Object.keys(b.taken).length === 0))
  await ask("keys Control_L Alt_L Super_L f")
  await until("tucked away", async () => (await seen()).length === 0)
  await ask("keys Control_L Alt_L Super_L f")
  await until("open", async () => (await seen()).length === 1)
  await ask("keys Control_L Alt_L Super_L n")
  await until("new event", () => friday.heard.some((h) => h.action === "newEvent"))
  await ask("keys Control_L Alt_L Super_L a")
  await until("ask", () => friday.heard.some((h) => h.action === "ask"))
})

await check("keys", "changed in Settings, the keys change at once; while it waits for new ones, Friday lets go", async () => {
  await inPage("webkit.messageHandlers.friday.postMessage({ recording: true })")
  await wait(300)
  await ask("keys Control_L Alt_L Super_L f")
  await wait(800)
  assert.equal((await seen()).length, 1, "pressed while recording: the page's, not Friday's")
  friday.answers.settings = { shortcuts: { ...friday.answers.settings.shortcuts, open: "ctrl+alt+KeyO" } }
  await inPage("webkit.messageHandlers.friday.postMessage({ recording: false })")
  await wait(500)
  await ask("keys Control_L Alt_L o")
  await until("the new key works", async () => (await seen()).length === 0)
  await ask("keys Control_L Alt_L o")
  await until("open again", async () => (await seen()).length === 1)
})

await check("keys", "what this desktop has, and opening at login, for Settings", async () => {
  // on from its first opening, as on the Mac and in the approved design (22 Dec, the review: off, said nowhere, so
  // after a restart nothing told you of an event)
  assert.deepEqual(await inPage("fridayHere()"), { keys: true, asks: false, tray: true, login: true })
  assert.match(readFileSync(AT_LOGIN, "utf8"), new RegExp(`^Exec="${ROOT}/friday-open" --hidden$`, "m"))
  writeFileSync(AT_LOGIN, `${readFileSync(AT_LOGIN, "utf8")}X-GNOME-Autostart-enabled=false\n`) // as Startup Applications does
  assert.equal((await inPage("fridayHere()")).login, false)
  await inPage("webkit.messageHandlers.friday.postMessage({ login: false })")
  await until("taken off", () => !existsSync(AT_LOGIN))
  assert.equal((await inPage("fridayHere()")).login, false)
  await inPage("webkit.messageHandlers.friday.postMessage({ login: true })")
  await until("back on", () => existsSync(AT_LOGIN))
})

await check("keys", "a second start shows the open Friday; its link is followed", async () => {
  await closeIt()
  await until("hidden", async () => (await seen()).length === 0)
  const second = start("friday://open?page=inbox")
  const { code } = await second.ended
  assert.equal(code, 0)
  await until("shown", async () => (await seen()).length === 1)
  await until("on the Inbox", () => friday.heard.some((h) => h.action === "go" && h.argument === "/inbox"))
  await closeIt()
  await until("hidden again", async () => (await seen()).length === 0)
  await start("friday://add?text=C++ & essay 3h").ended
  await until("added", () => friday.sent.some(([c, b]) => c === "add" && b.text === "C++ & essay 3h"))
  assert.equal((await seen()).length, 0, "adding doesn't open the window")
  await start("friday://nonsense").ended
  await wait(500)
  assert.equal((await seen()).length, 0)
  await start().ended
  await until("shown by the app menu", async () => (await seen()).length === 1)
})

await check("keys", "a to-do from a link Friday refuses comes back in the add box, with why", async () => {
  // 24 Dec, the audit: a notification said Friday didn't answer, and the words went with it
  friday.refuses = { field: "title", message: "give it a title: what is it?" }
  const before = friday.heard.length
  await start("friday://add?text=due fri").ended
  const asked = await until("the add box", () => friday.heard.slice(before).find((h) => h.action === "newTodo"))
  assert.deepEqual(asked, { action: "newTodo", argument: "due fri", why: "“due fri” wasn't added. Give it a title: what is it?" })
  assert.equal(lines().filter((l) => l.notification).length, 0)
  friday.refuses = null
})

await check("telling", "notifications: an event at its moment, the Inbox's new thing; clicking one opens it", async () => {
  const banners = () => lines().filter((l) => l.notification)
  assert.equal(banners().length, 0, "what waited at the start isn't news")
  const at = new Date(Date.now() + 20_000).toISOString()
  friday.answers.notifications = { ...friday.answers.notifications, waiting: [...friday.answers.notifications.waiting, { key: "suggestion:2", title: "Did you finish the lab?" }],
    events: [{ id: 3, title: "Coffee with Sam", start: `${today}T15:00`, at, all_day: false, location: "Baker 200" }] }
  await until("the Inbox's", () => banners().some((b) => b.title === "New in your Inbox" && b.body === "Did you finish the lab?"))
  assert.equal(banners()[0].app, "Friday")
  // a banner shows it about 48 across: whole (512, a megabyte) it's sent again with each one, the window waiting
  assert.ok(banners()[0].picture >= 96 && banners()[0].picture <= 128, `its picture is ${banners()[0].picture} across`)
  await closeIt()
  await until("hidden", async () => (await seen()).length === 0)
  const before = friday.heard.length
  await ask("click")
  await until("opened on the Inbox", () => friday.heard.slice(before).some((h) => h.argument === "/inbox"))
  await until("shown", async () => (await seen()).length === 1)
  await until("the event's", () => banners().some((b) => b.title === "Coffee with Sam" && b.body === "3pm · Baker 200"), 25_000)
  assert.equal(banners().length, 2, "each once")
})

await check("telling", "an alert set moments before it's due is told; an event deleted moments before its alert isn't", async () => {
  // 23 Dec, the audit: Friday was asked once a minute, so the first never rang and the second did
  const soon = (id, title, s) => ({ id, title, start: `${today}T16:00`, at: new Date(Date.now() + s * 1000).toISOString(), all_day: false, location: null })
  const events = (...e) => (friday.answers.notifications = { ...friday.answers.notifications, events: e })
  const [gone, stays] = [soon(5, "Call Sam", 14), soon(6, "Office hours", 18)]
  events(gone)
  await wait(7000)
  events(stays)
  const banners = () => lines().filter((l) => l.notification).map((b) => b.title)
  await until("the one that's still there", () => banners().includes("Office hours"), 25_000)
  await wait(6000)
  assert.deepEqual(banners().filter((t) => ["Call Sam", "Office hours"].includes(t)), ["Office hours"])
})

await check("staying", "Friday stopped by itself: the menu says so, and the window starts it again", async () => {
  friday.up = false
  web.closeAllConnections()
  await until("the menu says so", async () => (await ask("menu")).menu[0] === "Friday isn't running (off)")
  // the service is started by opening Friday, whichever way (22 Dec, the review: this only started the stand-in itself)
  // the dock only brings forward the window of an app already open (23 Dec, on a real Ubuntu: nothing was started)
  const dock = async () => ask(`dock ${(await seen())[0].id}`)
  for (const [how, open] of [["the menu", () => ask("press Open Friday")], ["the app menu", async () => (await start().ended)], ["the dock", dock]]) {
    friday.up = false
    web.closeAllConnections()
    if (open === dock) {
      await ask("away")
      await until("another app in use", async () => !(await focused()))
    } else {
      if ((await seen()).length) await closeIt()
      await until("closed", async () => (await seen()).length === 0)
    }
    writeFileSync(RAN, "")
    await open()
    await until(`started again by ${how}`, () => ran().includes("friday-open --serve"))
    friday.up = true
    await until("back", async () => (await ask("menu")).menu[0].startsWith("Next:"))
    await until("shown", async () => (await seen()).length === 1)
    assert.equal(await inPage("document.querySelector('h1')?.textContent"), "Friday", "the page that was there, with what was typed in it")
  }
})

await check("staying", "a to-do from a link that couldn't be added is said, not lost", async () => {
  friday.up = false
  web.closeAllConnections()
  opener("exit 1")
  await start("friday://add?text=essay 3h").ended
  await until("said", () => lines().some((l) => l.notification && l.body.includes("“essay 3h” wasn't added")))
  friday.up = true
  opener("exit 0")
})

await check("staying", "one that couldn't start, then can: coming back to the window is enough, the reason gone", async () => {
  friday.up = false
  web.closeAllConnections()
  opener('echo "The disk is full." >&2; exit 1')
  const back = async () => (await ask("away"), await until("another app in use", async () => !(await focused())), await ask(`dock ${(await seen())[0].id}`))
  await back()
  await until("why", async () => (await inPage("document.getElementById('why')?.textContent"))?.includes("The disk is full"))
  friday.up = true
  opener("exit 0")
  await back()
  await until("Friday's page", async () => (await inPage("document.querySelector('h1')?.textContent")) === "Friday")
})

/** A page heard being asked to go there, after `from` of what was heard. */
const went = (page, from) => friday.heard.slice(from).some((h) => h.action === "go" && h.argument === page)

await check("staying", "a new version: the window starts again as it, still there, on the page it was on", async () => {
  const before = app.pid
  await inPage("location.hash = '#/todo'") // as Friday's addresses are (web/src/App.tsx)
  mkdirSync(path.join(ROOT, "versions/2"))
  const copy = spawn("cp", ["-a", WINDOW, path.join(ROOT, "versions/2/window")])
  await new Promise((r) => copy.once("exit", r))
  spawn("ln", ["-sfn", "versions/2", path.join(ROOT, "current")])
  await wait(200)
  // counted before it: on a busy disk the old one's end is only seen once the new window has gone to its page (27 Dec)
  const heard = friday.heard.length
  friday.answers.status = { ...friday.answers.status, server_build: "two" }
  await app.ended
  const icons = lines().filter((l) => l.icon).length
  await until("the new one's icon", () => lines().filter((l) => l.icon).length > icons || lines().filter((l) => l.icon).length >= 2, 20_000)
  await until("its window", async () => (await seen()).length === 1, 20_000)
  const now = await running()
  assert.ok(now.length && !now.includes(String(before)), now.join(" "))
  assert.doesNotMatch(ran(), /systemctl/, "the server isn't stopped for it")
  await until("on To-do", () => went("/todo", heard))
})

await check("staying", "a newer version opened with a link: the new window follows it", async () => {
  // a newer .deb, then a friday:// link: the old window took it, and was gone the next moment with what it had opened
  mkdirSync(path.join(ROOT, "versions/3"))
  await new Promise((r) => spawn("cp", ["-al", path.join(ROOT, "versions/2/window"), path.join(ROOT, "versions/3/window")]).once("exit", r))
  await new Promise((r) => spawn("ln", ["-sfn", "versions/3", path.join(ROOT, "current")]).once("exit", r))
  friday.answers.status = { ...friday.answers.status, server_build: "three" }
  const loaded = friday.pages.length
  await start("friday://open?page=inbox").ended
  await until("the new window's page", () => friday.pages.length > loaded, 20_000)
  await until("on the Inbox", () => went("/inbox", friday.pages[loaded]), 20_000)
  await until("its window", async () => (await seen()).length === 1, 20_000)
})

await check("staying", "Quit Friday stops its service and the app", async () => {
  await until("the menu", async () => (await ask("menu")).menu.length > 0)
  await ask("press Quit Friday")
  await until("the service stopped", () => ran().includes("systemctl --user stop friday.service"))
  await until("the window gone", async () => (await seen()).length === 0)
  // and the app: the next check opened it again while this one still held the port the test looks in by (27 Dec, on a
  // busy debian: "Address already in use", and the new window couldn't be read)
  await until("the app gone", async () => !(await running()).length)
})

await check("staying", "Friday not running: opening it starts the service; one that can't start says why, and Try again", async () => {
  writeFileSync(RAN, "")
  friday.up = false
  opener('echo "Another program is using Friday\'s port." >&2; exit 1')
  app = start()
  await until("why", async () => (await inPage("document.getElementById('why')?.textContent"))?.includes("Another program is using"), 20_000)
  assert.match(ran(), /friday-open --serve/)
  // coming to the front the window tries again, and says why again: a picture asked for as it does is never answered
  const shot = await until("its picture", () => inPage("", "Page.captureScreenshot", { format: "png" }), 30_000)
  writeFileSync(path.join(RESULTS, "window-not-started.png"), Buffer.from(shot.data, "base64"))
  friday.up = true
  opener("exit 0")
  await inPage("document.getElementById('again').click()")
  await until("Friday's page", async () => (await inPage("document.querySelector('h1')?.textContent")) === "Friday")
})

await check("staying", "opened at login it has no window, until it's asked for; switched off, it stays off", async () => {
  await inPage("webkit.messageHandlers.friday.postMessage({ login: false })")
  await until("taken off", () => !existsSync(AT_LOGIN))
  await ask("press Quit Friday")
  await app.ended
  const icons = lines().filter((l) => l.icon).length
  app = start("--hidden")
  await until("its icon", () => lines().filter((l) => l.icon).length > icons)
  assert.ok(!existsSync(AT_LOGIN), "only its first opening switches it on")
  assert.equal((await seen()).length, 0)
  await ask("press Open Friday")
  await until("its window", async () => (await seen()).length === 1)
  await ask("press Quit Friday")
  await app.ended
})

await check("staying", "a new version that doesn't start is put back: its window goes with it, for the one before's", async () => {
  // its files are dropped as the one before comes up: a window left on them had nothing to load, or to update with
  if (app.exitCode === null) await ask("press Quit Friday").catch(() => {})
  await app.ended
  const now = `versions/${readlinkSync(path.join(ROOT, "current")).split("/").pop()}`
  mkdirSync(path.join(ROOT, "versions/9"))
  await new Promise((r) => spawn("cp", ["-al", path.join(ROOT, now, "window"), path.join(ROOT, "versions/9/window")]).once("exit", r))
  await new Promise((r) => spawn("ln", ["-sfn", "versions/9", path.join(ROOT, "current")]).once("exit", r))
  friday.up = false
  opener(`ln -sfn ${now} "${ROOT}/current"; rm -r "${ROOT}/versions/9"; touch "${WORK}/back"`) // as start.sh and the server do
  const loaded = friday.pages.length
  let icons = lines().filter((l) => l.icon).length
  app = start()
  await until("put back", () => existsSync(path.join(WORK, "back")), 20_000)
  await until("the icon of the one put back", () => lines().filter((l) => l.icon).length > icons, 20_000)
  icons = lines().filter((l) => l.icon).length
  friday.up = true
  await until("the window of the one put back gone", () => app.exitCode !== null, 20_000)
  await until("the one before's window", async () => (await seen()).length === 1, 20_000)
  await until("its page", () => friday.pages.length > loaded, 20_000)
  await until("its icon", () => lines().filter((l) => l.icon).length > icons, 20_000)
  await ask("press Quit Friday")
  await until("gone", async () => (await seen()).length === 0)
})

// ---- opening it: on the page it was on, set up, as the version that's there, and after a quit

const run = (program, ...args) => new Promise((r) => { let o = ""; const c = spawn(program, args); c.stdout.on("data", (d) => (o += d)); c.on("close", () => r(o.trim())) })
/** The windows' programs of this Friday, their helpers left out: one that started in another's place isn't `app`. */
const programs = async () => (await run("pgrep", "-af", `^${ROOT}/(current|versions/[^/]+)/window/friday-window`)).split("\n").filter((l) => l && !l.includes(" --type="))
async function quitIt() {
  if (!(await programs()).length) return
  await until("a menu to quit it by", async () => (await ask("menu")).menu.includes("Quit Friday"), 20_000)
  await ask("press Quit Friday")
  await until("quit", async () => (await programs()).length === 0, 20_000)
}
const cameBack = async () => (await ask("away"), await until("another app in use", async () => !(await focused())), await ask(`dock ${(await seen())[0].id}`))
const showsFriday = async () => (await inPage("document.querySelector('h1')?.textContent")) === "Friday"

await check("opening", "Reload, a page that crashed and Friday stopped meanwhile: back to the page you were on, not the Plan", async () => {
  const hash = () => inPage("location.hash")
  await inPage("location.hash = '#/settings/updates'")
  await until("the window in front", async () => focused())
  let loaded = friday.pages.length
  await ask("keys Control_L r")
  await until("loaded again by Reload", () => friday.pages.length > loaded)
  await until("on the same page", async () => (await showsFriday()) && (await hash()) === "#/settings/updates")
  loaded = friday.pages.length
  void inPage("", "Page.crash", {}).catch(() => {}) // it never answers
  await until("loaded again after the crash", () => friday.pages.length > loaded)
  await until("on the same page", async () => (await showsFriday()) && (await hash()) === "#/settings/updates")
  friday.up = false
  web.closeAllConnections()
  opener('echo "The disk is full." >&2; exit 1')
  await ask("keys Control_L r")
  await until("why", async () => (await inPage("document.getElementById('why')?.textContent"))?.includes("The disk is full"))
  friday.up = true
  opener("exit 0")
  await inPage("document.getElementById('again').click()")
  await until("on the same page", async () => (await showsFriday()) && (await hash()) === "#/settings/updates")
})

await check("opening", "a Friday never set up is set up before its page shows", async () => {
  // 23 Dec, the audit: with the installer cut off before its last step, the window showed only "run `fridayd init`",
  // a command Linux hasn't got, however often it was opened
  await quitIt()
  const setUp = path.join(WORK, "set-up")
  friday.ready = () => existsSync(setUp)
  opener(`[ "$1" = --serve ] && touch "${setUp}"`)
  writeFileSync(RAN, "")
  app = start()
  await until("Friday's page", showsFriday, 20_000)
  assert.match(ran(), /friday-open --serve/)
  assert.equal(friday.early, 0, "never shown before")
  // one whose page came first (too busy to say, that once): coming back to the window sets it up and loads it again
  spawn("rm", [setUp])
  await until("not set up", () => !friday.ready())
  writeFileSync(RAN, "")
  const loaded = friday.pages.length
  await cameBack()
  await until("set up", () => friday.ready() && ran().includes("friday-open --serve"))
  await until("its page again", () => friday.pages.length > loaded)
  assert.equal(friday.early, 0)
  friday.ready = () => true
  opener("exit 0")
})

await check("opening", "an update that waited goes in as Friday starts: its own window shows, with what Friday was opened with", async () => {
  // 23 Dec, the audit: set to go in when Friday next starts, the server and the page were the new version's, in the old
  // one's window, until the next time
  await quitIt()
  for (const [version, build] of [["4", "four"], ["5", "five"]]) {
    mkdirSync(path.join(ROOT, "versions", version))
    await run("cp", "-al", WINDOW, path.join(ROOT, "versions", version, "window"))
    writeFileSync(path.join(ROOT, "versions", version, "app.env"), `FRIDAY_APP_VERSION=${version}\nFRIDAY_APP_BUILD=${build}\n`)
  }
  await run("ln", "-sfn", "versions/4", path.join(ROOT, "current"))
  friday.up = false
  friday.answers.status = { ...friday.answers.status, server_build: "five" } // the only one it ever hears
  const wentIn = path.join(WORK, "went-in")
  opener(`ln -sfn versions/5 "${ROOT}/current"; touch "${wentIn}"; sleep 1`) // as start.sh does, before the server
  const [loaded, heard] = [friday.pages.length, friday.heard.length]
  app = start("friday://open?page=inbox")
  await until("put in", () => existsSync(wentIn), 20_000)
  friday.up = true
  await until("the old version's window gone", () => app.exitCode !== null, 20_000)
  await until("the new one's", async () => (await seen()).length === 1 && (await programs()).length === 1, 20_000)
  assert.ok(readlinkSync(`/proc/${(await programs())[0].split(" ")[0]}/exe`).includes("/versions/5/"))
  await until("on the Inbox", () => went("/inbox", heard), 20_000)
  assert.equal(friday.pages.length, loaded + 1, "the old one never showed the new page")
  await wait(6000)
  assert.equal((await programs()).length, 1, "once")
  assert.equal(friday.pages.length, loaded + 1)
})

await check("opening", "opened again while it quits, it opens once it has quit, on what was asked; else it stays closed", async () => {
  // 23 Dec, the audit: the window that was closing took the request, and went with it
  await until("a window", async () => (await programs()).length === 1)
  opener(`[ "$1" = --serve ] || exec "${ROOT}/current/window/friday-window" "$@"`)
  script(path.join(BIN, "systemctl"), "sleep 3")
  writeFileSync(RAN, "")
  const [before] = await programs()
  const heard = friday.heard.length
  await until("its menu", async () => (await ask("menu")).menu.includes("Quit Friday"), 20_000)
  await ask("press Quit Friday")
  await until("its service stopping", () => ran().includes("systemctl --user stop friday.service"))
  assert.equal((await start("friday://open?page=todo").ended).code, 0)
  await until("the first one gone", async () => !(await programs()).includes(before), 20_000)
  await until("opened again with it", () => ran().includes("friday-open friday://open?page=todo"))
  await until("its window", async () => (await seen()).length === 1, 20_000)
  await until("on To-do", () => went("/todo", heard), 20_000)
  script(path.join(BIN, "systemctl"), "")
  writeFileSync(RAN, "")
  await quitIt()
  await wait(3000)
  assert.equal((await programs()).length, 0)
  assert.doesNotMatch(ran(), /friday-open/)
})

await check("opening", "quit while a new version is still starting, nothing starts it again", async () => {
  // 24 Dec, the audit: friday-open went on waiting without the window, and started Friday again minutes later
  await quitIt()
  friday.up = false
  opener("sleep 2; systemctl --user restart friday.service; sleep 2; systemctl --user restart friday.service")
  writeFileSync(RAN, "")
  app = start()
  await until("being started", () => ran().includes("friday-open --serve"), 20_000)
  await until("the window in front", async () => focused(), 20_000)
  await ask("keys Control_L q")
  await until("quit", async () => (await programs()).length === 0, 20_000)
  const [before] = ran().split("systemctl --user stop friday.service")
  await wait(5000)
  assert.equal(ran(), `${before}systemctl --user stop friday.service\n`)
  friday.up = true
  opener("exit 0")
})

if (failed) console.log(`== what the window said\n${output.split("\n").slice(-25).join("\n")}\n== what it ran\n${ran()}\n== the desktop\n${JSON.stringify(lines().slice(-6))}`)
console.log(failed ? `${failed} failed` : "all passed")
for (const child of [app, wm, desktop]) child?.kill("SIGKILL")
process.exit(failed ? 1 : 0)
