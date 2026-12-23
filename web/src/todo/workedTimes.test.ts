// Logging time worked without the timer, from a task's page (3 Nov).
import { describe, expect, it } from "vitest"
import { spanOn } from "@/lib/ampm"
import { lastHour, recentDays, workedSpan } from "./workedTimes"

describe("glass box", () => {
  it("offers today, yesterday and the five days before", () => {
    const days = recentDays("2026-11-03")
    expect(days.map((d) => d.value)).toEqual(["2026-11-03", "2026-11-02", "2026-11-01", "2026-10-31", "2026-10-30", "2026-10-29", "2026-10-28"])
    expect(days.slice(0, 3).map((d) => d.label)).toEqual(["Today", "Yesterday", "Sun, Nov 1"])
  })
  it("guesses the hour just gone, on the quarter hour", () => {
    expect(lastHour("14:37")).toEqual({ from: "13:30", to: "14:30" })
    expect(lastHour("09:00")).toEqual({ from: "08:00", to: "09:00" })
  })
  it("just after midnight the hour began the evening before", () => {
    expect(lastHour("00:20")).toEqual({ from: "23:15", to: "00:15" })
  })
})

describe("black box", () => {
  it("what is sent is always a span that ends after it starts, an hour long by default", () => {
    for (const now of ["00:00", "00:14", "06:45", "12:00", "23:59"]) {
      const { from, to } = lastHour(now)
      const span = spanOn("2026-11-03", from, to)
      const minutes = (Date.parse(`${span.end}:00Z`) - Date.parse(`${span.start}:00Z`)) / 60000
      expect(minutes).toBe(60)
    }
  })
  it("never offers a day still to come", () => {
    for (const d of recentDays("2026-01-01")) expect(d.value <= "2026-01-01").toBe(true)
  })
})

// 23 Dec, the audit: before your day starts, "Today" is still the day before's date, so an hour worked from 12:30am to
// 1:30am was logged 24 hours early.
describe("the hours between midnight and your day start", () => {
  const start = 4 * 60
  it("are the night at the end of the day chosen, not its morning", () => {
    expect(workedSpan("2026-10-19", "00:30", "01:30", "2026-10-20T01:35", start)).toEqual({ start: "2026-10-20T00:30", end: "2026-10-20T01:30" })
    expect(workedSpan("2026-10-18", "02:00", "02:45", "2026-10-20T01:35", start)).toEqual({ start: "2026-10-19T02:00", end: "2026-10-19T02:45" }) // Yesterday's
    expect(workedSpan("2026-10-19", "23:15", "00:15", "2026-10-20T00:20", start)).toEqual({ start: "2026-10-19T23:15", end: "2026-10-20T00:15" })
  })
  it("later that day, today's are the night just gone, never one still to come", () => {
    expect(workedSpan("2026-10-20", "01:00", "02:00", "2026-10-20T15:00", start)).toEqual({ start: "2026-10-20T01:00", end: "2026-10-20T02:00" })
  })
  it("a start from the day start on is on the day chosen", () => {
    expect(workedSpan("2026-10-20", "04:00", "05:00", "2026-10-20T15:00", start)).toEqual({ start: "2026-10-20T04:00", end: "2026-10-20T05:00" })
    expect(workedSpan("2026-10-19", "05:30", "06:30", "2026-10-20T06:35", 6 * 60)).toEqual({ start: "2026-10-20T05:30", end: "2026-10-20T06:30" })
  })
  it("the hour it offers is always the one just gone, whatever the time", () => {
    for (const [today, now] of [["2026-10-19", "2026-10-20T01:35"], ["2026-10-19", "2026-10-20T03:59"], ["2026-10-20", "2026-10-20T04:10"], ["2026-10-20", "2026-10-20T12:00"], ["2026-10-19", "2026-10-20T00:05"]]) {
      const { from, to } = lastHour(now.slice(11))
      const span = workedSpan(today, from, to, now, start)
      const gone = Date.parse(`${now}:00Z`) - Date.parse(`${span.end}:00Z`)
      expect(gone).toBeGreaterThanOrEqual(0)
      expect(gone).toBeLessThan(15 * 60000)
    }
  })
})
