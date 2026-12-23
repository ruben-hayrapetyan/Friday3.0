// @vitest-environment happy-dom
// The tries What if asks for (23 Dec, the audit): one you've moved on from is let go, so going back to it asks again;
// one stopped by another window's is asked again by itself, not shown as an error.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, renderHook } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { useTrial, whatIf } from "./store"

type Asked = { titles: string[]; signal?: AbortSignal; answer: (status: number, body: unknown) => void }
let asked: Asked[] = []
const REPLACED = "a newer try replaced this one"
const out = (said: string) => ({ plan: { plan_id: 1, blocks: [], fixed: [], day_hours: {}, sessions: [] }, changes: [], verdict: "fits", said })

beforeEach(() => {
  vi.useFakeTimers()
  asked = []
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    if (!String(path).endsWith("/whatif")) return Promise.resolve(new Response("{}", { status: 200 }))
    const titles = (JSON.parse(String(init?.body)).changes as { input: { title: string } }[]).map((c) => c.input.title)
    return new Promise<Response>((done, gone) => {
      init?.signal?.addEventListener("abort", () => gone(new DOMException("stopped", "AbortError")))
      asked.push({ titles, signal: init?.signal ?? undefined, answer: (status, body) => done(new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })) })
    })
  })
  whatIf.stop()
  whatIf.start()
  whatIf.here(true)
})
afterEach(async () => {
  cleanup()
  for (const one of asked) one.answer(422, { message: "gone" }) // none left holding a turn (api/client.ts)
  await vi.advanceTimersByTimeAsync(50)
  whatIf.stop()
  whatIf.here(false)
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const trial = () => {
  const client = new QueryClient()
  return renderHook(() => useTrial("2026-12-22"), { wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> }).result
}
const add = (title: string) => act(() => whatIf.stage("add", { title }))

it("one you've moved on from is let go, and going back to it asks again", async () => {
  const shown = trial()
  add("A")
  await pass(500)
  add("B")
  await pass(500)
  expect(asked.map((a) => a.titles)).toEqual([["A"], ["A", "B"]])
  expect(asked[0].signal?.aborted, "the first isn't waited for any more").toBe(true)
  act(() => whatIf.remove(1))
  await pass(500)
  expect(asked.map((a) => a.titles)).toEqual([["A"], ["A", "B"], ["A"]])
  asked[2].answer(200, out("Fits"))
  await pass(50)
  expect([shown.current.error, shown.current.planning, shown.current.out?.said]).toEqual([null, false, "Fits"])
})

it("one another window stopped is asked again by itself", async () => {
  const shown = trial()
  add("A")
  await pass(500)
  asked[0].answer(422, { message: `changes: ${REPLACED}`, field: "changes" })
  await pass(100)
  expect([shown.current.error, shown.current.planning]).toEqual([null, true])
  await pass(5000)
  expect(asked.map((a) => a.titles)).toEqual([["A"], ["A"]])
  asked[1].answer(200, out("Tight"))
  await pass(50)
  expect(shown.current.out?.said).toBe("Tight")
})

it("two windows that keep stopping each other end in words, not forever", async () => {
  const shown = trial()
  add("A")
  for (let n = 0; n < 12; n += 1) {
    await pass(40_000)
    asked.at(-1)?.answer(422, { message: `changes: ${REPLACED}`, field: "changes" })
  }
  await pass(100)
  expect(asked.length).toBeLessThan(8)
  expect(shown.current.error).toBeTruthy()
})

it("what really can't be tried says so at once", async () => {
  const shown = trial()
  add("A")
  await pass(500)
  asked[0].answer(422, { message: "changes: that day is over", field: "changes" })
  await pass(100)
  expect(asked).toHaveLength(1)
  expect(shown.current.error?.message).toMatch(/that day is over/i)
})
