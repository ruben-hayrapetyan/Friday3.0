// The clock the page goes by: Friday's own time, from an answer it just gave.
import { afterEach, describe, expect, it, vi } from "vitest"
import { fromMin } from "@/lib/time"
import { noteResponse } from "@/api/offline"
import { followServer, nowMin } from "./useClock"

const kept = () => noteResponse(new Response("", { headers: { "x-friday-offline": "1" } }))
const live = () => noteResponse(new Response(""))

describe("Friday's clock", () => {
  afterEach(() => (live(), vi.useRealTimers()))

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
})
