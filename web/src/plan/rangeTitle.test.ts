// The calendar's title for its days (10 Nov: on a phone "Thu 12 Nov" showed as "Thu …").
import { describe, expect, it } from "vitest"
import { rangeTitle } from "./PlanPage"

describe("the calendar's title", () => {
  it("on a phone is the month alone, the days saying their dates", () => {
    expect(rangeTitle("2026-11-12", 1, true, true)).toBe("Nov")
    expect(rangeTitle("2026-11-29", 3, true, true)).toBe("Nov–Dec")
    expect(rangeTitle("2026-11-09", 7, true, true)).toBe("Nov")
  })
  it("elsewhere is as before", () => {
    expect(rangeTitle("2026-11-12", 1)).toBe("Thursday, November 12")
    expect(rangeTitle("2026-11-12", 1, true)).toBe("Thu, Nov 12")
    expect(rangeTitle("2026-11-09", 7)).toBe("November 9 – 15")
    expect(rangeTitle("2026-11-01", "month", false, true)).toBe("November 2026")
  })
  // 13 Dec, the user chose US dates: "Thursday, Nov 12"
  it("writes its days in US order: the month first, the weekday before a comma", () => {
    expect(rangeTitle("2026-11-30", 7)).toBe("Nov 30 – December 6")
    expect(rangeTitle("2026-11-30", 7, true)).toBe("Nov 30 – Dec 6")
    expect(rangeTitle("2026-11-28", 3, true)).toBe("Nov 28 – 30")
  })
})
