// A Friday with no server, for the checks that use one as a person would (in-page.mjs, in-step.mjs): the page build from
// a server of plain files, the time it is there, and what a person does in a tab. Build web/dist-page first.
import { existsSync, readFileSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import path from "node:path"
import { CLICK, REPO, evaluate, load, wait } from "../scripts/browser.mjs"

const DIST = path.join(REPO, "web/dist-page")
const KINDS = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".wasm": "application/wasm", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" }
export const shots = process.argv.includes("--shots") ? process.argv[process.argv.indexOf("--shots") + 1] : null

/** The server. `there.missing`: a file it hasn't got just now; `there.later`: how much later than it was the version it
 * has was made; `asked`: what it was asked for that isn't a file it has. `post`: says where the postbox is. */
export async function serveFiles({ post } = {}) {
  const there = { missing: "", later: 0 }
  const asked = []
  const files = createServer(async (request, answer) => {
    const { pathname } = new URL(request.url, "http://here")
    if (post && pathname.startsWith("/post/")) return passedOn(post, request, answer)
    const file = path.join(DIST, pathname === "/" ? "index.html" : pathname)
    if (pathname === there.missing) return answer.writeHead(404).end()
    if (!file.startsWith(DIST) || !existsSync(file)) {
      if (pathname !== "/favicon.ico") asked.push(pathname)
      return answer.writeHead(404).end()
    }
    const bytes = readFileSync(file)
    const kind = { "content-type": KINDS[path.extname(file)] ?? "application/octet-stream" }
    answer.writeHead(200, kind).end(/\/worker-[^/]*\.js$/.test(file) ? made(bytes.toString(), there.later) : bytes)
  })
  await new Promise((ready) => files.listen(0, "127.0.0.1", ready))
  return { there, asked, base: `http://127.0.0.1:${files.address().port}`, close: () => new Promise((stopped) => (files.close(stopped), files.closeAllConnections())) }
}
async function passedOn(post, request, answer) {
  const parts = []
  for await (const part of request) parts.push(part)
  const { authorization } = request.headers
  const said = await fetch(`${post()}${request.url}`, { method: request.method, headers: { authorization }, ...(parts.length && { body: Buffer.concat(parts) }) }).catch(() => null)
  if (!said) return request.socket.destroy() // as with no internet
  answer.writeHead(said.status, { "content-type": said.headers.get("content-type") ?? "" }).end(Buffer.from(await said.arrayBuffer()))
}
/** The worker as a version made that much later. */
function made(code, later) {
  if (code.match(/built:\s*(\d{13}|[\d.]+e\d+)\b/g)?.length !== 1) throw new Error("the worker doesn't say when it was made")
  return code.replace(/(built:\s*)(\d{13}|[\d.]+e\d+)\b/, (_, is, when) => is + (Number(when) + later))
}

/** Where it's between 10 and 11 in the morning now, so the day it plans has as much room whenever this runs. */
export function tenInTheMorning() {
  const east = ((10 - new Date().getUTCHours() + 36) % 24) - 12
  return `Etc/GMT${east > 0 ? "-" : "+"}${Math.abs(east)}` // these are named the other way round: GMT-3 is 3 hours east
}
export const SIZE = { width: 1280, height: 860, deviceScaleFactor: 1, mobile: false }

let looks = 0
/** A tab, and what a person does in it. */
export async function person(tab, base) {
  const { page } = tab
  await page("Emulation.setDeviceMetricsOverride", SIZE)
  const until = async (expression, said, ms = 10_000) => {
    for (let end = Date.now() + ms; Date.now() < end; await wait(100)) if (await evaluate(page, expression).catch(() => false)) return
    throw new Error(`waited ${ms / 1000}s for ${said}; at ${await evaluate(page, "location.hash")} the page says: ${await evaluate(page, "document.body.innerText.slice(0, 300)")}`)
  }
  const shows = (words, ms) => until(`document.body.innerText.replace(/\\s+/g, " ").includes(${JSON.stringify(words)})`, `"${words}"`, ms)
  const click = (name) => until(CLICK(name), `a button "${name}"`)
  const type = async (words) => {
    await page("Input.insertText", { text: words })
    for (const kind of ["keyDown", "keyUp"]) await page("Input.dispatchKeyEvent", { type: kind, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: kind === "keyDown" ? "\r" : undefined })
  }
  /** By Friday's own account nothing went wrong so far (Settings, Advanced, Diagnose), or what did, with its detail. */
  const nothingWrong = async () => {
    await evaluate(page, `location.hash = "#/settings/advanced"`)
    await until(`document.body.innerText.includes("Nothing has gone wrong") || !!document.querySelector('[aria-label="What went wrong"] button')`, "Diagnose")
    if (await evaluate(page, `document.body.innerText.includes("Nothing has gone wrong")`)) return
    await evaluate(page, `document.querySelector('[aria-label="What went wrong"] button').click()`)
    await until(`!!document.querySelector('[aria-label="What went wrong"] pre')`, "what went wrong")
    throw new Error(await evaluate(page, `document.querySelector('[aria-label="What went wrong"]').innerText`))
  }
  /** Counts the full plans that arrive from now on (window.plans), as Friday tells its tabs of them. */
  const hearPlans = () => evaluate(page, `(window.plans = 0), (window.between = new BroadcastChannel("friday")), (window.between.onmessage = ({ data }) => data.told?.event === "plan.changed" && window.plans++), true`)
  const add = async (words) => {
    await click("Due") // the list with its box at the top
    await until(`(() => { const box = [...document.querySelectorAll("textarea, input")].find((b) => /to-do|way you/i.test(b.placeholder + b.getAttribute("aria-label"))); box?.focus(); return !!box })()`, "the box to add a to-do")
    await type(words)
  }
  /** A finger down at a point, held `rest` ms, moved by (dx, dy) and lifted. */
  const finger = async ({ x, y }, dx, dy, rest = 0) => {
    const touch = (type, px, py) => page("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x: px, y: py }] })
    await touch("touchStart", x, y)
    await wait(rest)
    for (let n = 1; n <= 8; n++) await touch("touchMove", x + (dx * n) / 8, y + (dy * n) / 8), await wait(16)
    await touch("touchEnd")
  }
  /** The middle of the first thing the page has by that selector. */
  const middle = (selector) => evaluate(page, `(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 } })()`)
  const mine = { ...tab, until, shows, click, type, add, hearPlans, nothingWrong, finger, middle, open: (route) => load(page, `${base}/?look=${++looks}#${route}`) }
  people.push(mine)
  return mine
}

export const picture = async (tab, name) => shots && writeFileSync(path.join(shots, `${name}.png`), Buffer.from((await tab.page("Page.captureScreenshot", { format: "png" })).data, "base64"))
let failed = 0
const people = [] // whose tabs are pictured when a step fails
export async function step(name, run) {
  if (failed) return console.log(`  not tried  ${name}`) // each goes on from the one before
  const since = Date.now()
  try {
    await run()
    console.log(`  held    ${name} (${((Date.now() - since) / 1000).toFixed(1)}s)`)
  } catch (e) {
    failed++
    console.log(`  FAILED  ${name}: ${e.message}`)
    for (const [i, tab] of people.entries()) {
      await picture(tab, `failed-tab-${i + 1}`).catch(() => undefined)
      console.log(`    boxes: ${await evaluate(tab.page, `[...document.querySelectorAll("textarea, input")].map((b) => b.placeholder + "/" + b.getAttribute("aria-label")).join(" | ")`).catch(() => "")}`)
    }
  }
}


/** How it went, and the end of it. */
export function finish() {
  console.log(failed ? `${failed} didn't hold` : "everything held")
  process.exit(failed ? 1 : 0)
}
