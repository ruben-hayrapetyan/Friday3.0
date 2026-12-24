// Everything being timed shows on the calendar while it runs, side by side (15 Nov, a client: only one of two timers
// showed until they were stopped).
import { describe, expect, it } from "vitest"
import { layout, toMin } from "@/lib/time"
import { laneBox, runningSpans, timerLanes } from "./timerLanes"

describe("the timers drawn on the calendar", () => {
  it("draws the one timed alongside beside the main one, each half the column, counting on since the server said", () => {
    const lanes = timerLanes({ key: "main", title: "take notes on lecture 22", seconds: 1855 }, [{ item_id: 7, title: "fix up hq", elapsed_s: 1869 }], 30)
    expect(lanes.map((l) => [l.title, l.seconds, l.lane, l.lanes])).toEqual([
      ["take notes on lecture 22", 1855, 0, 2],
      ["fix up hq", 1899, 1, 2],
    ])
    expect(laneBox(1, 2)).toEqual({ left: "calc(50% + 3px)", width: "calc(50% - 6px)" })
  })
  // 24 Dec, the audit: one alongside read at another moment than the main one has its own count
  it("one alongside that says when it was read counts from then", () => {
    const [lane] = timerLanes(null, [{ item_id: 3, title: "B", elapsed_s: 5, at: Date.now() - 60_000 }], 999)
    expect(Math.round(lane.seconds)).toBe(65)
  })
  it("one timer keeps the whole column; one timed alongside a planned block (drawn by the plan) gets it alone", () => {
    expect(timerLanes({ key: "main", title: "A", seconds: 60 }, [], 0).map((l) => l.lanes)).toEqual([1])
    expect(laneBox(0, 1)).toEqual({ left: "calc(0% + 3px)", width: "calc(100% - 6px)" })
    expect(timerLanes(null, [{ item_id: 3, title: "B", elapsed_s: 5 }], 0)).toEqual([{ key: "along-3", title: "B", seconds: 5, lane: 0, lanes: 1 }])
  })
})

describe("a timer's part of a day's column", () => {
  // 17 Nov, the user: "when tasks roll over to the next day it doesn't show progress from the previous day" (timed
  // since 9:43pm, at 12:18am Monday's column showed nothing of it)
  const MONDAY = "2026-11-16"
  const TUESDAY = "2026-11-17"
  const now = toMin(`${TUESDAY}T00:18`)
  const seconds = (now - toMin(`${MONDAY}T21:43`)) * 60 // since 9:43pm Monday
  const [span] = runningSpans(timerLanes({ key: "main", title: "Essay", seconds }, [], 0), now)
  const day = { startMin: 0, endMin: 1440 }
  const at = (date: string, axis = day) => layout([span], date, axis).map((p) => [p.top, p.height])

  it("runs from when it began to now", () => {
    expect([span.start, span.end]).toEqual([`${MONDAY}T21:43`, `${TUESDAY}T00:18`])
  })
  it("shows in the day it began, from its start to midnight", () => {
    expect(at(MONDAY)).toEqual([[21 * 60 + 43, 2 * 60 + 17]])
  })
  it("and in today's, from midnight to now", () => {
    expect(at(TUESDAY)).toEqual([[0, 18]])
  })
  it("in no day it doesn't reach", () => {
    expect(at("2026-11-18")).toEqual([])
    expect(at("2026-11-15")).toEqual([])
  })
  it("within a column that starts at 7am, cut to it", () => {
    const [morning] = runningSpans(timerLanes({ key: "main", title: "Essay", seconds: 3 * 3600 }, [], 0), toMin(`${MONDAY}T10:00`))
    expect(layout([morning], MONDAY, { startMin: 420, endMin: 1440 }).map((p) => [p.top, p.height])).toEqual([[0, 180]])
  })
  it("one just started takes the quarter hour it's drawn at, so nothing is laid out under it", () => {
    const [fresh] = runningSpans(timerLanes({ key: "main", title: "Essay", seconds: 5 }, [], 0), toMin(`${MONDAY}T10:00`))
    expect(layout([fresh], MONDAY, day).map((p) => [p.top, p.height])).toEqual([[599, 15]])
  })
  it("but none of the next day's, just before midnight", () => {
    const [late] = runningSpans(timerLanes({ key: "main", title: "Essay", seconds: 5 }, [], 0), toMin(`${MONDAY}T23:57`))
    expect(layout([late], MONDAY, day).map((p) => [p.top, p.height])).toEqual([[1436, 4]])
    expect(layout([late], TUESDAY, day)).toEqual([])
  })
})
