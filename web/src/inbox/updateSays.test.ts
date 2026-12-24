import { describe, expect, it } from "vitest"
import { updateSays } from "./updateSays"

const today = "2026-11-09"
const yours = { title: "Chem 2090 Problem Set 11", due: "2026-11-11T23:59", duration_min: 150 }

describe("what Update it says it changes", () => {
  it("names the new due date and that your name stays", () => {
    const said = updateSays({ title: "PS11", due: "2026-11-16T23:59" }, yours, today)
    expect(said).toMatch(/^Accepting makes it due /)
    expect(said).toContain("“Chem 2090 Problem Set 11” keeps its name")
    expect(said).not.toContain("PS11")
  })

  // 24 Dec, the audit: "starts Wed, end of day", for Thursday at 4am
  it("names a start as the day's start, and a due or an end then as the day before's end", () => {
    const event = { title: "Flight", start: "2026-11-11T09:00", end: "2026-11-11T11:00" }
    expect(updateSays({ start: "2026-11-12T04:00" }, event, today)).toContain("starts Thu 4am")
    expect(updateSays({ end: "2026-11-12T04:00" }, event, today)).toContain("ends Wed, end of day")
    expect(updateSays({ due: "2026-11-12T04:00" }, yours, today)).toContain("due Wed, end of day")
  })

  it("names a new length", () => {
    expect(updateSays({ duration_min: 240 }, yours, today)).toContain("4h long")
  })

  it("says when nothing changes", () => {
    expect(updateSays({ title: "PS11", due: "2026-11-11T23:59", duration_min: 150 }, yours, today)).toBe(
      "Nothing about it changes; “Chem 2090 Problem Set 11” keeps its name.",
    )
  })
})
