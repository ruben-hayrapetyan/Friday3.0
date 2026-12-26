// Friday's pages in its iPhone app (26 Dec: "Behind the eye, top left"), as the app draws them: phone-wide, over a real
// Friday that answers as your Mac does for it. The app's half (iPhone/Sources/PagesView.swift) is played here.

import { QueryClient } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { readFileSync } from "node:fs"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { Said } from "./wire"

vi.mock("@/api/wire", async (original) => ({ ...(await original<object>()), IN_THE_APP: true }))
const { READS, setWire, THE_SERVER } = await import("@/api/wire")
const { friday } = await import("@/test/setup")
const { throughTheApp } = await import("./wire")
const { PhonePages } = await import("./Pages")

let said: Said[] = []
let asleep = false
const asked = () => [...new Set(said.flatMap((s) => ("ask" in s && s.kept ? [s.ask] : [])))].sort()

beforeEach(() => {
  said = []
  asleep = false
  const page = (window as unknown as { happyDOM: { setViewport(v: { width: number; height: number }): void } }).happyDOM
  page.setViewport({ width: 390, height: 780 })
  Object.assign(window, {
    webkit: {
      messageHandlers: {
        fridayPages: {
          postMessage: async (what: Said) => {
            said.push(what)
            if (asleep) return { status: 503, body: '{"message":"Your Mac didn\'t answer. Try again once it\'s awake."}' }
            const phone = { "content-type": "application/json", "x-friday-client": "phone" }
            if ("ask" in what) return THE_SERVER.ask(what.ask, { headers: phone }).then(async (r) => ({ status: r.status, body: await r.text() }))
            if ("do" in what) return THE_SERVER.ask(`/api/c/${what.do}`, { method: "POST", headers: phone, body: JSON.stringify(what.input) }).then(async (r) => ({ status: r.status, body: await r.text() }))
            return null
          },
        },
      },
    },
  })
  setWire(throughTheApp)
})
afterEach(() => {
  setWire(THE_SERVER)
  delete (window as unknown as { webkit?: unknown }).webkit
})

function openPage(route: string) {
  window.location.hash = `#${route}`
  render(<PhonePages client={new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } })} />)
  return userEvent.setup()
}

/** The box a rule is typed in. */
const theBox = () => waitFor(() => document.querySelector<HTMLInputElement>('[data-tour="rule-new"] input') ?? Promise.reject(new Error("no box yet")), { timeout: 20_000 })

/** What the app asks your Mac for as the eye opens (iPhone/Sources/Pages.swift first), for the day `today`. */
function askedAsTheEyeOpens(today: string): string[] {
  const swift = readFileSync("../iPhone/Sources/Pages.swift", "utf8")
  const list = swift.slice(swift.indexOf("static func first(")).match(/\["settings"[\s\S]*?\]/)![0]
  return [...list.matchAll(/"([^"]+)"/g)].map((m) => `/api/q/${m[1].replace("\\(today)", today)}`)
}

test.each([
  ["/projects", "Projects"],
  ["/rules", "Rules"],
  ["/insights", "Insights"],
  ["/settings", "Settings"],
])("%s opens on what the app asked for as the eye opened, with none of the shell round it", async (route, title) => {
  openPage(route)
  await waitFor(() => expect(document.querySelector(".fr-title")?.textContent).toContain(title), { timeout: 20_000 })
  await waitFor(() => expect(said).toContainEqual({ drawn: true }))
  await new Promise((r) => setTimeout(r, 1500)) // what it asks for once the first answers are in
  const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-11-12", days: "1" })
  expect(asked().filter((path) => !askedAsTheEyeOpens(today).includes(path)).join("\n"), "add these to Pages.first").toBe("")
  expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull()
  expect(said.filter((s) => "do" in s)).toEqual([]) // looking changes nothing on your Mac
})

test("Settings has what the phone can change, and says where the rest is", async () => {
  openPage("/settings")
  expect(await screen.findByRole("link", { name: "Appearance" }, { timeout: 20_000 })).toBeTruthy()
  for (const here of ["Calendars", "Tags/Kinds", "Schedule", "Repeating", "Breaks", "Inbox notifications"]) expect(screen.getByRole("link", { name: here })).toBeTruthy()
  for (const there of ["Integrations", "Devices", "Phone", "Tokens", "Shortcuts", "Updates", "Advanced"]) expect(screen.queryByRole("link", { name: there }), there).toBeNull()
  expect(screen.getByText(/are in Friday on your Mac/)).toBeTruthy()
  expect(screen.queryByRole("button", { name: "Back to plan" })).toBeNull() // the app's own back button
})

test("a change made here is your Mac's, from the phone, and shows", async () => {
  const user = openPage("/rules")
  expect(await screen.findByText(/Tap a day to change it/, undefined, { timeout: 20_000 })).toBeTruthy() // no mouse here
  await user.type(await theBox(), "no work after 9pm on Fridays")
  await screen.findByText("Friday read this as", undefined, { timeout: 10_000 })
  expect(said.some((s) => "ask" in s && s.ask.startsWith("/api/q/rule_read") && s.kept)).toBe(false)
  await user.click(screen.getByRole("button", { name: "Add rule" }))
  await waitFor(() => expect(said.filter((s) => "do" in s).map((s) => "do" in s && s.do)).toEqual(["rule_add"]))
  const rules = await friday.q<{ sentence: string }[]>("rules")
  expect(rules.map((r) => r.sentence)).toContain("No work after 9pm on Fri")
})

test("what no rule can be read from says to try other words, not to set up an AI", async () => {
  const user = openPage("/rules")
  await user.type(await theBox(), "purple elephants waltz")
  await screen.findByText(/Say it another way, like the example in the box/, undefined, { timeout: 10_000 })
  expect(screen.queryByRole("button", { name: "Set up an AI" })).toBeNull()
})

test("your Mac asleep and nothing kept: said in words, with Try again", async () => {
  asleep = true
  const user = openPage("/insights")
  await screen.findByText("Your Mac didn't answer. Try again once it's awake.", undefined, { timeout: 5000 })
  asleep = false
  await user.click(screen.getByRole("button", { name: "Try again" }))
  await waitFor(() => expect(document.querySelector(".fr-title")?.textContent).toContain("Insights"), { timeout: 10_000 })
})

test("a link to a place of the app's own opens it there, and the page stays where it was", async () => {
  openPage("/rules")
  await waitFor(() => expect(document.querySelector(".fr-title")?.textContent).toContain("Rules"), { timeout: 20_000 })
  window.history.pushState(null, "", "#/todo?item=5&found=1")
  window.dispatchEvent(new PopStateEvent("popstate")) // as a tap on a link of the page's
  await waitFor(() => expect(said).toContainEqual({ go: "/todo?item=5" }))
  await waitFor(() => expect(window.location.hash).toBe("#/rules"))
})
