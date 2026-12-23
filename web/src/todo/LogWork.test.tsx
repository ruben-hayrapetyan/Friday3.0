// @vitest-environment happy-dom
// 23 Dec, the audit: "I worked on this" at 1:35am offered Today, 12:30am to 1:30am, and Log it saved it 24 hours early.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { LogWork } from "./LogWork"

afterEach(() => (cleanup(), vi.unstubAllGlobals()))

it("logs the hour it offers after midnight on the night it was", async () => {
  const asked: { url: string; body: unknown }[] = []
  vi.stubGlobal("fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    if (init?.body) asked.push({ url: String(url), body: JSON.parse(String(init.body)) })
    return new Response(JSON.stringify({ result: {}, command_id: 1, generation: 1 }), { status: 200, headers: { "content-type": "application/json" } })
  })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LogWork itemId={7} title="Essay" today="2026-10-19" now="2026-10-20T01:35" onDone={() => {}} />
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByRole("button", { name: "Log it" }))
  await waitFor(() => expect(asked).toHaveLength(1))
  expect(asked[0].body).toMatchObject({ id: 7, start: "2026-10-20T00:30", end: "2026-10-20T01:30" })
})
