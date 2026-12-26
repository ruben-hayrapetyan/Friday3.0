import { expect, test } from "vitest"
import { placeIn } from "./places"

test.each([
  ["/todo", "?item=5&found=1", null, "/todo?item=5"],
  ["/todo", "", null, "/todo"],
  ["/", "", "2026-12-28", "/?day=2026-12-28"],
  ["/", "", "2026-12-28T09:00", "/?day=2026-12-28"],
  ["/", "", null, "/"],
  ["/inbox", "", null, "/inbox"],
])("%s%s, the calendar on %s: the app goes to %s", (pathname, search, day, place) => {
  expect(placeIn({ pathname, search }, day)).toBe(place)
})
