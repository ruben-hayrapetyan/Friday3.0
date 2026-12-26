// What the checks of your devices in step share (in-step.mjs, computers.mjs): a postbox on this computer, nine words off
// a device, and whether all show one plan.
import { spawn } from "node:child_process"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { REPO, ended, evaluate, freePort, wait } from "../scripts/browser.mjs"
import { SIZE } from "./page.mjs"

/** A postbox, open. It keeps what it has in `folder`, closed and opened again too. */
export async function postbox() {
  const folder = mkdtempSync(path.join(tmpdir(), "friday-postbox-"))
  const port = await freePort()
  const post = `http://127.0.0.1:${port}`
  let open
  const closePostbox = () => ended(open)
  async function openPostbox() {
    open = spawn("uv", ["run", "--frozen", "--quiet", "python", "-m", "friday.devices.postbox", "--data", folder, "--port", String(port)], { cwd: REPO, stdio: "inherit", detached: true })
    for (let end = Date.now() + 20_000; Date.now() < end; await wait(100)) if (await fetch(`${post}/post/letters`).then(() => true, () => false)) return
    throw new Error("the postbox didn't open")
  }
  process.on("exit", () => (closePostbox(), rmSync(folder, { recursive: true, force: true })))
  await openPostbox()
  return { folder, post, openPostbox, closePostbox }
}

/** The week's blocks, each with its times, as the calendar of a wide window has them. */
async function week(tab) {
  await tab.page("Emulation.setDeviceMetricsOverride", SIZE)
  return evaluate(tab.page, `[...document.querySelectorAll("[data-block-key]")].map((b) => b.innerText.replace(/\\s+/g, " ").trim()).sort().join(" | ")`)
}
/** All show one plan, and it has all of `words` in it. */
export async function onePlan(tabs, words, ms = 60_000) {
  for (const tab of tabs) await evaluate(tab.page, `location.hash = "#/"`)
  let weeks = []
  for (let end = Date.now() + ms; Date.now() < end; await wait(250)) {
    weeks = await Promise.all(tabs.map(week))
    if (new Set(weeks).size === 1 && words.every((w) => weeks[0].includes(w))) return weeks[0]
  }
  throw new Error(`no one plan with ${words.join(", ")}:\n      ${weeks.join("\n      ")}`)
}
const words = (tab) => evaluate(tab.page, `[...document.querySelectorAll('[aria-label="Nine words"] li')].map((li) => li.textContent).join(" ")`)
/** Nine words for another device, off its Settings → Devices. */
export async function invite(tab) {
  await tab.open("/settings/devices")
  await tab.shows("Add a device")
  await tab.page("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }) // the morning's brief
  await tab.click("Add a device")
  await tab.shows("Good once, for 15 minutes.")
  return words(tab)
}
