import { describe, expect, it } from "vitest"
import { howFar, lengthChip, lengthRange, lengthWords, sayRatio } from "./lengthWords"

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

// 24 Dec, change 7: how sure Friday is, and why, from what the server says it knew. Every reason here is one of its.
const range = (detail: Record<string, unknown>, more = {}) => {
  const [lo, hi] = [180, 315]
  const item = { duration_min: 240, guess_min: 240, length_by: "friday" as const, preset: "Assignment", length_range: [lo, hi], done_min: 0, timed_min: 0, estimate: { range: [lo, hi], ...detail }, ...more }
  return lengthWords(item, { minutes: 240, detail: item.estimate }).join(" ")
}
const SURE = "3h to 5h 15m, most likely 4h:"

describe("how sure it is, and why (24 Dec, change 7)", () => {
  it("its size, and how the ones like it went", () => {
    expect(range({ method: "similar", like: 2, size: { problems: 8 }, over: 1.33, range_min: [160, 200] })).toBe(`${SURE} 8 problems, and the 2 like it you timed took a third longer than usual.`)
    expect(range({ method: "similar", like: 1, size: { pages: 38 }, over: 0.75, range_min: [90, 90] })).toBe(`${SURE} 38 pages, and the one like it you timed took a quarter less than usual.`)
    expect(range({ method: "similar", like: 5, size: { words: 1500 }, range_min: [90, 400] }), "some over, some under").toBe(`${SURE} 1,500 words, and what the 5 most like it took you.`)
  })

  it("its size alone: whether it's your pace yet", () => {
    expect(range({ method: "size", like: 0, size: { problems: 1, pages: 12 }, timed: 6 })).toBe(`${SURE} 1 problem and 12 pages, and how long the 6 to-dos you’ve timed took.`)
    expect(range({ method: "size", like: 0, size: { problems: 8 }, timed: 1 })).toBe(`${SURE} 8 problems, and how long the one to-do you’ve timed took.`)
    expect(range({ method: "size", like: 0, size: { problems: 8 } })).toBe(`${SURE} 8 problems, at most people’s pace.`)
  })

  it("no size: what those like it took, with its kind's usual when it's away from them", () => {
    expect(range({ method: "similar", like: 3, range_min: [200, 250], kind_min: 120 })).toBe(`${SURE} 3 like it took you 3h 20m to 4h 10m.`)
    expect(range({ method: "similar", like: 1, range_min: [80, 80], kind_min: 300 })).toBe(`${SURE} one like it took you 1h 20m, and an Assignment’s usual is 5h.`)
  })

  it("nothing like it: its kind, and that it isn't sure when it isn't", () => {
    expect(range({ method: "kind", like: 0 }, { preset: "Reading" })).toBe(`${SURE} nothing like it yet, so what a Reading usually takes you.`)
    expect(range({ method: "usual", like: 0 })).toBe(`${SURE} nothing like it yet, so an Assignment’s usual length.`)
    expect(range({ method: "usual", like: 0 }, { length_range: [120, 480] })).toBe("2h to 8h, most likely 4h: nothing like it yet, so an Assignment’s usual length, and not sure.")
  })

  it("under way, it says the time so far is in it, and what it would say now is of the whole guess", () => {
    const why = { method: "usual", like: 0 }
    expect(range(why, { duration_min: 270, done_min: 150, timed_min: 150, length_range: [225, 345] })).toBe("3h 45m to 5h 45m, most likely 4h 30m: nothing like it yet, so an Assignment’s usual length. That counts the 2h 30m timed so far.")
    expect(range(why, { duration_min: 270, done_min: 150, timed_min: 150, share: 0.5, length_range: [225, 345] })).toContain("That counts the 2h 30m timed so far, and half done.")
    expect(range(why, { done_min: 180, timed_min: 0, share: 0.75 })).toContain("That counts 75% done.")
  })

  it("yours: what Friday would say, and how sure", () => {
    const yours = { duration_min: 240, length_by: "you" as const, preset: "Assignment", estimate: null }
    expect(lengthWords(yours, { minutes: 240, detail: { range: [180, 315] } })).toEqual(["Your length.", "Friday would say 3h to 5h 15m, most likely 4h."])
    expect(lengthWords(yours, { minutes: 15, detail: { range: [15, 15] } })).toEqual(["Your length.", "Friday would say 15m."])
  })

  it("the track: Friday's range, the length as its mark; none without a range", () => {
    const friday = { duration_min: 240, length_by: "friday" as const, length_range: [180, 315] }
    expect(lengthRange(friday, null)).toEqual({ low: 180, mark: 240, high: 315 })
    expect(lengthRange({ duration_min: 60, length_by: "you" }, { minutes: 240, detail: { range: [180, 315] } })).toEqual({ low: 180, mark: 60, high: 315 })
    expect(lengthRange({ duration_min: 60, length_by: "friday", length_range: null }, { minutes: 240, detail: { range: [180, 315] } })).toBeNull()
    expect(lengthRange({ duration_min: 60, length_by: "you" }, null)).toBeNull()
  })

  it.each([[1.02, "about as long as usual"], [1.12, "a little longer than usual"], [1.25, "a quarter longer than usual"], [1.5, "half as long again as usual"], [1.7, "two thirds longer than usual"], [2.05, "twice as long as usual"], [3.2, "3.2 times as long as usual"], [0.88, "a little less than usual"], [0.67, "a third less than usual"], [0.5, "half as long as usual"], [0.2, "a fraction of the usual"]])("%s times: %s", (ratio, words) => expect(sayRatio(ratio)).toBe(words))
})

