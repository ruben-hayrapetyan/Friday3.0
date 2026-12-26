// Friday for Linux's window (22 Dec, approved: UI/linux-app), as Mac/Sources is on a Mac: the page Friday's server gives
// the browser, in a window of its own; Friday in the top bar with the timer; its notifications; its keys from any app.
// The server stays its own systemd service (Linux/service.sh): closing the window leaves Friday running, and Quit Friday
// stops it. Started by friday-open:
//
//   friday-window [--hidden] [--page=inbox] [friday://…]
//
// FRIDAY_APP_ROOT, FRIDAY_UNIT and FRIDAY_PORT say which Friday, for the tests' second one beside the first.

import { spawn } from "node:child_process"
import { existsSync, mkdirSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from "node:fs"
import { homedir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { app, BrowserWindow, dialog, globalShortcut, ipcMain, Menu, nativeImage, nativeTheme, Notification, screen, session, shell, Tray } from "electron"
import { heard as looksHeard, MINE as LOOKS, putBack } from "./keeps.js"
import { KeyKeeper } from "./keys.js"
import { addLinked, hashOf, linkIn, linkOf, openedWith, pageArg, pageOf } from "./link.js"
import { placeOf } from "./place.js"
import { started } from "./run.js"
import { FridayServer, isFridays, keptPort, opensOutside } from "./server.js"
import { Teller } from "./telling.js"
import { firstLine, fraction, iconPixels, timed, timers, waitingCount } from "./timer.js"

const HERE = dirname(fileURLToPath(import.meta.url))
const UNIT = process.env.FRIDAY_UNIT || "friday"
const CONFIG = process.env.XDG_CONFIG_HOME || join(homedir(), ".config")
const ROOT = process.env.FRIDAY_APP_ROOT || join(homedir(), ".local/share/friday-app")
const ICON = join(HERE, "friday.png")
const STARTING = join(HERE, "starting.html")
const PICTURE = nativeImage.createFromPath(ICON).resize({ width: 128, height: 128, quality: "best" }) // sent whole with each notification
const LOGIN = join(CONFIG, "autostart", `${UNIT}-window.desktop`)
const server = new FridayServer(() => process.env.FRIDAY_PORT || keptPort(ROOT))
const wayland = process.env.XDG_SESSION_TYPE === "wayland"

app.setName("Friday")
app.setPath("userData", join(CONFIG, `${UNIT}-window`))
app.setDesktopName(`${UNIT}.desktop`) // the desktop shows the window as the app menu's Friday, with its icon
if (wayland) app.commandLine.appendSwitch("enable-features", "GlobalShortcutsPortal")

let window = null
let tray = null
let quitting = false
let drawn = false // the page has drawn itself: it hears what the menus ask
let loads = 0 // how many times a page has begun to load
let loading = 0 // how many load()s are bringing Friday's page
let waiting = [] // what was asked before that
let opened = null // what Friday was opened with, until its page has heard it
let again = null // what it was opened with while it quits
let hash = "" // the page it's on, after the # in its address, or was on before one that says Friday is starting
let starting = null
let helper = null // friday-open, while it starts Friday

// ---- small things kept between starts: where the window was and how it looked, what the Inbox had

const KEPT = join(CONFIG, `${UNIT}-window`, "friday-window.json")
let kept = {}
try {
  kept = JSON.parse(readFileSync(KEPT, "utf8")) ?? {}
} catch {
  // the first start, or a file cut short: as if new
}
function keep(changes) {
  if (Object.entries(changes).every(([k, v]) => JSON.stringify(kept[k]) === JSON.stringify(v))) return
  kept = { ...kept, ...changes }
  try {
    mkdirSync(dirname(KEPT), { recursive: true })
    writeFileSync(`${KEPT}.new`, JSON.stringify(kept))
    renameSync(`${KEPT}.new`, KEPT)
  } catch (why) {
    console.error(`friday-window: ${why.message}`) // a full disk: nothing lost but the window's place
  }
}

// ---- the server: its own service, started by friday-open's own way of starting it

// ten minutes at most: friday-open --serve waits three for each of three starts, when a new version hangs
const run = (program, args) => started(program, args).done

const setUp = (status) => !!status && status.ready !== false

/** Friday answering and set up: at once, or started and waited for. "" when it is; else why not. Its first start gets
 * its time zone and sleep from friday-open too (23 Dec, the audit: with the installer cut off before that, the window
 * only ever said Friday isn't set up). */
function ensureServer() {
  starting ??= (async () => {
    const status = await server.get("status")
    if (setUp(status)) return ""
    if (quitting) return "Friday is quitting."
    helper = started(join(ROOT, "friday-open"), ["--serve"])
    const { ok, said } = await helper.done
    if (ok && status && onFriday()) window.webContents.reload() // it was saying Friday isn't set up
    return ok ? "" : said || "Friday's service didn't start."
  })().finally(() => (starting = null))
  return starting
}

// ---- the window

const onFriday = () => !!window && isFridays(window.webContents.getURL(), server.base)

const place = () => placeOf(kept.window, screen.getAllDisplays().map((d) => d.workArea), screen.getPrimaryDisplay().workArea)

function makeWindow() {
  window = new BrowserWindow({
    ...place(),
    minWidth: 360, // the page fits any width (web/src/shell/layout.ts)
    minHeight: 400,
    title: "Friday",
    icon: ICON,
    show: false,
    autoHideMenuBar: true,
    backgroundColor: nativeTheme.shouldUseDarkColors ? "#171614" : "#faf8f3",
    webPreferences: { preload: join(HERE, "preload.cjs"), contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false },
  })
  if (kept.maximized) window.maximize()
  const page = window.webContents
  page.on("will-navigate", (e) => outside(e, e.url))
  page.on("will-redirect", (e) => e.isMainFrame && outside(e, e.url))
  page.setWindowOpenHandler(({ url }) => {
    if (opensOutside(url)) shell.openExternal(url) // in your browser, as on the Mac
    return { action: "deny" }
  })
  page.on("did-start-navigation", (e) => {
    if (!e.isMainFrame || e.isSameDocument) return
    drawn = false
    loads++
  })
  page.on("did-finish-load", () => void whenDrawn())
  page.on("did-stop-loading", () => void whenDrawn()) // begun, then not gone to (a link opened outside): the page is still here
  page.on("did-fail-load", (_e, code, _why, _url, isMain) => {
    if (isMain && code !== -3) void load() // -3: given up for another load, not failed
  })
  page.on("render-process-gone", (_e, { reason }) => reason !== "clean-exit" && void load())
  window.on("close", (e) => {
    remember()
    if (quitting) return
    e.preventDefault()
    window.hide() // Friday stays in the top bar, its timer and notifications with it
  })
  for (const moved of ["resized", "moved", "maximize", "unmaximize"]) window.on(moved, remember)
  // the dock only brings forward a window already open; coming back to it any way is opening Friday (23 Dec)
  window.on("focus", () => void wake())
  window.on("closed", () => (window = null))
}

function remember() {
  if (window) keep({ window: window.getNormalBounds(), maximized: window.isMaximized() })
}

/** Anything not Friday's own page opens in your browser. */
function outside(event, url) {
  if (isFridays(url, server.base) || url.startsWith("file:")) return
  event.preventDefault()
  if (opensOutside(url)) shell.openExternal(url)
}

/** The starting page, then Friday's, the one it was on, or why it didn't start with a Try again. */
async function load() {
  if (!window || quitting) return
  loading++
  hash = hashOf(window.webContents.getURL(), hash)
  try {
    if (!setUp(await server.get("status"))) await window?.loadFile(STARTING).catch(() => {})
    const why = await ensureServer()
    if (quitting) return
    if (why) await window?.loadFile(STARTING, { query: { why } }).catch(() => {})
    else if (!renewed(await server.get("status")) && !quitting) await window?.loadURL(`${server.base}/${hash}`).catch(() => {}) // did-fail-load tries again
  } finally {
    loading--
  }
}

/** Reload in the View menu: the page it's on, as the Mac app's (23 Dec, the audit: it went to the Plan). */
async function reload() {
  if (onFriday() && setUp(await server.get("status"))) window?.webContents.reload()
  else await load()
}

/** Loaded, then drawn: the page's script fills `#root` a moment after the load; then it hears what was asked. */
async function whenDrawn() {
  const page = window?.webContents
  if (!page || !isFridays(page.getURL(), server.base)) return
  const load = loads
  for (let tries = 0; tries < 100 && window; tries++) {
    const there = await page.executeJavaScript("(document.getElementById('root')?.childElementCount ?? 0) > 0").catch(() => false)
    if (load !== loads) return // another page has begun: this was the one before it
    if (there) {
      drawn = true
      opened = null
      for (const asked of waiting.splice(0)) tellPage(asked)
      return
    }
    await new Promise((r) => setTimeout(r, 100))
  }
}

/** What the menus and keys ask of the page: the Mac app's `friday:host` events (Mac/Sources/HostAction.swift). */
function tellPage(asked) {
  if (!drawn) return void waiting.push(asked)
  window?.webContents.executeJavaScript(`window.dispatchEvent(new CustomEvent("friday:host", { detail: ${JSON.stringify(asked)} }))`).catch(() => {})
}

/** Opened with Friday stopped since (killed, or out of memory): started again, as opening it from the app menu promises
 * (Linux/service.sh). Its page, still here, finds it by itself, with whatever was being typed. */
async function wake() {
  if (quitting) return
  const why = await ensureServer()
  if (!window || quitting || loading) return // already on its way
  if (why) await window.loadFile(STARTING, { query: { why } }).catch(() => {})
  else if (!onFriday()) void load() // on another port, or saying why it hadn't started
}

function show(asked) {
  if (!window) {
    makeWindow()
    void load()
  } else if (!window.isVisible() && !onFriday()) {
    void load() // it was showing why Friday didn't start: try again
  } else void wake()
  if (asked) tellPage(asked)
  if (window.isMinimized()) window.restore()
  window.show()
  window.focus()
}

/** Friday stopped by its service's name, the window's or not: Quit Friday, and the terms' Quit. While it's still being
 * started, that ends first (24 Dec, the audit: friday-open went on without the window, and started Friday again minutes
 * later). Opened again before it has stopped, it opens once it has (23 Dec, the audit: this window took the request, and
 * went with it). */
async function quit() {
  if (quitting) return
  quitting = true
  await helper?.end()
  await run("systemctl", ["--user", "stop", `${UNIT}.service`])
  app.releaseSingleInstanceLock() // opened from here on, it starts by itself
  if (again) startAfterThis(join(ROOT, "friday-open"), again)
  app.quit()
}

// ---- links, and what Friday is opened with

/** A to-do from a link, read as the add box reads it, and back in that when it isn't added, with why, as on the Mac.
 * While Friday can't start there's no box: a notification says why, and pressing it brings the box. */
async function add(text) {
  const { why, off } = await addLinked(text, {
    ready: ensureServer,
    post: (key) => server.post("add", { text }, key),
    pause: () => new Promise((r) => setTimeout(r, 1000)),
  })
  if (!why) return
  const back = { action: "newTodo", argument: text, why }
  if (off) tell({ title: "Friday", body: why }, back)
  else show(back)
}

async function follow(argv) {
  const link = linkIn(argv)
  // a newer Friday just put in, then opened with this: the new window follows it (22 Dec, the review: this one did, and
  // was gone the next moment with what it had opened)
  if (link && renewed(await server.get("status"), [link])) return
  const asked = link && linkOf(link)
  if (asked?.add) {
    void add(asked.add) // by itself: a Friday slow to take it doesn't keep the icon waiting
    return
  }
  if (link && !asked) return // one Friday doesn't know: nothing happens, as on the Mac
  const page = pageOf(argv.find((a) => a.startsWith("--page="))?.slice(7) ?? "")
  if (!asked && !page && argv.includes("--hidden")) return
  if (!drawn) opened = openedWith(argv)
  if (asked) show(asked.open)
  else if (page) show({ action: "go", argument: page })
  else show()
}

// ---- the top bar

let shownIcon = ""
let shownMenu = ""
let shown = { timing: null, now: null, told: null } // what Friday last said of each
let heard = 0 // when it last answered
const GONE = 60_000 // no word for this long, it's as good as not running

/** GNOME's top bar is dark in a light theme too; elsewhere the bar goes with the theme. */
const ink = () => (/GNOME|Unity/i.test(process.env.XDG_CURRENT_DESKTOP ?? "") || nativeTheme.shouldUseDarkColors ? [255, 255, 255] : [30, 30, 30])

/** What Friday says now, in the top bar. No answer from one that's only busy is no news, of any of it: what's there
 * stays (24 Dec, the audit: five seconds late, the menu said Friday isn't running, with Pause and Done gone). */
async function look() {
  const { said: status, busy } = await server.ask("status")
  if (renewed(status)) return // before its icon comes, or goes on telling: the new window does both
  if (status) {
    heard = Date.now()
    const { timer } = status
    const item = timer?.item_id ? (await server.get(`item?id=${timer.item_id}`))?.item : null
    const now = timer ? null : await server.get("now")
    const told = await teller.look()
    shown = { timing: timed(status, item, shown.timing), now: now ?? shown.now, told: told ?? shown.told }
  } else if (busy && tray && Date.now() - heard < GONE) return
  else shown = { timing: null, now: null, told: null }
  drawTray({ ...shown, off: !status })
}

function drawTray({ told, timing, now, off }) {
  const part = (timing && fraction(timing.done, timing.seconds, timing.length)) ?? 0
  const clock = told?.clock ?? "12h"
  const count = waitingCount(told)
  // nothing to wait for in here: the icon comes with its menu. GNOME reads the menu as the icon comes, and one
  // that was empty then stayed so, with no way to quit (22 Dec, on a real Ubuntu's first start)
  if (quitting) return
  const icon = `${Math.round(part * 200)} ${count > 0} ${ink()}`
  if (!tray || icon !== shownIcon) {
    const image = nativeImage.createEmpty()
    for (const scaleFactor of [1, 2]) {
      const size = 22 * scaleFactor
      image.addRepresentation({
        scaleFactor, width: size, height: size,
        buffer: nativeImage.createFromBitmap(Buffer.from(iconPixels({ size, fraction: part, ink: ink(), waiting: count })), { width: size, height: size }).toPNG(),
      })
    }
    shownIcon = icon
    if (tray) tray.setImage(image)
    else {
      tray = new Tray(image)
      tray.setToolTip("Friday")
      tray.on("click", () => show()) // where a desktop has it; the menu's Open Friday is everywhere
    }
  }
  const day = new Date()
  const today = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`
  const first = firstLine({ timing, now: now?.current, next: now?.next, clock, today, off })
  // no number: the Inbox's own counts more than what's told (planned time to account for, copies…), in the sidebar
  const running = timers(timing)
  const menu = JSON.stringify([first, running, count > 0])
  if (menu === shownMenu) return // rebuilt only when it says or does something else: that closes it under your pointer
  shownMenu = menu
  tray.setContextMenu(
    Menu.buildFromTemplate([
      ...(running.length ? [] : [{ label: plain(first), enabled: false }, { type: "separator" }]),
      ...running.flatMap(({ name, acts }) => [
        { label: plain(name), enabled: false },
        ...(running.length === 1 ? [{ type: "separator" }] : []), // several: each name right over its own two
        ...acts.map(({ label, send }) => ({ label, click: () => void stop(send) })),
        { type: "separator" },
      ]),
      ...(count ? [{ label: "Inbox", click: () => show({ action: "go", argument: "/inbox" }) }] : []),
      { label: "Open Friday", click: () => show() },
      { label: "New to-do…", click: () => show({ action: "newTodo" }) },
      { type: "separator" },
      { label: "Quit Friday", click: () => void quit() },
    ]),
  )
}

/** A title's & is an &, not the menu's underlined letter. */
const plain = (label) => label.replaceAll("&", "&&")

async function stop(how) {
  await server.send("stop", how)
  await look()
}

/** Whether this desktop has a place for the icon: one that watches for them (GNOME needs its AppIndicator extension). */
const trayHere = async () =>
  (await run("busctl", ["--user", "get-property", "org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "IsStatusNotifierHostRegistered"])).ok

// ---- a new version

const MINE = realpathSync(process.execPath) // found now: the version put back in place of this one drops its files
// The build of the version this window came in (Linux/build.sh), else of the first Friday it hears. Not that one's by
// itself (23 Dec, the audit): an update that waited goes in as this window starts Friday, so the first was the new one's
let build = (() => {
  try {
    return /^FRIDAY_APP_BUILD=(.+)$/m.exec(readFileSync(join(dirname(MINE), "..", "app.env"), "utf8"))?.[1]
  } catch {
    return undefined
  }
})()

/** Starts that once this window's program has ended. */
function startAfterThis(program, args) {
  // not app.relaunch: it starts through this window's own program, which may be gone. The shell reads until this ends
  spawn("/bin/sh", ["-c", 'cat >/dev/null; exec "$@" </dev/null', "friday", program, ...args], { detached: true, stdio: ["pipe", "inherit", "inherit"] })
}

/** Friday updated itself (Linux/start.sh put the new version in), or put the one before this back (23 Dec, the audit: a
 * window that had waited for a version that didn't start stayed, with none of its files left to load, or to update
 * with): this window is another version's, so it starts again, with `asked`, or what it was opened with and hasn't done
 * yet, or on the page it was on. Whether it did. */
function renewed(status, asked) {
  build ??= status?.server_build
  if (!status?.server_build || (status.server_build === build && existsSync(MINE)) || quitting) return false
  const program = join(ROOT, "current", "window", "friday-window")
  try {
    if (realpathSync(program) === MINE) return false
  } catch {
    return false // no window in that version: this one stays
  }
  quitting = true
  remember()
  app.releaseSingleInstanceLock()
  hash = hashOf(window?.webContents.getURL() ?? "", hash)
  const there = opened?.length ? opened : pageArg(`${server.base}/${hash}`)
  startAfterThis(program, asked ?? (window?.isVisible() ? there : ["--hidden"]))
  app.exit(0)
  return true
}

// ---- notifications

const shownNow = new Set() // each kept until it's gone: its click is lost with it

function tell({ title, body }, asked) {
  const banner = new Notification({ title, body, icon: PICTURE })
  shownNow.add(banner)
  banner.on("click", () => show(asked))
  for (const gone of ["close", "failed"]) banner.on(gone, () => shownNow.delete(banner))
  banner.show()
}

const teller = new Teller({
  ask: () => server.get("notifications"),
  load: () => kept.told ?? null,
  keep: (told) => keep({ told }),
  show: (banner, page) => tell(banner, { action: "go", argument: page }),
})

// ---- the keys from any app

const keeper = new KeyKeeper({
  settings: () => server.get("settings"),
  send: (command, body) => server.send(command, body),
  register: (key, action) => globalShortcut.register(key, action),
  letGo: () => globalShortcut.unregisterAll(),
  actions: {
    open: () => (window?.isFocused() ? window.hide() : show()),
    new_event: () => show({ action: "newEvent" }),
    ask_claude: () => show({ action: "ask" }),
  },
})

/** Whether this desktop lets an app have keys from any app: X11 does; Wayland, where its portal has them. */
async function keysHere() {
  if (!wayland) return true
  return (await run("busctl", ["--user", "get-property", "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.GlobalShortcuts", "version"])).ok
}

// ---- what the page asks of the app (preload.cjs)

/** Whether it's on, however it was switched: a desktop's own startup settings leave the file and write in it, GNOME's
 * and MATE's a line of their own (24 Dec, the audit: Settings went on saying it was on). */
function loginOpens() {
  try {
    return !/^(Hidden *= *true|X-(GNOME|MATE)-Autostart-enabled *= *false) *$/m.test(readFileSync(LOGIN, "utf8"))
  } catch {
    return false
  }
}

function openAtLogin(on) {
  if (!on) return rmSync(LOGIN, { force: true })
  mkdirSync(dirname(LOGIN), { recursive: true })
  writeFileSync(LOGIN, `[Desktop Entry]\nType=Application\nName=Friday\nComment=Your week, planned\nExec="${join(ROOT, "friday-open")}" --hidden\nIcon=${join(ROOT, "friday.png")}\nTerminal=false\n`)
}

/** On from Friday's first opening, as on the Mac (Mac/Sources/Shell.swift LoginItem): its notifications and keys come
 * from here, so after a restart there were none until you opened it. Then it's yours to switch, in Settings. */
function openAtLoginOnce() {
  if (kept.login) return
  try {
    openAtLogin(true)
  } catch (why) {
    console.error(`friday-window: ${why.message}`)
  }
  keep({ login: true })
}

const fromFriday = (event) => isFridays(event.senderFrame?.url ?? "", server.base)

ipcMain.on("friday", (event, message) => {
  if (event.senderFrame?.url.startsWith("file:") && message?.again === true) return void load() // Try again
  if (!fromFriday(event) || typeof message !== "object" || message === null) return
  if (message.quit === true) void quit()
  if (message.shortcuts === true) void keeper.refresh()
  if (typeof message.recording === "boolean") {
    keeper.recording(message.recording)
    if (!message.recording) void keeper.refresh()
  }
  if (typeof message.login === "boolean") openAtLogin(message.login)
  const look = looksHeard(message, Number(server.port()))
  if (look) keep({ look })
})

/** Asked before the page starts: how this window looked at the port Friday was on. */
ipcMain.on("friday:window", (event) => {
  const back = fromFriday(event) ? putBack(kept.look, Number(server.port())) : null
  event.returnValue = back && { kept: back, mine: LOOKS.source }
})

/** What this desktop has, for Settings to say (never a switch that does nothing). */
ipcMain.handle("friday:here", async (event) =>
  fromFriday(event) ? { keys: await keysHere(), asks: wayland, tray: await trayHere(), login: loginOpens() } : null,
)

// ---- the backup's download

/** You choose where, starting in Downloads. Broken off (the disk full, its drive taken out, Friday stopped), that's said
 * and no part of it stays (24 Dec, the audit: nothing was said; the Mac app does, Mac/Sources/Downloads.swift). To
 * Electron one that could still go on is "updated", not "done". */
function saving(item) {
  item.setSaveDialogOptions({ defaultPath: join(app.getPath("downloads"), item.getFilename()) })
  const notSaved = () =>
    dialog.showMessageBox({
      type: "warning",
      message: "The backup wasn't saved",
      detail: "The disk may be full, or the place you chose may be gone. Check that, then press Download again. If it keeps happening, the details are in Settings → Advanced → Diagnose.",
    })
  let broken = false
  item.on("updated", (_e, state) => {
    if (state !== "interrupted" || broken) return
    broken = true
    item.cancel()
    void notSaved()
  })
  item.once("done", (_e, state) => state === "interrupted" && void notSaved())
}

// ---- the window's menu (Alt shows it), with the Mac app's keys

function menus() {
  const ask = (label, asked, accelerator) => ({ label, accelerator, click: () => show(asked) })
  const go = (label, argument, accelerator) => ask(label, { action: "go", argument }, accelerator)
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      { label: "Friday", submenu: [
        ask("New event…", { action: "newEvent" }, "Ctrl+N"), ask("New to-do…", { action: "newTodo" }, "Ctrl+Shift+N"),
        { type: "separator" }, go("Settings", "/settings", "Ctrl+,"),
        { type: "separator" }, { label: "Close window", accelerator: "Ctrl+W", click: () => window?.close() },
        { label: "Quit Friday", accelerator: "Ctrl+Q", click: () => void quit() },
      ] },
      { role: "editMenu" },
      { label: "View", submenu: [
        go("Plan", "/"), go("To-do", "/todo"), go("Projects & Exams", "/projects"), go("Inbox", "/inbox"), go("Insights", "/insights"), go("Rules", "/rules"),
        { type: "separator" }, { label: "Reload", accelerator: "Ctrl+R", click: () => void reload() },
        { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" },
      ].map((i) => (i.label === "Projects & Exams" ? { ...i, label: plain(i.label) } : i)) },
      { label: "Help", submenu: [
        ask("Friday tour", { action: "tour" }), ask("Set up Friday…", { action: "setup" }), go("Shortcuts", "/settings/shortcuts"),
      ] },
    ]),
  )
}

// ---- starting

if (!app.requestSingleInstanceLock()) app.exit(0) // the Friday already open shows itself instead
app.on("second-instance", (_e, argv) => (quitting ? (again = openedWith(argv)) : void follow(argv)))
app.on("before-quit", () => (quitting = true))
app.on("window-all-closed", () => {}) // Friday stays in the top bar

app.whenReady().then(async () => {
  // Friday's page needs only to copy text; nothing else is granted, to it or to anything
  const MAY = new Set(["clipboard-sanitized-write", "fullscreen"])
  session.defaultSession.setPermissionRequestHandler((_page, what, answer) => answer(MAY.has(what)))
  session.defaultSession.setPermissionCheckHandler((_page, what) => MAY.has(what))
  session.defaultSession.on("will-download", (_e, item) => saving(item))
  menus()
  openAtLoginOnce()
  await follow(process.argv)
  await ensureServer()
  await look()
  if (await keysHere()) await keeper.refresh()
  setInterval(() => void look(), 5000)
  setInterval(() => teller.tick(), 5000)
  setInterval(async () => (await keysHere()) && void keeper.refresh(), 60_000)
  nativeTheme.on("updated", () => void look())
})
