import { describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { progress } from "@/todo/groups"
import { eventLine, taskLine } from "./lineShare"

const item = (over: Partial<Item>): Item => ({ amount: "fixed", done_min: 0, remaining_min: 180, ...over }) as Item

describe("the Now bar's line for work: how much of the task is done (30 Nov)", () => {
  it("is what's done of the whole task, not how far through the planned block you are", () => {
    expect(taskLine(item({ done_min: 60, remaining_min: 120 }))).toEqual({ pct: 33, words: "1h of 3h done" })
  })

  it("counts the minutes the timer has run so far", () => {
    expect(taskLine(item({ done_min: 60, remaining_min: 120 }), 20)).toEqual({ pct: 44, words: "1h 20m of 3h done" })
  })

  it("fills nothing before any of it is done", () => {
    expect(taskLine(item({}))).toEqual({ pct: 0, words: "0m of 3h done" })
  })

  it("stops full when the work runs past its estimate", () => {
    expect(taskLine(item({ done_min: 170, remaining_min: 10 }), 45)).toEqual({ pct: 100, words: "3h 35m of 3h done" })
  })

  it("says so for work with no length, or that fills free time", () => {
    expect(taskLine(item({ remaining_min: null }))).toEqual({ pct: 0, words: "No length yet" })
    expect(taskLine(item({ amount: "open", remaining_min: null }))).toEqual({ pct: 0, words: "Fills free time: no length to fill" })
    expect(taskLine(undefined)).toEqual({ pct: 0, words: "" })
  })

  it("never counts a timer backwards", () => {
    expect(taskLine(item({ done_min: 60, remaining_min: 120 }), -5).pct).toBe(33)
  })

  it("agrees with To-do details for any task and no timer (one count in two places)", () => {
    for (let seed = 1; seed < 400; seed++) {
      const done = (seed * 37) % 600
      const left = (seed * 53) % 500
      const task = item({ done_min: done, remaining_min: left })
      const detail = progress(task)
      expect(taskLine(task).pct).toBe(detail.pct)
      if (done && done + left) expect(taskLine(task).words).toBe(`${detail.text} done`)
    }
  })

  it("only grows while the timer runs, never past full", () => {
    for (let seed = 1; seed < 200; seed++) {
      const task = item({ done_min: (seed * 29) % 300, remaining_min: 1 + ((seed * 41) % 300) })
      let was = -1
      for (let run = 0; run < 400; run += 7) {
        const { pct } = taskLine(task, run)
        expect(pct).toBeGreaterThanOrEqual(was)
        expect(pct).toBeLessThanOrEqual(100)
        was = pct
      }
    }
  })
})

describe("the Now bar's line in a class: how much of it has gone by", () => {
  const cls = { start: "2026-11-30T10:00", end: "2026-11-30T11:15" }
  const minutes = (hhmm: string) => {
    const [h, m] = hhmm.split(":").map(Number)
    return eventLine(cls, Date.parse("2026-11-30T00:00:00Z") / 60_000 + h * 60 + m)
  }

  it("says how much of the class has gone, and stays between empty and full", () => {
    expect(minutes("10:30")).toEqual({ pct: 40, words: "30m of 1h 15m gone" })
    expect(minutes("09:00")).toEqual({ pct: 0, words: "0m of 1h 15m gone" })
    expect(minutes("12:00")).toEqual({ pct: 100, words: "1h 15m of 1h 15m gone" })
  })
})
