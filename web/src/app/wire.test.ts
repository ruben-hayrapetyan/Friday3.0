// The iPhone app's pages (26 Dec): what they ask of the app, and what they make of its answers.

import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { command, query } from "@/api/client"
import { setWire, THE_SERVER } from "@/api/wire"
import { type Said, tell, throughTheApp } from "./wire"

let said: Said[] = []
let answers: (said: Said) => Promise<{ status: number; body: string } | null>
const page = new EventTarget()

beforeEach(() => {
  said = []
  answers = async () => ({ status: 200, body: '{"clock":"12h"}' })
  vi.stubGlobal("window", Object.assign(page, { webkit: { messageHandlers: { fridayPages: { postMessage: (what: Said) => (said.push(what), answers(what)) } } } }))
  setWire(throughTheApp)
})
afterEach(() => {
  setWire(THE_SERVER)
  vi.unstubAllGlobals()
})

test("a question goes to the app by its path, and its answer is the page's", async () => {
  expect(await query("settings")).toEqual({ clock: "12h" })
  await query("load", { weeks: 8 } as never)
  expect(said).toEqual([
    { ask: "/api/q/settings", kept: true },
    { ask: "/api/q/load?weeks=8", kept: true },
  ])
})

test("a rule read as it's typed isn't kept, nor asked again with every change", async () => {
  await query("rule_read", { text: "no work after 9pm", overrides: "{}", editing: "" } as never)
  expect(said).toEqual([{ ask: "/api/q/rule_read?text=no+work+after+9pm&overrides=%7B%7D&editing=", kept: false }])
})

test("a change goes by its command, and its refusal is said in your Mac's words", async () => {
  answers = async () => ({ status: 200, body: '{"command_id":7,"result":{}}' })
  expect(await command("settings_set", { key: "clock", value: "24h" })).toMatchObject({ command_id: 7 })
  expect(said).toEqual([{ do: "settings_set", input: { key: "clock", value: "24h" } }])
  answers = async () => ({ status: 503, body: JSON.stringify({ message: "Your Mac didn't answer. Try again once it's awake." }) })
  await expect(command("settings_set", { key: "clock", value: "24h" })).rejects.toThrow("Your Mac didn't answer. Try again once it's awake.")
})

test("what would change something without being asked for is never sent", async () => {
  await expect(command("settings_set", { key: "clock", value: "24h" }, { preview: true })).rejects.toThrow("done in Friday on your Mac")
  await expect(throughTheApp.ask("/api/backup").then((r) => r.status)).resolves.toBe(422)
  await expect(throughTheApp.ask("https://example.com/x").then((r) => r.status)).resolves.toBe(422)
  expect(said).toEqual([])
})

test("one nobody waits for any more is let go at once", async () => {
  answers = () => new Promise(() => {})
  const stop = new AbortController()
  const asked = query("settings", undefined, stop.signal)
  stop.abort()
  await expect(asked).rejects.toMatchObject({ name: "AbortError" })
  await expect(query("settings", undefined, AbortSignal.abort())).rejects.toMatchObject({ name: "AbortError" })
})

test("the app says something changed: everything is read again; a page closed hears no more", async () => {
  const heard: string[] = []
  const stream = throughTheApp.events()
  stream.onopen = () => heard.push("open")
  stream.addEventListener("items.changed", (e) => heard.push(`items ${(e as MessageEvent).data}`))
  await Promise.resolve()
  page.dispatchEvent(new Event("friday:changed"))
  stream.close()
  page.dispatchEvent(new Event("friday:changed"))
  expect(heard).toEqual(["open", "items {}"])
})

test("a place of the app's own is the app's to open, and in a browser nothing happens", () => {
  tell({ go: "/?day=2026-12-28" })
  expect(said).toEqual([{ go: "/?day=2026-12-28" }])
  vi.stubGlobal("window", {})
  expect(() => tell({ drawn: true })).not.toThrow()
})
