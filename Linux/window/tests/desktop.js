// Friday's window (main.js), opened for a test in plain Node: beside electron.js in Electron's place, a Friday that
// answers what the test says, and scripts for friday-open and systemctl.
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

const HERE = dirname(fileURLToPath(import.meta.url))
const FASTER = 10 // the window's patience with Friday here: half a second, not five

export const wait = (ms) => new Promise((r) => setTimeout(r, ms))
export async function until(what, holds, most = 8_000) {
  for (const end = Date.now() + most; Date.now() < end; await wait(20)) {
    const held = await holds()
    if (held) return held
  }
  throw new Error(`${what}: not within ${most / 1000} s`)
}

const clocks = { setInterval: globalThis.setInterval, timeout: AbortSignal.timeout.bind(AbortSignal), now: Date.now }

/** Opened with `args`. `answers`: what Friday says to each question, a function to work it out, undefined for none (it's
 * busy); `commands`: what it says to each command, as {status, said}. `serve`: what friday-open --serve does. */
export async function opened(t, { args = [], answers = {}, commands = {}, serve = "exit 0" } = {}) {
  const folder = mkdtempSync(join(tmpdir(), "friday-window-"))
  const [app, root, bin, config] = ["app", "friday-app", "bin", "config"].map((name) => join(folder, name))
  const electron = join(app, "node_modules/electron")
  for (const made of [electron, root, bin, config]) mkdirSync(made, { recursive: true })
  for (const file of readdirSync(join(HERE, ".."))) if (/\.(js|cjs|html|json)$/.test(file)) cpSync(join(HERE, "..", file), join(app, file))
  cpSync(join(HERE, "electron.js"), join(electron, "index.js"))
  writeFileSync(join(electron, "package.json"), '{"name":"electron","type":"module","main":"index.js"}')

  const log = join(folder, "ran.txt")
  writeFileSync(log, "")
  const script = (file, body) => writeFileSync(file, `#!/bin/sh\necho "$(basename "$0") $*" >> "${log}"\n${body}\n`, { mode: 0o755 })
  script(join(root, "friday-open"), serve)
  for (const name of ["systemctl", "busctl"]) script(join(bin, name), "")

  const friday = { answers: { status: { ready: true, timer: null }, now: { current: null, next: null }, notifications: { inbox: true, clock: "12h", events: [], waiting: [] }, settings: {}, ...answers }, commands, asked: [], sent: [] }
  const web = createServer((q, s) => {
    let body = ""
    q.on("data", (d) => (body += d)).on("end", () => {
      const [, , kind, verb] = new URL(q.url, "http://x").pathname.split("/")
      if (kind === "q") friday.asked.push(verb)
      if (kind === "c") friday.sent.push([verb, JSON.parse(body), q.headers["idempotency-key"]])
      const answer = kind === "q" ? friday.answers[verb] : friday.commands[verb] ?? { status: 200, said: { result: {} } }
      const said = typeof answer === "function" ? answer() : answer
      if (said === undefined) return // busy: never, as far as the window waits
      if (kind === "c") s.statusCode = said.status
      s.end(JSON.stringify(kind === "c" ? said.said : said))
    })
  })
  friday.stop = () => (web.closeAllConnections(), web.close())
  await new Promise((r) => web.listen(0, "127.0.0.1", r))
  const port = web.address().port

  const before = { env: { ...process.env }, argv: process.argv }
  Object.assign(process.env, { HOME: folder, XDG_CONFIG_HOME: config, FRIDAY_APP_ROOT: root, FRIDAY_PORT: String(port), PATH: `${bin}:${process.env.PATH}`, XDG_SESSION_TYPE: "x11" })
  delete process.env.FRIDAY_UNIT
  process.argv = [process.execPath, ...args]
  const looks = []
  globalThis.setInterval = (...asked) => { // left so after the test: one its window begins late holds nothing open
    const look = clocks.setInterval(...asked).unref()
    looks.push(look)
    return look
  }
  AbortSignal.timeout = (ms) => clocks.timeout(ms / FASTER)
  t.after(() => {
    looks.forEach(clearInterval)
    friday.stop()
    AbortSignal.timeout = clocks.timeout
    Date.now = clocks.now
    process.argv = before.argv
    for (const name of Object.keys(process.env)) if (!(name in before.env)) delete process.env[name]
    Object.assign(process.env, before.env, { FRIDAY_PORT: "1" }) // a last look finds nothing, and never your own Friday
    rmSync(folder, { recursive: true, force: true })
  })

  const desk = await import(pathToFileURL(join(electron, "index.js")))
  await import(pathToFileURL(join(app, "main.js")))
  const { did } = desk
  return {
    friday, did, electron: desk,
    ran: () => readFileSync(log, "utf8").split("\n").filter(Boolean),
    /** The top bar's menu, a label a line. */
    menu: () => did.menu.filter((i) => i.label).map((i) => i.label),
    press: (label, nth = 0) => did.menu.filter((i) => i.label === label)[nth].click(),
    bar: (menu, label) => did.bar.find((m) => m.label === menu).submenu.find((i) => i.label === label).click(),
    /** A look at Friday, as every five seconds; done once it has asked, or given up. */
    look: async () => {
      desk.nativeTheme.emit("updated")
      await wait(1200)
    },
    here: () => did.handlers["friday:here"]({ senderFrame: { url: `http://127.0.0.1:${port}/` } }),
    download: (item) => desk.session.defaultSession.emit("will-download", {}, item),
    later: (ms) => (Date.now = () => clocks.now() + ms),
    login: join(config, "autostart/friday-window.desktop"),
    exists: existsSync,
  }
}
