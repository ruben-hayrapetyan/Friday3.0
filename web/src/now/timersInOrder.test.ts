import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { timersInOrder } from "./Dock"

// 16 Dec: timed at once, each is a card of its own, side by side in the order they were started (as the calendar lays
// their lanes out); none of them "also"
const t = (item_id: number | null, started: string): Schemas["TimerOut"] => ({ item_id, title: `T${item_id}`, started, minutes: 0, elapsed_s: 0 })

describe("what's being timed, in order", () => {
  it("is oldest first, the timer started last among them where it falls", () => {
    const status = { timer: t(3, "2026-12-16T14:01"), alongside: [t(2, "2026-12-16T13:47"), t(1, "2026-12-16T13:30")] } as Schemas["StatusOut"]
    expect(timersInOrder(status).map((x) => x.item_id)).toEqual([1, 2, 3])
  })

  it("in one minute, what was started alongside before the one started last", () => {
    const status = { timer: t(9, "2026-12-16T14:00"), alongside: [t(4, "2026-12-16T14:00")] } as Schemas["StatusOut"]
    expect(timersInOrder(status).map((x) => x.item_id)).toEqual([4, 9])
  })

  it("is nothing without a timer, one alone, and leaves out a timer with no item", () => {
    expect(timersInOrder(undefined)).toEqual([])
    expect(timersInOrder({ timer: t(5, "2026-12-16T09:00"), alongside: [] } as unknown as Schemas["StatusOut"]).map((x) => x.item_id)).toEqual([5])
    expect(timersInOrder({ timer: t(null, "2026-12-16T09:00"), alongside: [t(6, "2026-12-16T08:00")] } as unknown as Schemas["StatusOut"]).map((x) => x.item_id)).toEqual([6])
  })
})
