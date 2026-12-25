#!/usr/bin/env node
// Friday with no server, in a real Chrome (change 1): the page build (`vite build --mode page`) from a server of plain
// files and nothing else, used as a person would. What must hold: your week is there again after a reload, in another
// tab, when the tab that ran Friday closes, and with no internet at all.
//
//   node web/e2e/in-page.mjs [--shots DIR]
//
// Exit 0: all held; 1: something didn't. Build web/dist-page first.
import { existsSync, readFileSync, writeFileSync } from "node:fs"
import { createServer } from "node:http"
import path from "node:path"
import { CLICK, REPO, evaluate, load, openChrome, wait } from "../scripts/browser.mjs"

const DIST = path.join(REPO, "web/dist-page")
const KINDS = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".wasm": "application/wasm", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" }
const shots = process.argv.includes("--shots") ? process.argv[process.argv.indexOf("--shots") + 1] : null

let missing = "" // a file the server hasn't got just now
const asked = [] // what the page asked its server for that isn't a file it has
const files = createServer((request, answer) => {
  const { pathname } = new URL(request.url, "http://here")
  const file = path.join(DIST, pathname === "/" ? "index.html" : pathname)
  if (pathname === missing) return answer.writeHead(404).end()
  if (!file.startsWith(DIST) || !existsSync(file)) {
    if (pathname !== "/favicon.ico") asked.push(pathname)
    return answer.writeHead(404).end()
  }
  answer.writeHead(200, { "content-type": KINDS[path.extname(file)] ?? "application/octet-stream" }).end(readFileSync(file))
})

const SIZE = { width: 1280, height: 860, deviceScaleFactor: 1, mobile: false }

/** A tab, and what a person does in it. */
async function person(tab) {
  const { page } = tab
  await page("Emulation.setDeviceMetricsOverride", SIZE)
  const until = async (expression, said, ms = 10_000) => {
    for (let end = Date.now() + ms; Date.now() < end; await wait(100)) if (await evaluate(page, expression).catch(() => false)) return
    throw new Error(`waited ${ms / 1000}s for ${said}; the page says: ${await evaluate(page, "document.body.innerText.slice(0, 300)")}`)
  }
  const shows = (words, ms) => until(`document.body.innerText.replace(/\\s+/g, " ").includes(${JSON.stringify(words)})`, `"${words}"`, ms)
  const click = (name) => until(CLICK(name), `a button "${name}"`)
  const type = async (words) => {
    await page("Input.insertText", { text: words })
    for (const kind of ["keyDown", "keyUp"]) await page("Input.dispatchKeyEvent", { type: kind, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: kind === "keyDown" ? "\r" : undefined })
  }
  const add = async (words) => {
    await click("Due") // the list with its box at the top
    await until(`(() => { const box = [...document.querySelectorAll("textarea, input")].find((b) => /to-do|way you/i.test(b.placeholder + b.getAttribute("aria-label"))); box?.focus(); return !!box })()`, "the box to add a to-do")
    await type(words)
  }
  return { ...tab, until, shows, click, type, add, open: (route) => load(page, `${base}/?look=${++looks}#${route}`) }
}

let base = ""
let looks = 0
await new Promise((ready) => files.listen(0, "127.0.0.1", ready))
base = `http://127.0.0.1:${files.address().port}`
const chrome = await openChrome()
const picture = async (tab, name) => shots && writeFileSync(path.join(shots, `${name}.png`), Buffer.from((await tab.page("Page.captureScreenshot", { format: "png" })).data, "base64"))
let failed = 0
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
})
await step("the second tab goes on when the first closes", async () => {
  await first.end()
  await second.add("buy milk due sunday ~20m")
  await second.shows("buy milk")
})
await step("opens with no internet, everything still there", async () => {
  await second.page("Network.enable")
  await second.until(`navigator.serviceWorker.ready.then(() => !!navigator.serviceWorker.controller)`, "the files to be kept for offline", 30_000)
  await new Promise((stopped) => (files.close(stopped), files.closeAllConnections()))
  await second.open("/todo")
  for (const words of ["essay", "lab report", "call home", "buy milk"]) await second.shows(words)
  await second.add("read chapter 3 due monday ~40m")
  await second.shows("read chapter 3")
})
await step("asked for nothing but its own files", async () => {
  if (asked.length) throw new Error(`it asked for ${[...new Set(asked)].join(", ")}`)
})
chrome.close()
files.close()
console.log(failed ? `${failed} didn't hold` : "everything held")
process.exit(failed ? 1 : 0)
