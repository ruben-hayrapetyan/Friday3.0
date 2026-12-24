// @vitest-environment happy-dom
// How well Friday's lengths do, in Insights (24 Dec, change 7): its row and yours, in plain words, once there's enough
// timed to say; before that, how many more it takes.
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { HowWell } from "./HowWell"

afterEach(cleanup)
const said = (lengths: Partial<Schemas["LengthsJudged"]>) => render(<HowWell lengths={{ timed: 76, need: 30, judged: 66, typed: 20, friday_off: 1.7, inside: 0.67, you_off: 1.45, ...lengths }} />).container
const rows = () => screen.getAllByRole("row").map((r) => [...r.children].map((c) => c.textContent))

it("Friday's row and yours", () => {
  const box = said({})
  expect(rows()).toEqual([
    ["Whose length", "Typically off by", "True inside the range"],
    ["Friday", "1.7 times", "67%"],
    ["You, when you typed one", "1.45 times", "No range"],
  ])
  expect(box.textContent).toContain("66 of the 76 to-dos you timed, not counting meals and habits. Each is guessed only from what you’d timed before it, so the first few only teach it.")
  expect(box.textContent).toContain("You typed a length for 20 of them.")
})

it("spot on isn't off by 1 times", () => {
  said({ friday_off: 1.02 })
  expect(rows()[1]).toEqual(["Friday", "Hardly at all", "67%"])
})

it("no row of yours with too few typed", () => {
  said({ typed: 3, you_off: null })
  expect(rows()).toHaveLength(2)
})

// 25 Dec, looked at in a browser: "From the 72 finished things you timed", and just under it "Time 14 more to-dos" of 30
it("before there's enough: how many it has, of what, and how many more", () => {
  const early = (timed: number) => (cleanup(), said({ timed, judged: 0, friday_off: null, inside: null }).textContent)
  expect(early(16)).toBe("You’ve timed 16 to-dos, not counting meals and habits. Time 14 more and this says how close Friday’s lengths come.")
  expect(early(1)).toBe("You’ve timed 1 to-do, not counting meals and habits. Time 29 more and this says how close Friday’s lengths come.")
  expect(early(29)).toBe("You’ve timed 29 to-dos, not counting meals and habits. Time 1 more and this says how close Friday’s lengths come.")
  expect(early(0)).toBe("Time 30 to-dos and this says how close Friday’s lengths come. Meals and habits don’t count.")
  expect(screen.queryByRole("table")).toBeNull()
})
