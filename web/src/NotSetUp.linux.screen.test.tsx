// Friday not set up yet, on Friday for Linux (23 Dec, the audit): with its installer cut off before the last step, the
// page named `fridayd init`, a command Linux users don't have. Opening Friday from the app menu sets it up
// (Linux/friday-open), so that's what it says; on a Mac, that it's getting ready (App.screen.test.tsx).

import { QueryClient } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import { afterEach, expect, it } from "vitest"
import { Friday } from "@/App"

let undo = () => {}
afterEach(() => undo())

function notSetUp(host: string | null) {
  const real = window.fetch
  undo = () => {
    window.fetch = real
    globalThis.fetch = real
  }
  const said = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const got = await real(input, init)
    if (!String(input instanceof Request ? input.url : input).includes("/api/q/status")) return got
    return new Response(JSON.stringify({ ...(await got.json()), host, ready: false }), { headers: { "content-type": "application/json" } })
  }) as typeof fetch
  window.fetch = said
  globalThis.fetch = said
  render(<Friday client={new QueryClient({ defaultOptions: { queries: { retry: false } } })} />)
}

it("says to open it from the app menu on Linux, never a command", async () => {
  notSetUp("linux")
  expect((await screen.findByText(/Friday isn't set up yet/)).textContent).toBe("Friday isn't set up yet: open it from your app menu.")
  expect(document.body.textContent).not.toMatch(/fridayd/)
})

it("says it's getting ready anywhere else, no command there either", async () => {
  notSetUp(null)
  expect(await screen.findByText("Friday is getting ready…")).toBeTruthy()
  expect(document.body.textContent).not.toMatch(/fridayd|app menu/)
})
