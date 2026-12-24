// What's left ticks down on the page between answers. A length of Friday's never counts down to nothing: past the guess
// the page said "none left" while the plan had an hour of it ahead (24 Dec, change 7). The server says what will be left
// as the time goes (`left_after`), and the page reads that.
import { describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { taskLine } from "@/now/lineShare"
import { progress } from "@/todo/groups"
import { underWay } from "./useRunning"

const friday = (more = {}) => ({ status: "todo", amount: "fixed", length_by: "friday", duration_min: 60, done_min: 0, timed_min: 0, remaining_min: 60, share: null, length_range: [45, 90], left_after: [60, 48, 38, 31, 27, 25, 24, 25], ...more }) as unknown as Item
const yours = (more = {}) => friday({ length_by: "you", length_range: null, left_after: null, ...more })
const at = (item: Item, running: number) => { const i = underWay(item, running); return [i.done_min, i.remaining_min, i.duration_min] }

describe("the sitting under way", () => {
  it("Friday's: what the server says will be left by then, to the quarter hour, and the whole with it", () => {
    expect(at(friday(), 0)).toEqual([0, 60, 60])
    expect(at(friday(), 30)).toEqual([30, 45, 75]) // 38 left
    expect(at(friday(), 90)).toEqual([90, 30, 120])
    expect(at(friday(), 500)).toEqual([500, 30, 525]) // past what it said: the last it did
  })

  it("just started, before the server has said: down to a quarter hour, never none", () => {
    expect(at(friday({ left_after: null }), 20)).toEqual([20, 45, 60])
    expect(at(friday({ left_after: null }), 90)).toEqual([90, 15, 105])
  })

  it("yours counts down to nothing, as you typed it", () => {
    expect(at(yours(), 20)).toEqual([20, 40, 60])
    expect(at(yours(), 90)).toEqual([90, 0, 60])
  })

  it("the range it gives still holds the length", () => {
    expect(underWay(friday(), 90).length_range).toEqual([45, 120])
  })

  it("how much you said is done moves on with it", () => {
    const half = friday({ done_min: 30, timed_min: 30, remaining_min: 30, share: 0.5, left_after: [30, 20, 15, 15] })
    expect(underWay(half, 0).share).toBe(0.5)
    expect(underWay(half, 15).share).toBeCloseTo(1 - (0.5 * 20) / 30)
    expect(underWay(half, 15).timed_min).toBe(45)
    expect(underWay(yours({ done_min: 30, remaining_min: 30, share: 0.5 }), 15).share).toBe(0.75)
  })
})

describe("how full its bar is", () => {
  it("is what you said is done, wherever it's drawn, not the time so far of the time in all", () => {
    const half = friday({ duration_min: 270, done_min: 150, timed_min: 150, remaining_min: 120, share: 0.5, left_after: null })
    expect(progress(half)).toEqual({ pct: 50, text: "50% done" })
    expect(taskLine(half)).toEqual({ pct: 50, words: "50% done, about 2h left" })
  })

  it("and with nothing said, the time so far of about how long it takes", () => {
    const task = friday({ duration_min: 270, done_min: 150, timed_min: 150, remaining_min: 120, left_after: null })
    expect(progress(task)).toEqual({ pct: 56, text: "2h 30m of 4h 30m" })
    expect(taskLine(task)).toEqual({ pct: 56, words: "2h 30m of 4h 30m done" })
    expect(taskLine(friday(), 90)).toEqual({ pct: 75, words: "1h 30m of 2h done" }) // past the guess: not full
  })
})
