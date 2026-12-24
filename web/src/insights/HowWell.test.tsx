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
  expect(box.textContent).toContain("66 to-dos you timed, each guessed only from the ones before it.")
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

it("before there's enough: how many more", () => {
  expect(said({ timed: 12, judged: 0, friday_off: null, inside: null }).textContent).toBe("Time 18 more to-dos and this says how close Friday’s lengths come.")
  cleanup()
  expect(said({ timed: 29, judged: 0, friday_off: null, inside: null }).textContent).toBe("Time 1 more to-do and this says how close Friday’s lengths come.")
  expect(screen.queryByRole("table")).toBeNull()
})
