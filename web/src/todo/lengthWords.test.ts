import { describe, expect, it } from "vitest"
import { lengthWords } from "./lengthWords"

const similar = (like: number, lo: number, hi: number) => ({ method: "similar", like, range_min: [lo, hi] })
const mine = { duration_min: 60, length_by: "you" as const, preset: "Assignment", estimate: null }
const friday = (estimate: Record<string, unknown> | null, more = {}) => ({ duration_min: 195, length_by: "friday" as const, preset: "Assignment", estimate, ...more })

describe("whose length it is, under it", () => {
  it("yours: what Friday would say beside it, nothing when it can't say", () => {
    expect(lengthWords(mine, { minutes: 195, detail: {} })).toEqual(["Your length.", "Friday would say 3h 15m."])
    expect(lengthWords(mine, { minutes: 60, detail: {} })).toEqual(["Your length.", "Friday would say the same."])
    expect(lengthWords(mine, null)).toEqual(["Your length."])
  })

  it("Friday's: how many like it, and how long they took", () => {
    const now = (detail: Record<string, unknown>) => ({ minutes: 195, detail })
    expect(lengthWords(friday(similar(5, 110, 422)), now(similar(5, 110, 422)))).toEqual(["Friday’s guess,", "from the 5 most like it: 1h 50m to 7h 2m."])
    expect(lengthWords(friday(similar(3, 60, 60), { duration_min: 60 }), { minutes: 60, detail: {} })).toEqual(["Friday’s guess,", "from 3 like it: 1h each."])
    expect(lengthWords(friday(similar(1, 80, 80), { duration_min: 90 }), { minutes: 90, detail: {} })).toEqual(["Friday’s guess,", "from one like it: 1h 20m."])
  })

  it("Friday's, away from what those like it took: what its kind takes is in it too", () => {
    // 22 Dec, the review: "1h 30m", "from one like it: 30m."
    const said = (like: number, lo: number, hi: number, minutes: number, more = {}, preset: string | null = "Assignment") =>
      lengthWords(friday({ ...similar(like, lo, hi), ...more }, { duration_min: minutes, preset }), { minutes, detail: {} }).join(" ")
    expect(said(1, 30, 30, 90, { kind_min: 120 })).toBe("Friday’s guess, from one like it (30m) and an Assignment’s usual 2h.")
    expect(said(3, 60, 60, 90, { kind_min: 120 })).toBe("Friday’s guess, from 3 like it (1h each) and an Assignment’s usual 2h.")
    expect(said(5, 200, 300, 180, { kind_min: 60 })).toBe("Friday’s guess, from the 5 most like it (3h 20m to 5h) and an Assignment’s usual 1h.")
    expect(said(2, 30, 40, 90, { kind_min: 120 }, "Exam prep")).toBe("Friday’s guess, from 2 like it (30m to 40m) and Exam prep’s usual 2h.")
    expect(said(1, 30, 30, 90), "one made before it kept the kind's").toBe("Friday’s guess, from one like it (30m) and an Assignment’s usual length.")
    expect(said(1, 30, 30, 90, {}, null)).toBe("Friday’s guess, from one like it (30m) and the usual length.")
  })

  it("within a quarter hour of what they took is what they took: lengths are whole quarter hours, rounded up", () => {
    const at = (minutes: number) => lengthWords(friday({ ...similar(3, 61, 70), kind_min: 120 }, { duration_min: minutes }), { minutes, detail: {} })[1]
    expect(at(75)).toBe("from 3 like it: 1h 1m to 1h 10m.")
    expect(at(90)).toBe("from 3 like it (1h 1m to 1h 10m) and an Assignment’s usual 2h.")
    expect(at(60)).toBe("from 3 like it (1h 1m to 1h 10m) and an Assignment’s usual 2h.")
  })

  it("Friday's with nothing like it: says so, and that a length you know is better", () => {
    const tail = "If you know better, pick a length."
    const said = (method: string, preset: string | null) => lengthWords(friday({ method, like: 0 }, { preset }), { minutes: 195, detail: {} }).join(" ").replace("Friday’s guess: ", "")
    expect(said("kind", "Assignment")).toBe(`nothing like it yet, so what an Assignment usually takes you. ${tail}`)
    expect(said("kind", "Reading")).toBe(`nothing like it yet, so what a Reading usually takes you. ${tail}`)
    expect(said("kind", "Exam prep")).toBe(`nothing like it yet, so what Exam prep usually takes you. ${tail}`)
    expect(said("usual", "Errand")).toBe(`nothing like it yet, so an Errand’s usual length. ${tail}`)
    expect(said("usual", null)).toBe(`nothing like it yet, so the usual length. ${tail}`)
  })

  it("Friday's from before you timed more: what it would say now", () => {
    expect(lengthWords(friday(similar(1, 80, 80), { duration_min: 90 }), { minutes: 120, detail: {} })).toEqual(["Friday’s guess,", "from one like it: 1h 20m.", "It would say 2h now."])
    // a guess made the old way has no such numbers: only that it's Friday's
    expect(lengthWords(friday({ method: "learned", p50: 3 }), { minutes: 195, detail: {} })).toEqual(["Friday’s guess."])
    expect(lengthWords(friday(null), { minutes: 90, detail: {} })).toEqual(["Friday’s guess.", "It would say 1h 30m now."])
  })

  it("nothing for what has no one length", () => {
    expect(lengthWords({ duration_min: null, length_by: null, preset: "Goal", estimate: null }, null)).toEqual([])
  })
})
