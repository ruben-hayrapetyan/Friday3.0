#!/usr/bin/env node
// Your devices in step, in real Chromes (change 1): a laptop, a phone and a tablet, each a browser of its own with a week
// of its own, and a postbox between them on this computer. What must hold: a device joins with nine words or by a code,
// all show the same week and the same plan, what's changed without internet is on all of them after, and the postbox
// can't read any of it.
//
//   node web/e2e/in-step.mjs [--shots DIR]
//
// Exit 0: all held; 1: something didn't. Build web/dist-page first.
import { spawn } from "node:child_process"
import { mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs"
import { createServer } from "node:net"
import { tmpdir } from "node:os"
import path from "node:path"
import { REPO, ended, evaluate, openChrome, wait } from "../scripts/browser.mjs"
import { SIZE, finish, person, picture, serveFiles, step, tenInTheMorning } from "./page.mjs"

const folder = mkdtempSync(path.join(tmpdir(), "friday-postbox-"))
const port = await new Promise((said) => {
  const free = createServer().listen(0, "127.0.0.1", () => {
    const { port } = free.address()
    free.close(() => said(port))
  })
})
const post = `http://127.0.0.1:${port}`
let postbox
async function openPostbox() {
  postbox = spawn("uv", ["run", "--frozen", "--quiet", "python", "-m", "friday.devices.postbox", "--data", folder, "--port", String(port)], { cwd: REPO, stdio: "inherit", detached: true })
  for (let end = Date.now() + 20_000; Date.now() < end; await wait(100)) if (await fetch(`${post}/post/letters`).then(() => true, () => false)) return
  throw new Error("the postbox didn't open")
}
process.on("exit", () => (ended(postbox), rmSync(folder, { recursive: true, force: true })))
await openPostbox()

const { base, asked } = await serveFiles({ post: () => post })
const PHONE = { width: 390, height: 844, deviceScaleFactor: 2, mobile: true }
const browsers = []
/** A device: a Chrome with a profile of its own. */
async function device(agent, size = SIZE) {
  const chrome = await openChrome({ zone: tenInTheMorning() })
  browsers.push(chrome)
  const tab = await person(await chrome.newTab(), base)
  await tab.page("Emulation.setUserAgentOverride", { userAgent: agent })
  await tab.page("Emulation.setDeviceMetricsOverride", size)
  return tab
}
/** The week's blocks, each with its times, as the calendar of a wide window has them. */
async function week(tab) {
  await tab.page("Emulation.setDeviceMetricsOverride", SIZE)
  return evaluate(tab.page, `[...document.querySelectorAll("[data-block-key]")].map((b) => b.innerText.replace(/\\s+/g, " ").trim()).sort().join(" | ")`)
}
/** All show one plan, and it has all of `words` in it. */
async function onePlan(tabs, words, ms = 60_000) {
  for (const tab of tabs) await evaluate(tab.page, `location.hash = "#/"`)
  let weeks = []
  for (let end = Date.now() + ms; Date.now() < end; await wait(250)) {
    weeks = await Promise.all(tabs.map(week))
    if (new Set(weeks).size === 1 && words.every((w) => weeks[0].includes(w))) return weeks[0]
  }
  throw new Error(`no one plan with ${words.join(", ")}:\n      ${weeks.join("\n      ")}`)
}
const words = (tab) => evaluate(tab.page, `[...document.querySelectorAll('[aria-label="Nine words"] li')].map((li) => li.textContent).join(" ")`)
async function begin(tab, at = "/") {
  await tab.open(at)
  await tab.shows("Before you start, read Friday's terms", 5_000)
  await tab.click("Accept")
}
async function invite(tab) {
  await tab.open("/settings/devices")
  await tab.shows("Add a device")
  await tab.page("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }) // the morning's brief
  await tab.click("Add a device")
  await tab.shows("Good once, for 15 minutes.")
  return words(tab)
}

const laptop = await device("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/146.0 Safari/537.36")
const phone = await device("Mozilla/5.0 (iPhone; CPU iPhone OS 20_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari/604.1", PHONE)
let nine = ""
await step("a laptop with a week of its own", async () => {
  await begin(laptop)
  await laptop.shows("What's on your plate?")
  for (const line of ["Statistics MWF 10-10:50", "History essay 3h due Friday"]) await laptop.type(line)
  await laptop.until(`!![...document.querySelectorAll("button:enabled")].find((b) => b.textContent === "Plan my week")`, "Plan my week to press")
  await laptop.click("Plan my week")
  await laptop.click("End the tour")
  await onePlan([laptop], ["History essay"])
})
await step("adds a device: nine words, and a code", async () => {
  nine = await invite(laptop)
  if (nine.split(" ").length !== 9) throw new Error(`the words are: ${nine}`)
  await picture(laptop, "devices-adding")
})
await step("a new phone joins with them in its first minute", async () => {
  await begin(phone)
  await phone.shows("What's on your plate?")
  await phone.click("Already use Friday on another device?")
  await phone.until(`(() => { const box = document.querySelector('input[placeholder^="Type its nine words"]'); box?.focus(); return !!box })()`, "the box for the words")
  await phone.page("Input.insertText", { text: nine.toUpperCase() })
  await phone.shows("This joins Windows computer.", 20_000)
  await picture(phone, "devices-joining")
  await phone.click("Join")
  await phone.shows("You're in step", 20_000)
  await laptop.shows("iPhone joined.")
  await laptop.shows("In step")
  await picture(laptop, "devices-joined")
})
await step("the phone has the laptop's week and its plan", async () => {
  await phone.shows("This week").catch(() => undefined)
  await onePlan([laptop, phone], ["History essay"], 30_000)
  await phone.page("Emulation.setDeviceMetricsOverride", PHONE)
  await picture(phone, "devices-week")
})
let took = 0
await step("what's added on one is on the other in seconds, in one plan", async () => {
  await phone.page("Emulation.setDeviceMetricsOverride", SIZE)
  await phone.open("/todo")
  await phone.add("lab report due sunday 5pm ~1h")
  const since = Date.now()
  await laptop.open("/todo")
  await laptop.shows("lab report")
  took = Date.now() - since
  await onePlan([laptop, phone], ["History essay", "lab report"])
})
if (took) console.log(`          it was there in ${(took / 1000).toFixed(1)}s`)
await step("changed on both with no internet, both have all of it once there is", async () => {
  ended(postbox)
  await laptop.open("/todo")
  await phone.open("/todo")
  await laptop.add("call the bank due sunday ~15m")
  await phone.add("water the plants due sunday ~15m")
  for (const [tab, mine, not] of [[laptop, "call the bank", "water the plants"], [phone, "water the plants", "call the bank"]]) {
    await tab.shows(mine)
    if (await evaluate(tab.page, `document.body.innerText.includes("${not}")`)) throw new Error("it's there with no postbox")
  }
  await laptop.open("/settings/devices")
  await laptop.shows("Waiting for the internet", 30_000)
  await openPostbox()
  await laptop.shows("In step", 70_000)
  await onePlan([laptop, phone], ["History essay", "lab report", "call the bank", "water the plants"], 120_000)
})
await step("a tablet with to-dos of its own joins by the code, and brings them", async () => {
  const tablet = await device("Mozilla/5.0 (Linux; Android 16; SM-X200) AppleWebKit/537.36 Chrome/146.0 Safari/537.36")
  await begin(tablet)
  await tablet.shows("What's on your plate?")
  await tablet.click("Skip")
  await tablet.click("End the tour")
  await tablet.open("/todo")
  await tablet.add("buy strings due sunday ~20m")
  await tablet.shows("buy strings")
  await tablet.open(`/join/${(await invite(phone)).replaceAll(" ", "-")}`)
  await tablet.shows("This joins iPhone. There is 1 to-do on this tablet already.", 20_000)
  if ((await evaluate(tablet.page, "location.href")).includes(nine.split(" ")[0] + "-")) throw new Error("the words stay in the address")
  await tablet.click("Join and bring them")
  await tablet.shows("You're in step")
  await tablet.shows("Windows computer")
  await onePlan([laptop, phone, tablet], ["History essay", "lab report", "buy strings"], 120_000)
  await tablet.nothingWrong()
})
await step("a reload, and it's in step still", async () => {
  for (const tab of [laptop, phone]) await tab.open("/settings/devices")
  await laptop.shows("Android tablet")
  await laptop.open("/todo")
  await laptop.add("return the books due sunday ~10m")
  await phone.open("/todo")
  await phone.shows("return the books", 20_000)
})
await step("nothing went wrong, by each one's own account", async () => {
  for (const tab of [laptop, phone]) await tab.nothingWrong()
})
await step("the postbox can't read any of it", async () => {
  const kept = readdirSync(folder).map((f) => readFileSync(path.join(folder, f), "latin1")).join("")
  if (kept.length < 10_000) throw new Error(`it has only ${kept.length} bytes`)
  for (const said of ["essay", "Statistics", "iPhone", "strings", nine.split(" ")[0]]) if (kept.includes(said)) throw new Error(`it has "${said}" in it`)
  if (asked.length) throw new Error(`the site was asked for ${[...new Set(asked)].join(", ")}`)
})
for (const chrome of browsers) chrome.close()
finish()
