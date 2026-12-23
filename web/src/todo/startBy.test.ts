import { describe, expect, it } from "vitest"
import { startBy } from "./startBy"

const said = (kind: string) => startBy({ kind, latest_start: "2026-10-21T18:00" }, "2026-10-21")

describe("a to-do's note on when to start", () => {
  it("names the time while there's room, and says now when it's close", () => {
    expect(said("soon").tag).toMatch(/^start by .*6pm$/)
    expect(said("start_now").tag).toBe("start now")
    expect(said("start_now").title).toBe("Start now to finish it on time")
  })
  // 23 Dec, the audit: work with more hours left than there are before its due said "Start now to finish it on time"
  it("never says starting now would do when it can't fit any more", () => {
    expect(said("triage").tag).toBe("doesn't fit before its due")
    expect(said("triage").title).not.toMatch(/on time/)
  })
})
