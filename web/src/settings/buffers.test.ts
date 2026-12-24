// 24 Dec, the user's answer: buffers go in quarter hours, as the plan does. Rules offered every five minutes, and
// Schedule showed "10 min" as picked where the plan kept 15.

import { expect, it } from "vitest"
import { bufferChoices, bufferLabel, inQuarters } from "./buffers"

it("reads a buffer as the plan uses it: whole quarter hours, up", () => {
  expect(["0m", "1m", "10m", "15m", "20m", "45m", "50m", "1h", "1h20m", 2, undefined].map(inQuarters)).toEqual(["0m", "15m", "15m", "15m", "30m", "45m", "60m", "60m", "90m", "30m", "0m"])
})

it("offers quarter hours only, with a longer one saved among them", () => {
  expect(bufferChoices(inQuarters("10m"))).toEqual(["0m", "15m", "30m", "45m"])
  expect(bufferChoices(inQuarters("50m"))).toEqual(["0m", "15m", "30m", "45m", "60m"])
  expect(bufferChoices(undefined, ["15m", "30m"])).toEqual(["15m", "30m"])
  expect(bufferLabel("60m")).toBe("60 min")
})
