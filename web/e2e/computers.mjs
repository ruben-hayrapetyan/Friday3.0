#!/usr/bin/env node
// Two computers with a Friday installed on each, in step, and a phone with only the page (change 1): a laptop three
// weeks into the term, a desktop just set up with the same Google account and a to-do of its own, and a postbox between
// them on this computer. What must hold: each joins from Settings → Devices, what both had is there once, and all three
// show the same week and the same plan.
//
//   node web/e2e/computers.mjs [--shots DIR]
//
// Exit 0: all held; 1: something didn't. Build web/dist and web/dist-page first.
import { evaluate, openChrome, serveSample } from "../scripts/browser.mjs"
import { invite, onePlan, postbox } from "./devices.mjs"
import { finish, person, picture, serveFiles, step } from "./page.mjs"

const { post } = await postbox()
const online = await serveFiles({ post: () => post })
const more = { FRIDAY_PAGE_AT: `${online.base}/` }
const [used, fresh] = await Promise.all([serveSample({ more }), serveSample({ more, ready: false })])
const browsers = []
async function device(agent, base) {
  const chrome = await openChrome({ zone: "America/New_York" })
  browsers.push(chrome)
  const tab = await person(await chrome.newTab(), base)
  await tab.page("Emulation.setUserAgentOverride", { userAgent: agent })
  return tab
}
const laptop = await device("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/146.0 Safari/537.36", used.base)
const desktop = await device("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/146.0 Safari/537.36", fresh.base)
const phone = await device("Mozilla/5.0 (iPhone; CPU iPhone OS 20_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari/604.1", online.base)
const all = [laptop, desktop, phone]
const ask = async ({ base }, name) => (await fetch(`${base}/api/q/${name}`)).json()
/** Each event of this week, as often as it's there. */
const events = async (of) => (await ask(of, "plan")).fixed?.map((e) => `${e.title} ${e.start}`).sort() ?? []

let before = []
await step("two computers, each with a week of its own", async () => {
  for (const tab of [laptop, desktop]) {
    await tab.open("/settings/devices")
    await tab.shows("Add a device", 30_000)
  }
  await desktop.open("/todo")
  await desktop.add("print the poster due in 3 days ~30m")
  await desktop.shows("print the poster")
  before = await events(used)
  if (!before.length) throw new Error("the laptop has no events")
})
await step("the phone joins the laptop by its code", async () => {
  const nine = await invite(laptop)
  await picture(laptop, "computer-adding")
  await phone.open(`/join/${nine.replaceAll(" ", "-")}`)
  await phone.shows("Before you start, read Friday's terms", 20_000)
  await phone.click("Accept")
  await phone.shows("This joins Mac.", 20_000)
  await phone.click("Join")
  await phone.shows("You're in step", 60_000)
  await laptop.shows("iPhone joined.")
  await onePlan([laptop, phone], [])
})
await step("the desktop joins with nine words, and brings its to-do", async () => {
  const nine = await invite(laptop)
  await desktop.open("/settings/devices")
  await desktop.until(`(() => { const box = document.querySelector('input[placeholder^="Type its nine words"]'); box?.focus(); return !!box })()`, "the box for the words")
  await desktop.page("Input.insertText", { text: nine })
  await desktop.shows("This joins Mac.", 20_000)
  await picture(desktop, "computer-joining")
  await desktop.click("Join and bring it")
  await desktop.shows("You're in step", 60_000)
  await desktop.shows("iPhone")
  await picture(desktop, "computer-joined")
})
await step("all three show one week and one plan, with the desktop's to-do in it", async () => {
  await onePlan(all, ["print the poster"], 180_000)
  await picture(desktop, "computer-week")
})
await step("each event of the calendars both read is there once", async () => {
  for (const of of [used, fresh]) {
    const now = await events(of)
    if (now.join("|") !== before.join("|")) throw new Error(`the laptop had:\n      ${before.join("\n      ")}\n    now:\n      ${now.join("\n      ")}`)
  }
})
await step("what's added on the phone is on both computers in seconds", async () => {
  await phone.open("/todo")
  await phone.add("call the landlord due in 3 days ~15m")
  const since = Date.now()
  for (const tab of [laptop, desktop]) await tab.open("/todo")
  for (const tab of [laptop, desktop]) await tab.shows("call the landlord", 20_000)
  console.log(`          it was there in ${((Date.now() - since) / 1000).toFixed(1)}s`)
  await onePlan(all, ["print the poster", "call the landlord"], 180_000)
})
await step("started again, a computer's in step still", async () => {
  await desktop.open("/settings/devices")
  await desktop.shows("In step")
  await desktop.open("/todo")
  await desktop.add("return the books due in 3 days ~10m")
  await phone.open("/todo")
  await phone.shows("return the books", 20_000)
})
await step("nothing went wrong, by each one's own account", async () => {
  for (const tab of all) await tab.nothingWrong()
})
for (const chrome of browsers) chrome.close()
for (const of of [used, fresh]) of.stop()
finish()
