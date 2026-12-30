#!/usr/bin/env node
// Your devices in step, in real Chromes (change 1): a laptop, a phone and a tablet, each a browser of its own with a week
// of its own, and the page and the postbox served from this computer. What must hold: a device joins with nine words or by a code,
// all show the same week and the same plan, what's changed without internet is on all of them after, and the postbox
// can't read any of it. Then one is renamed, one leaves, and one is removed, with nothing of Friday's left on it.
//
//   node web/e2e/in-step.mjs [--shots DIR]
//
// Exit 0: all held; 1: something didn't. Build web/dist-page first.
import { readdirSync, readFileSync } from "node:fs"
import path from "node:path"
import { evaluate, openChrome, wait } from "../scripts/browser.mjs"
import { invite, onePlan } from "./devices.mjs"
import { SIZE, finish, person, picture, serveFiles, step, tenInTheMorning } from "./page.mjs"

const { base, asked, folder, openOnline, closeOnline } = await serveFiles()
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
async function begin(tab, at = "/") {
  await tab.open(at)
  await tab.shows("Before you start, read Friday's terms", 5_000)
  await tab.click("Accept")
}
const laptop = await device("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/146.0 Safari/537.36")
const phone = await device("Mozilla/5.0 (iPhone; CPU iPhone OS 20_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari/604.1", PHONE)
let nine = "", tablet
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
  closeOnline()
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
  await openOnline()
  await laptop.shows("In step", 70_000)
  await onePlan([laptop, phone], ["History essay", "lab report", "call the bank", "water the plants"], 120_000)
})
await step("a tablet with to-dos of its own joins by the code, and brings them", async () => {
  tablet = await device("Mozilla/5.0 (Linux; Android 16; SM-X200) AppleWebKit/537.36 Chrome/146.0 Safari/537.36")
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
  await tablet.click("Join and bring it")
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
/** One of the devices' cards, open on `tab`. */
async function card(tab, name) {
  await tab.open("/settings/devices")
  await tab.click(name)
  await tab.shows("Name")
}
await step("each says when the others were last heard from, and one is renamed on all of them", async () => {
  await card(laptop, "iPhone")
  await laptop.shows("Last heard")
  await picture(laptop, "devices-card")
  await laptop.until(`(() => { const box = document.querySelector('[role="dialog"] input'); box?.focus(); box?.select(); return !!box })()`, "the box for its name")
  await laptop.page("Input.insertText", { text: "Old iPhone" })
  await laptop.click("Done")
  await laptop.shows("Old iPhone")
  await tablet.open("/settings/devices")
  await tablet.shows("Old iPhone", 40_000)
  await laptop.shows("In step, just now", 70_000)
  await picture(laptop, "devices-list")
})
await step("the tablet leaves, and each side goes on with its week", async () => {
  await card(tablet, "This tablet")
  await picture(tablet, "devices-leaving")
  await tablet.click("Leave the others")
  await tablet.shows("This tablet is on its own now, with the week it had.", 20_000)
  await laptop.open("/todo")
  await laptop.add("water the garden due sunday ~10m")
  await phone.open("/todo")
  await phone.shows("water the garden", 30_000)
  await tablet.open("/todo")
  await tablet.shows("return the books")
  await wait(5_000)
  if (await evaluate(tablet.page, `document.body.innerText.includes("water the garden")`)) throw new Error("it hears of what's changed still")
  await laptop.open("/settings/devices")
  await laptop.shows("Old iPhone")
  if (await evaluate(laptop.page, `document.body.innerText.includes("Android tablet")`)) throw new Error("the tablet is listed still")
})
/** All that this browser has on its disk for Friday's page, as text. */
const onDisk = (tab) => evaluate(tab.page, `(async () => {
  const all = [], text = async (file) => new TextDecoder("latin1").decode(await file.arrayBuffer())
  const into = async (folder) => { for await (const one of folder.values()) one.kind === "file" ? all.push(await text(await one.getFile())) : await into(one) }
  await into(await navigator.storage.getDirectory())
  for (const name of await caches.keys()) if (name === "friday-data") for (const asked of await (await caches.open(name)).keys()) all.push(asked.url + await (await caches.match(asked)).text())
  return [JSON.stringify({ ...localStorage }), JSON.stringify({ ...sessionStorage }), ...all].join("\\n")
})()`)
await step("the phone is removed, and nothing of Friday's is left on it", async () => {
  if (!(await onDisk(phone)).includes("History essay")) throw new Error("this check can't see what's on the disk")
  await phone.open("/todo")
  await card(laptop, "Old iPhone")
  await laptop.click("Remove this device")
  await laptop.shows("Everything Friday has on it is erased")
  await picture(laptop, "devices-removing")
  await laptop.click("Remove and erase it")
  await laptop.shows("Old iPhone was removed.", 20_000)
  await picture(laptop, "devices-gone")
  await phone.shows("This phone was removed", 40_000)
  await phone.page("Emulation.setDeviceMetricsOverride", PHONE)
  await picture(phone, "devices-removed")
  const left = await onDisk(phone)
  for (const said of ["essay", "Statistics", "lab report", "water the", "Windows computer's"]) if (left.includes(said)) throw new Error(`it has "${said}" on it still`)
  await laptop.open("/todo")
  await laptop.shows("water the garden")
})
await step("and it joins again from there, with nine new words", async () => {
  await phone.click("Join with nine words")
  const again = await invite(laptop)
  await phone.until(`(() => { const box = document.querySelector('input[placeholder^="Type its nine words"]'); box?.focus(); return !!box })()`, "the box for the words")
  await phone.page("Input.insertText", { text: again })
  await phone.shows("This joins Windows computer.", 20_000)
  await phone.click("Join")
  await onePlan([laptop, phone], ["water the garden"], 60_000)
  for (const tab of [laptop, phone]) { // the essay, due Friday, may be planned for next week by now
    await tab.open("/todo")
    for (const all of ["History essay", "lab report", "water the garden"]) await tab.shows(all)
  }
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
