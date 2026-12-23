// @vitest-environment happy-dom
// The clock the page goes by: Friday's own time, from an answer it just gave.
import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { createElement, type ReactNode } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fromMin } from "@/lib/time"
import { noteResponse } from "@/api/offline"
import { useCalendar } from "./queries"
import { followServer, nowMin, useDate } from "./useClock"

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