describe("the add box's length (24 Dec, change 7)", () => {
  it("Friday's and how sure, or yours", () => {
    expect(lengthChip(null, { minutes: 180, detail: { range: [120, 240] } })).toBe("~3h: 2h to 4h")
    expect(lengthChip(240, null)).toBe("4h, yours")
    expect(lengthChip(null, null)).toBe("Length: Friday guesses")
    expect(lengthChip(null, { minutes: 15, detail: { range: [15, 15] } })).toBe("~15m")
  })
})

describe("how far along it is, in words (24 Dec, change 7)", () => {
  const under = (more = {}) => ({ status: "todo", length_by: "friday" as const, amount: "fixed", done_min: 150, timed_min: 150, remaining_min: 120, share: null, estimate: { method: "similar" }, ...more })

  it("halfway, another share, or not said", () => {
    expect(howFar(under({ share: 0.5 }))).toEqual({ done: "Done so far: half", timed: "2h 30m timed", left: "You’re halfway: about 2h left." })
    expect(howFar(under({ share: 0.35 }))).toMatchObject({ done: "Done so far: 35%", left: "About 2h left." })
    expect(howFar(under())).toMatchObject({ done: "Done so far: you haven’t said", left: "About 2h left, from how long these take you." })
  })

  it("only from how long these take you when it is", () => {
    for (const method of ["usual", "size"]) expect(howFar(under({ estimate: { method } }))?.left).toBe("About 2h left.")
    expect(howFar(under({ estimate: null }))?.left).toBe("About 2h left.")
  })

  it("yours is what you typed, not about", () => {
    expect(howFar(under({ length_by: "you", share: 0.5 }))?.left).toBe("You’re halfway: 2h left.")
    expect(howFar(under({ length_by: "you" })), "nothing said: as it was").toBeNull()
  })

  it("nothing done, only taken as done, finished or all done", () => {
    expect(howFar(under({ done_min: 0, timed_min: 0 }))).toBeNull()
    expect(howFar(under({ timed_min: 0 }))).toBeNull()
    expect(howFar(under({ status: "done", share: 0.5 }))).toBeNull()
    expect(howFar(under({ timed_min: 0, share: 1, remaining_min: 0 }))).toEqual({ done: "Done so far: all of it", timed: null, left: "None left." })
  })
})
