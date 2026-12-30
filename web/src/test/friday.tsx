// Opening Friday in a screen test: the whole app (App.tsx's Friday) on a page, at a route, over the real server
// setup.ts started, with a fresh cache, and a user to click and type as you would.

import { QueryClient } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { onTestFinished } from "vitest"
import { Friday } from "@/App"
import { READS } from "@/api/wire"

export { friday, sent } from "./setup"

/** Friday at `route` ("/", "/todo", "/inbox", "/settings/integrations"…), once its shell shows. */
export async function openFriday(route = "/") {
  window.location.hash = `#${route}`
  const client = new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } }) // reads as the app does
  const user = userEvent.setup()
  const view = render(<Friday client={client} />)
  await screen.findByRole("button", { name: "Settings" }, { timeout: 20_000 })
  return { ...view, client, user }
}

/** Friday on a phone: the window as narrow as one, once its tabs show. The next test's window is a laptop's again. */
export async function openPhone(route = "/", width = 390) {
  const page = (window as unknown as { happyDOM: { setViewport(v: { width: number; height: number }): void } }).happyDOM
  page.setViewport({ width, height: 844 })
  onTestFinished(() => page.setViewport({ width: 1440, height: 900 }))
  window.location.hash = `#${route}`
  const client = new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } })
  const user = userEvent.setup()
  const view = render(<Friday client={client} />)
  const tabs = await screen.findByRole("navigation", { name: "Pages" }, { timeout: 20_000 })
  return { ...view, client, user, tabs }
}

// Each send is answered once: a second change to the same thing is sent only once the first is answered
// (useCommand's lanes), so the last one named `name` may still be the one an earlier wait returned.
const returned = new WeakSet<object>()

/** Waits for the commands the app sends: the last one named `name` that no earlier wait returned. */
export async function waitForSent(name: string, timeout = 5000) {
  const { sent } = await import("./setup")
  const until = Date.now() + timeout
  while (Date.now() < until) {
    const found = [...sent].reverse().find((s) => s.name === name)
    if (found && !returned.has(found)) {
      returned.add(found)
      return found
    }
    await new Promise((r) => setTimeout(r, 50))
  }
  throw new Error(`no ${name} was sent; sent: ${sent.map((s) => s.name).join(", ") || "nothing"}`)
}

/** Holds the server's answer to every `name` command until `release()`: a slow answer, to see what the page does
 * meanwhile (24 Nov, the speed tests). `restore()` puts fetch back; call it in a finally. */
export function holdCommand(name: string) {
  const real = globalThis.fetch
  let release!: () => void
  const gate = new Promise<void>((go) => (release = go))
  const held = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    if (url.includes(`/api/c/${name}`)) await gate
    return real(input, init)
  }) as typeof fetch
  globalThis.fetch = held
  window.fetch = held
  return {
    release,
    restore: () => {
      globalThis.fetch = real
      window.fetch = real
    },
  }
}

/** The query `name` asked with `words` in it answers `ms` later than it would: another asked after it is answered first.
 * `restore()` puts fetch back; call it in a finally. */
export function slowQuery(name: string, words: string, ms: number) {
  const real = globalThis.fetch
  const slow = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    const asked = `${decodeURIComponent(url.replaceAll("+", " "))} ${typeof init?.body === "string" ? init.body : ""}`
    const answer = await real(input, init)
    if (url.includes(`/api/q/${name}`) && asked.includes(words)) await new Promise((r) => setTimeout(r, ms))
    return answer
  }) as typeof fetch
  globalThis.fetch = slow
  window.fetch = slow
  return () => {
    globalThis.fetch = real
    window.fetch = real
  }
}

/** The server's answers say a repeat's times are a calendar's own, on a calendar Friday saves changes to (the sample's
 * calendars are read only): every object of the repeat `seriesId` they hold. `restore()` puts fetch back; call it in a
 * finally. (6 Dec: Delete asks whether such a repeat goes from the calendar too.) */
export function asCalendarRepeat(seriesId: number) {
  const real = globalThis.fetch
  const mark = (x: unknown): void => {
    if (Array.isArray(x)) return x.forEach(mark)
    if (!x || typeof x !== "object") return
    const o = x as Record<string, unknown>
    if (o.series_id === seriesId) Object.assign(o, { calendar_repeat: true, saves_to_calendar: true })
    Object.values(o).forEach(mark)
  }
  const marked = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    const answer = await real(input, init)
    if (!url.includes("/api/q/") || !answer.ok) return answer
    const body = await answer.json()
    mark(body)
    return new Response(JSON.stringify(body), { status: answer.status, headers: answer.headers })
  }) as typeof fetch
  globalThis.fetch = marked
  window.fetch = marked
  return {
    restore: () => {
      globalThis.fetch = real
      window.fetch = real
    },
  }
}
