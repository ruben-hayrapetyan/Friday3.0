#!/usr/bin/env node
// Friday with no server, in a real Chrome (change 1): the page build (`vite build --mode page`) from a server of plain
// files and nothing else, used as a person would. What must hold: your week is there again after a reload, in another
// tab, when the tab that ran Friday closes, and with no internet at all.
//
//   node web/e2e/in-page.mjs [--shots DIR]
//
// Exit 0: all held; 1: something didn't. Build web/dist-page first.
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import { tmpdir } from "node:os"
import path from "node:path"
import { CLICK, REPO, evaluate, load, openChrome, wait } from "../scripts/browser.mjs"

const DIST = path.join(REPO, "web/dist-page")
const KINDS = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".wasm": "application/wasm", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" }
const shots = process.argv.includes("--shots") ? process.argv[process.argv.indexOf("--shots") + 1] : null

let missing = "" // a file the server hasn't got just now
let later = 0 // how much later than it was the version the server has was made
const asked = [] // what the page asked its server for that isn't a file it has
const files = createServer((request, answer) => {
  const { pathname } = new URL(request.url, "http://here")
  const file = path.join(DIST, pathname === "/" ? "index.html" : pathname)
  if (pathname === missing) return answer.writeHead(404).end()
  if (!file.startsWith(DIST) || !existsSync(file)) {
    if (pathname !== "/favicon.ico") asked.push(pathname)
    return answer.writeHead(404).end()
  }
  const bytes = readFileSync(file)
  const kind = { "content-type": KINDS[path.extname(file)] ?? "application/octet-stream" }
  answer.writeHead(200, kind).end(/\/worker-[^/]*\.js$/.test(file) ? made(bytes.toString(), later) : bytes)
})
/** The worker as a version made that much later. */
function made(code, later) {
  if (code.match(/built:\s*(\d{13}|[\d.]+e\d+)\b/g)?.length !== 1) throw new Error("the worker doesn't say when it was made")
  return code.replace(/(built:\s*)(\d{13}|[\d.]+e\d+)\b/, (_, is, when) => is + (Number(when) + later))
}

const SIZE = { width: 1280, height: 860, deviceScaleFactor: 1, mobile: false }

/** A tab, and what a person does in it. */
async function person(tab) {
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
  return { ...tab, until, shows, click, type, add, hearPlans, nothingWrong, finger, middle, open: (route) => load(page, `${base}/?look=${++looks}#${route}`) }
}

let base = ""
let looks = 0
await new Promise((ready) => files.listen(0, "127.0.0.1", ready))
base = `http://127.0.0.1:${files.address().port}`
/** Where it's between 10 and 11 in the morning now, so the day it plans has as much room whenever this runs. */
function tenInTheMorning() {
  const east = ((10 - new Date().getUTCHours() + 36) % 24) - 12
  return `Etc/GMT${east > 0 ? "-" : "+"}${Math.abs(east)}` // these are named the other way round: GMT-3 is 3 hours east
}
const chrome = await openChrome({ zone: tenInTheMorning() })
const picture = async (tab, name) => shots && writeFileSync(path.join(shots, `${name}.png`), Buffer.from((await tab.page("Page.captureScreenshot", { format: "png" })).data, "base64"))
let failed = 0
let took = "" // the full plan
async function step(name, run) {
  if (failed) return console.log(`  not tried  ${name}`) // each goes on from the one before
  const since = Date.now()
  try {
    await run()
    console.log(`  held    ${name} (${((Date.now() - since) / 1000).toFixed(1)}s)`)
  } catch (e) {
    failed++
    console.log(`  FAILED  ${name}: ${e.message}`)
    for (const [i, tab] of [first, second].entries()) {
      if (!tab) continue
      await picture(tab, `failed-tab-${i + 1}`).catch(() => undefined)
      console.log(`    boxes: ${await evaluate(tab.page, `[...document.querySelectorAll("textarea, input")].map((b) => b.placeholder + "/" + b.getAttribute("aria-label")).join(" | ")`).catch(() => "")}`)
    }
  }
}

