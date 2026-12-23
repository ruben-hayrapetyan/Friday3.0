import { describe, expect, it } from "vitest"
import { pastDue } from "./pastDue"

const late = (before_h: number, after_h: number, short_h: number | null = null) => pastDue({ item_id: 1, title: "Essay", before_h, after_h, short_h })

describe("what a try does to a due", () => {
  it("planned past it: by how much later", () => {
    expect(late(0, 2)).toBe("+2h past its due")
    expect(late(1, 2.5)).toBe("+1h 30m past its due")
    expect(late(0, 0.25)).toBe("+15m past its due")
  })
  // 23 Dec, the audit: work never done after its due (exam prep) has no time at all for it: it doesn't end later
  it("left out, as nothing fits before it: how much of it", () => {
    expect(late(0, 9, 1.5)).toBe("1h 30m short of its due")
  })
})
