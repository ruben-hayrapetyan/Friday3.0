// @vitest-environment happy-dom
// The clock the page goes by: Friday's own time, from an answer it just gave.
import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { createElement, type ReactNode } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fromMin } from "@/lib/time"
import { noteResponse } from "@/api/offline"
import { timerStarted } from "@/now/instant"
import { useCalendar, useStatus } from "./queries"
import { followServer, nowMin, useDate, useElapsed } from "./useClock"

const kept = () => noteResponse(new Response("", { headers: { "x-friday-offline": "1" } }))
const live = () => noteResponse(new Response(""))

describe("Friday's clock", () => {
  afterEach(() => (cleanup(), live(), vi.unstubAllGlobals(), vi.useRealTimers()))

  it("isn't set from an answer kept from before (23 Dec, the audit)", () => {
    // The page opened at 5pm with the server down read the calendar as it was at 3pm, and the now line, and what
    // counted as past, went back two hours
    live()
    followServer("2026-11-12T17:00")
    const at = fromMin(nowMin())
    kept()
    followServer("2026-11-12T15:00")
    expect(fromMin(nowMin())).toBe(at)
    live()
    followServer("2026-11-12T17:30") // answering again: followed
    expect(fromMin(nowMin())).toBe("2026-11-12T17:30")
  })
  // 24 Dec: in another time zone than Friday's, the sidebar had tomorrow for today, up to 15 seconds after it opened
  it("shows at once in what's drawn already, not at its next tick", () => {
    followServer("2026-11-12T23:59")
    const { result } = renderHook(() => useDate())
    expect(result.current).toBe("2026-11-12")
    act(() => followServer("2026-11-13T00:01"))
    expect(result.current).toBe("2026-11-13")
  })

  // 24 Dec: only the Plan page set it, so Friday opened on any other page kept the browser's own time and day
  describe("from any page that has read the calendar", () => {
    const opened = (now: string, remembered?: string) => {
      vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ now, today: now.slice(0, 10), days: [] }), { headers: { "content-type": "application/json" } })))
      const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: remembered ? Infinity : 0 } } })
      if (remembered) client.setQueryData(["calendar", "2026-11-12", 1], { now: remembered })
      return renderHook(() => useCalendar("2026-11-12", 1), { wrapper: ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children) })
    }

    it("goes by the answer's time", async () => {
      followServer("2026-11-12T01:00")
      opened("2026-11-11T16:45")
      await waitFor(() => expect(fromMin(nowMin())).toBe("2026-11-11T16:45"))
    })

    it("never by one remembered from before", async () => {
      followServer("2026-11-12T17:00")
      const { result } = opened("2026-11-12T17:00", "2026-11-12T15:00")
      expect(result.current.data).toBeTruthy()
      expect(fromMin(nowMin())).toBe("2026-11-12T17:00")
    })
  })
})

// 24 Dec, the audit: each place counted a timer from when it came on screen, not from when Friday was last asked, so a
// block's card opened at 0:40 said 0:15, and a second thing started alongside set the first back
describe("a running timer", () => {
  const timer = (item_id: number, elapsed_s: number) => ({ item_id, title: `T${item_id}`, started: "2026-11-12T14:00", minutes: 0, elapsed_s })
  const page = (status: unknown) => {
    vi.useFakeTimers({ now: Date.parse("2026-11-12T19:00:00Z") })
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(status), { headers: { "content-type": "application/json" } })))
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })
    const wrapper = ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children)
    return { client, read: () => renderHook(() => useStatus().data, { wrapper }) }
  }
  afterEach(() => (cleanup(), vi.unstubAllGlobals(), vi.useRealTimers()))

  it.each([["the main one", (s: ReturnType<typeof useStatus>["data"]) => s?.timer], ["one alongside", (s: ReturnType<typeof useStatus>["data"]) => s?.alongside?.[0]]])("%s says the same time wherever and whenever it's opened", async (_, which) => {
    const { read } = page({ timer: timer(1, 15), alongside: [timer(2, 15)] })
    const status = read()
    await act(() => vi.advanceTimersByTimeAsync(0))
    const running = which(status.result.current)
    expect(running?.elapsed_s).toBe(15)
    const first = renderHook(() => useElapsed(running))
    await act(() => vi.advanceTimersByTimeAsync(25_000))
    const later = renderHook(() => useElapsed(running)) // a card opened now
    expect([Math.round(first.result.current), Math.round(later.result.current)]).toEqual([40, 40])
  })

  it("goes on when it's put aside for another started alongside", async () => {
    const { client, read } = page({ timer: timer(1, 1200), alongside: [] })
    const status = read()
    await act(() => vi.advanceTimersByTimeAsync(0))
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    act(() => timerStarted(client, { id: 2, alongside: true }))
    await act(() => vi.advanceTimersByTimeAsync(0))
    const seconds = (t: Parameters<typeof useElapsed>[0]) => Math.round(renderHook(() => useElapsed(t)).result.current)
    expect([seconds(status.result.current?.alongside?.[0]), seconds(status.result.current?.timer)]).toEqual([1220, 0])
    await act(() => vi.advanceTimersByTimeAsync(5_000))
    expect([seconds(status.result.current?.alongside?.[0]), seconds(status.result.current?.timer)]).toEqual([1225, 5])
  })

  it("not timed at all is nothing", () => {
    expect(renderHook(() => useElapsed(null)).result.current).toBe(0)
  })
})
