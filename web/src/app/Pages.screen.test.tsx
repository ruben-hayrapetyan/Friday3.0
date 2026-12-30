// Settings in Friday's iPhone app (26 Dec: "Behind the eye, top left"), as the app draws it: phone-wide, over a real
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
const asked = () => [...new Set(said.flatMap((s) => ("ask" in s ? [s.ask] : [])))].sort()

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

/** What the app asks your Mac for as the eye opens (iPhone/Sources/Pages.swift first), for the day `today`. */
function askedAsTheEyeOpens(today: string): string[] {
  const swift = readFileSync("../iPhone/Sources/Pages.swift", "utf8")
  const list = swift.slice(swift.indexOf("static func first(")).match(/\["settings"[\s\S]*?\]/)![0]
  return [...list.matchAll(/"([^"]+)"/g)].map((m) => `/api/q/${m[1].replace("\\(today)", today)}`)
}

/** Settings as it is on the phone, section by section. */
const SECTIONS = ["Appearance", "Calendars", "Tags/Kinds", "Schedule", "Repeating", "Breaks", "Inbox notifications"]
const title = () => document.querySelector(".fr-title")?.textContent

test("Settings opens on what the app asked for as the eye opened, every section of it, with none of the shell round it", async () => {
  const user = openPage("/settings")
  await waitFor(() => expect(title()).toContain("Settings"), { timeout: 20_000 })
  await waitFor(() => expect(said).toContainEqual({ drawn: true }))
  for (const section of SECTIONS) {
    await user.click(await screen.findByRole("link", { name: section }))
    await new Promise((r) => setTimeout(r, 700)) // what it asks for once the first answers are in
  }
  const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-11-12", days: "1" })
  expect(asked(), "Pages.first, no more and no less").toEqual(askedAsTheEyeOpens(today).sort())
  expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull()
  expect(said.filter((s) => "do" in s)).toEqual([]) // looking changes nothing on your Mac
})

test("Settings has what the phone can change, and says where the rest is", async () => {
  openPage("/settings")
  expect(await screen.findByRole("link", { name: "Appearance" }, { timeout: 20_000 })).toBeTruthy()
  for (const here of SECTIONS) expect(screen.getByRole("link", { name: here })).toBeTruthy()
  for (const there of ["Integrations", "Devices", "Phone", "Tokens", "Shortcuts", "Updates", "Advanced"]) expect(screen.queryByRole("link", { name: there }), there).toBeNull()
  expect(screen.getByText(/are in Friday on your Mac/)).toBeTruthy()
  expect(screen.queryByRole("button", { name: "Back to plan" })).toBeNull() // the app's own back button
})

// 28 Dec, seen in the mock-up made for the user: Calendars named a keyboard shortcut, and a tab opened as far down as the
// last one was scrolled
test("no section names a key, or leads to a section that's only on your Mac; each opens at its top", async () => {
  const user = openPage("/settings/appearance")
  await screen.findByRole("link", { name: "Appearance" }, { timeout: 20_000 })
  const shown = () => document.querySelector<HTMLElement>(".fr-gutter")!
  for (const section of [...SECTIONS.slice(1), SECTIONS[0]]) {
    shown().scrollTop = 400
    await user.click(screen.getByRole("link", { name: section }))
    await waitFor(() => expect(screen.getByRole("link", { name: section }).getAttribute("aria-current")).toBe("page"))
    expect(shown().scrollTop, `${section} opens at its top`).toBe(0)
    await new Promise((r) => setTimeout(r, 500)) // its answers are in
    expect(shown().textContent, section).not.toMatch(/[⌘⌥⌃⇧]|Ctrl|Settings → Integrations/)
  }
  await user.click(screen.getByRole("link", { name: "Calendars" }))
  expect(await screen.findByText(/Behind the eye, you can still show a hidden one on this iPhone\.$/)).toBeTruthy()
})

test("Insights is on your Mac: with your sleep and meals tracked, Settings says so, and has no way there that ends nowhere", async () => {
  // 28 Dec, the user: "why are projects rles and insights even on phone ot begin with?"
  const tracked = (on: boolean) => Promise.all(["sleep_tracking", "meal_tracking"].map((key) => friday.c("settings_set", { key, value: { on } })))
  await tracked(true)
  try {
    openPage("/settings/schedule")
    expect(await screen.findByText("Log or fix a night in Insights, in Friday on your Mac.", undefined, { timeout: 20_000 })).toBeTruthy()
    expect(screen.getByText("Log or fix a meal in Insights, in Friday on your Mac.")).toBeTruthy()
    expect(screen.queryByRole("button", { name: /Insights/ })).toBeNull()
  } finally {
    await tracked(false)
  }
})

test.each(["/projects", "/exams", "/rules", "/insights"])("%s isn't a page of the app's", async (route) => {
  openPage(route)
  await waitFor(() => expect(said).toContainEqual({ go: route }), { timeout: 20_000 })
  expect(title()).toBeUndefined()
})

test("a change made here is your Mac's, from the phone, and shows", async () => {
  const user = openPage("/settings/appearance")
  const clock = async () => (await friday.q<{ clock: string }>("settings")).clock
  const other = async () => screen.findByRole("button", { name: "24-hour" }, { timeout: 20_000 })
  await user.click(await other())
  await waitFor(() => expect(said.filter((s) => "do" in s)).toEqual([{ do: "settings_set", input: { key: "clock", value: "24h" } }]))
  await waitFor(async () => expect(await clock()).toBe("24h"))
  expect((await other()).getAttribute("aria-pressed")).toBe("true")
  await friday.c("settings_set", { key: "clock", value: "12h" })
})

test("your Mac asleep and nothing kept: said in words, with Try again", async () => {
  asleep = true
  const user = openPage("/settings")
  await screen.findByText("Your Mac didn't answer. Try again once it's awake.", undefined, { timeout: 5000 })
  asleep = false
  await user.click(screen.getByRole("button", { name: "Try again" }))
  await waitFor(() => expect(title()).toContain("Settings"), { timeout: 10_000 })
})

test("a link to a place of the app's own opens it there, and the page stays where it was", async () => {
  openPage("/settings/repeating")
  await waitFor(() => expect(title()).toContain("Settings"), { timeout: 20_000 })
  window.history.pushState(null, "", "#/todo?item=5&found=1")
  window.dispatchEvent(new PopStateEvent("popstate")) // as a tap on a link of the page's
  await waitFor(() => expect(said).toContainEqual({ go: "/todo?item=5" }))
  await waitFor(() => expect(window.location.hash).toBe("#/settings/repeating"))
})