const first = await person(await chrome.newTab())
let second
await step("says so when it didn't load all the way, and tries again", async () => {
  missing = "/friday.zip"
  await first.open("/")
  await first.shows("Friday didn't load all the way. Check your internet, then try again.")
  await picture(first, "not-loaded")
  missing = ""
  await first.click("Try again")
})
await step("the first time, its terms and the box are there while it loads", async () => {
  await first.shows("Before you start, read Friday's terms", 1_500)
  await first.click("Accept")
  await first.shows("Friday is loading: type away", 1_000)
  for (const line of ["Statistics MWF 10-10:50", "History essay 3h due Friday", "Study group 7-9"]) await first.type(line)
  await picture(first, "loading")
  await first.shows("Which day is Study group?")
  await first.shows("Statistics Mon, Wed, Fri, 10–10:50am")
  await picture(first, "plate")
  await first.page("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true })
  await picture(first, "plate-phone")
  await first.page("Emulation.setDeviceMetricsOverride", SIZE)
  await first.click("Tuesday")
  await first.until(`!![...document.querySelectorAll("button:enabled")].find((b) => b.textContent === "Plan my week")`, "Plan my week to press")
  await first.click("Plan my week")
})
await step("your week is there, with what you wrote", async () => {
  await first.shows("Your classes, events, meals and sleep")
  await first.click("End the tour")
  await first.shows("This week")
  await first.shows("Statistics")
  await picture(first, "week")
})
await step("a to-do you add has a time at once, and is there after a reload", async () => {
  await first.open("/todo")
  await first.add("essay due sunday 5pm ~2h")
  await first.shows("essay")
  await first.open("/todo")
  await first.shows("essay")
  await first.open("/")
  await first.until(`!![...document.querySelectorAll("[data-block-key]")].find((b) => b.innerText.includes("essay"))`, "a time for the essay on the calendar")
  await picture(first, "planned")
})
await step("a full plan is made of it, and the page answers meanwhile", async () => {
  await first.open("/todo")
  await first.hearPlans()
  await first.until("window.plans === 1", "the plan it makes as it opens", 60_000)
  await first.add("read chapter 2 due sunday ~1h")
  const since = Date.now()
  let slowest = 0
  while (!(await evaluate(first.page, "window.plans > 1"))) {
    if (Date.now() - since > 60_000) throw new Error("no full plan in a minute")
    for (const [at, words] of [["/insights", "How long things really take"], ["/settings/appearance", "Changes apply right away"], ["/todo", "read chapter 2"]]) {
      const asked = Date.now()
      await evaluate(first.page, `location.hash = "#${at}"`)
      await first.shows(words)
      slowest = Math.max(slowest, Date.now() - asked)
      await wait(150) // Chrome stops turning pages for one that does it hundreds of times in seconds
    }
  }
  took = `the plan came ${((Date.now() - since) / 1000).toFixed(1)}s after the to-do; the slowest page meanwhile ${slowest} ms`
  if (slowest > 1500) throw new Error(took)
  await evaluate(first.page, `location.hash = "#/"`)
  await first.until(`!!document.querySelector("[data-block-key]") && !document.body.innerText.includes("Replanning")`, "the new plan on the calendar")
  if (await evaluate(first.page, `document.body.innerText.includes("couldn't make")`)) throw new Error("it says no plan could be made")
})
if (took) console.log(`          ${took}`)
await step("What if plans what you'd try, the page answering meanwhile, and keeps none of it", async () => {
  await first.open("/")
  await first.until(`!!document.querySelector("[data-block-key]")`, "something on the calendar")
  const press = (starts) => first.until(`(() => { const b = [...document.querySelectorAll("button:enabled, [role=menuitem]")].find((b) => (b.getAttribute("aria-label") ?? b.innerText).trim().startsWith(${JSON.stringify(starts)}) && b.getClientRects().length); b?.click(); return !!b })()`, `"${starts}" to press`)
  await press("Plan")
  await press("What if")
  await first.until(`(() => { const box = document.querySelector('[aria-label="Something to try"]'); box?.focus(); return !!box })()`, "the box to try things in")
  await first.type("write speech due sunday ~2h")
  await first.until(`/\\b(Fits|Tight|Late)\\b/.test(document.querySelector('[role=group][aria-label="What if"]')?.innerText ?? "")`, "how it lands", 60_000)
  await first.shows("write speech")
  await picture(first, "what-if")
  await press("Discard")
  await first.open("/todo")
  await first.shows("read chapter 2")
  if (await evaluate(first.page, `document.body.innerText.includes("write speech")`)) throw new Error("what was only tried was kept")
  await first.nothingWrong()
})
await step("on a phone: tabs, a finger turns the day or scrolls it, held it carries a block, and + adds", async () => {
  await first.page("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true })
  await first.page("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 1 })
  await first.open("/")
  const chosen = (n) => `[...document.querySelectorAll(".ph-strip button")].findIndex((b) => b.getAttribute("aria-pressed") === "true") === ${n}`
  const scrolled = `document.querySelector(".fr-panel").scrollTop`
  await first.until(chosen(0), "today chosen in the strip")
  await first.until(`!!document.querySelector("[data-block-key]")`, "something on the calendar")
  await wait(600)
  const was = await evaluate(first.page, scrolled)
  await first.finger({ x: 200, y: 600 }, 0, was > 100 ? 150 : -150)
  await first.until(`Math.abs(${scrolled} - ${was}) > 60`, "a finger up or down to scroll the hours")
  if (!(await evaluate(first.page, chosen(0)))) throw new Error("scrolling the hours turned the day")
  await first.finger({ x: 320, y: 500 }, -200, 10)
  await first.until(chosen(1), "a finger to the left to turn to tomorrow")
  await first.finger({ x: 80, y: 500 }, 200, 10)
  await first.until(chosen(0), "a finger to the right to turn back")
  // the essay, wherever it was planned
  for (let n = 0; n < 4 && !(await evaluate(first.page, `!!document.querySelector('[data-block-key^="T"]')`)); n++) await first.finger({ x: 320, y: 500 }, -200, 0), await wait(400)
  await evaluate(first.page, `document.querySelector('[data-block-key^="T"]').scrollIntoView({ block: "center" })`)
  await wait(300)
  const top = `Number.parseFloat(document.querySelector('[data-block-key^="T"]').style.top)`
  const before = await evaluate(first.page, top)
  await first.finger(await first.middle('[data-block-key^="T"]'), 0, 90, 600)
  await first.shows("Pinned") // Friday has it: not only where the finger left it
  await wait(500)
  await first.until(`${top} > ${before} + 40`, "a block held, then drawn down, to be later")
  await picture(first, "phone")
  await first.click("Add")
  await first.until(`!!document.activeElement?.closest(".ph-sheet")`, "the box to type in")
  await first.page("Input.insertText", { text: "Laundry 45m due monday" })
  await first.shows("To-do: Laundry, 45m, due Monday")
  await picture(first, "phone-sheet")
  await first.until(`(() => { const b = document.querySelector(".ph-sheet button:enabled[type=submit]"); b?.click(); return !!b })()`, "Add to press")
  await first.shows("Added Laundry")
  await first.click("More")
  await first.click("Rules")
  await first.shows("Rules and notes")
  await first.page("Emulation.setTouchEmulationEnabled", { enabled: false })
  await first.page("Emulation.setDeviceMetricsOverride", SIZE)
})
await step("says nothing of a Mac, and offers only what a page can do", async () => {
  const pages = ["/", "/todo", "/projects", "/inbox", "/insights", "/insights?tab=sleep", "/insights?tab=meals", "/rules"]
  const sections = ["appearance", "calendars", "tags", "schedule", "repeating", "breaks", "integrations", "shortcuts", "advanced"]
  await first.open("/settings/appearance")
  await first.shows("Appearance")
  const listed = await evaluate(first.page, `[...document.querySelectorAll('[data-tour="settings-nav"] a')].map((a) => a.getAttribute("href").split("/").pop())`)
  if (listed.join() !== sections.join()) throw new Error(`Settings has ${listed.join(", ")}`)
  const NOT_HERE = /\bMac\b|this computer|Ask AI|an AI|[Ii]ntegrations|[Tt]okens?\b|notifications|your phone/g
  const wrong = []
  for (const at of [...pages, ...sections.map((s) => `/settings/${s}`)]) {
    await evaluate(first.page, `location.hash = "#${at}"`)
    await wait(350)
    const words = (await evaluate(first.page, "document.body.innerText")).replaceAll("Friday for Mac and Linux", "").replaceAll("Friday for Mac or Linux", "").replace("Search everything, as on a Mac", "")
    for (const line of words.split("\n")) if (line.match(NOT_HERE)) wrong.push(`${at} says: ${line}`)
  }
  if (wrong.length) throw new Error(wrong.join("\n    "))
})
await step("your week is saved as a file, and comes back from it", async () => {
  const folder = mkdtempSync(path.join(tmpdir(), "friday-saved-"))
  try {
    await first.page("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: folder })
    await first.open("/settings/integrations")
    await first.click("Download")
    let saved
    for (let end = Date.now() + 10_000; !saved && Date.now() < end; await wait(100)) saved = readdirSync(folder).find((f) => /^friday-\d{4}-\d\d-\d\d\.db$/.test(f))
    if (!saved || !readFileSync(path.join(folder, saved)).subarray(0, 15).equals(Buffer.from("SQLite format 3"))) throw new Error(`no backup saved: ${readdirSync(folder)}`)
    await first.open("/todo")
    await first.add("a mistake due sunday ~1h")
    await first.shows("a mistake")
    await first.open("/settings/integrations")
    await first.click("Restore")
    await first.until(`!!document.querySelector('input[aria-label="A backup you downloaded"]')`, "a file to choose")
    const { root } = await first.page("DOM.getDocument")
    const { nodeId } = await first.page("DOM.querySelector", { nodeId: root.nodeId, selector: 'input[aria-label="A backup you downloaded"]' })
    await first.page("DOM.setFileInputFiles", { nodeId, files: [path.join(folder, saved)] })
    await first.shows("since then goes: 1 to-do added")
    await first.click("Restore it")
    await first.shows("Friday is as it was")
    await first.open("/todo")
    await first.shows("essay")
    if (await evaluate(first.page, `document.body.innerText.includes("a mistake")`)) throw new Error("what was done since is still there")
  } finally {
    rmSync(folder, { recursive: true })
  }
})
await step("a second tab shows the same week, and each sees the other's changes", async () => {
  second = await person(await chrome.newTab())
  await second.open("/todo")
  await second.shows("essay")
  await second.add("lab report due monday ~1h")
  await second.shows("lab report")
  await first.open("/todo")
  await first.shows("lab report")
  await second.add("call home due sunday ~15m")
  await first.shows("call home")
  await first.nothingWrong()
})
await step("a newer version opened in another tab takes over, and the older tabs open again", async () => {
  later = 60_000
  for (const tab of [first, second]) await evaluate(tab.page, "window.before = true")
  const third = await person(await chrome.newTab())
  await third.page("Network.enable")
  await third.page("Network.setBypassServiceWorker", { bypass: true }) // straight from the server, as a newer version is
  await third.open("/todo")
  for (const tab of [first, second]) await tab.until("!window.before", "the older page to open again")
  for (const tab of [third, first, second]) for (const words of ["essay", "call home"]) await tab.shows(words)
  await third.add("water the plants due sunday ~10m")
  for (const tab of [third, first, second]) await tab.shows("water the plants")
  await third.end()
  later = 0
  for (const tab of [first, second]) await tab.open("/todo"), await tab.shows("water the plants")
})
await step("the second tab goes on when the first closes", async () => {
  await first.end()
  await second.add("buy milk due sunday ~20m")
  await second.shows("buy milk")
  await second.nothingWrong()
})
await step("opens with no internet, everything still there", async () => {
  await second.page("Network.enable")
  await second.until(`navigator.serviceWorker.ready.then(() => !!navigator.serviceWorker.controller)`, "the files to be kept for offline", 30_000)
  await new Promise((stopped) => (files.close(stopped), files.closeAllConnections()))
  await second.open("/todo")
  for (const words of ["essay", "lab report", "call home", "buy milk"]) await second.shows(words)
  await second.add("read chapter 3 due monday ~40m")
  await second.shows("read chapter 3")
  await second.hearPlans()
  await second.add("read chapter 4 due monday ~40m")
  await second.until("window.plans > 0", "a full plan with no internet", 60_000)
  await second.nothingWrong()
})
await step("asked for nothing but its own files", async () => {
  if (asked.length) throw new Error(`it asked for ${[...new Set(asked)].join(", ")}`)
})
chrome.close()
files.close()
console.log(failed ? `${failed} didn't hold` : "everything held")
process.exit(failed ? 1 : 0)
