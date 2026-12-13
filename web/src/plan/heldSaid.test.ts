import { describe, expect, it } from "vitest"
import { heldSaid } from "./BlockPopover"

// 23 Nov, a test user's screenshot: a class under "Work through it" said "Time for Final Presentations: Planned here
// first" while the plan had it the next afternoon and called it late. The panel says what the plan did.
describe("an event's held task, as the plan has it", () => {
  const today = "2026-11-23"
  it("its time here, when the plan put it here", () => {
    expect(heldSaid({ here: ["2026-11-30T09:05", "2026-11-30T10:00"] }, true, today)).toBe("Planned here, 9:05am–10am; any work can have the rest.")
    expect(heldSaid({ here: ["2026-11-30T09:05", "2026-11-30T10:00"] }, false, today)).toBe("Planned here, 9:05am–10am; other work keeps off the rest.")
  })
  it("where it is instead, when the plan put it elsewhere", () => {
    expect(heldSaid({ elsewhere: "2026-12-01T15:00" }, true, today)).toBe("Not planned here: Friday has it Tue, Dec 1, 3pm.")
    expect(heldSaid({ elsewhere: null }, true, today)).toBe("Not planned here, and not planned anywhere yet.")
  })
  it("never 'Planned here first' when the plan says otherwise", () => {
    expect(heldSaid({ elsewhere: "2026-12-01T15:00" }, true, today)).not.toMatch(/Planned here/)
  })
  it("before the plan has answered, the rule, not a placement (24 Nov, the agreement check)", () => {
    expect(heldSaid({}, true, today)).toBe("Friday tries it here first; any work can have the rest.")
    expect(heldSaid({}, false, today)).toBe("Friday tries it here first; other work keeps off it.")
  })

  // 24 Nov, the user's LING 1100: a to-do held in a class that starts after it's due, and nothing said so
  it("says first when the task is due before the event starts", () => {
    const held = { title: "Final Presentations", due_before: true, elsewhere: "2026-11-24T14:00" }
    expect(heldSaid(held, false, today)).toBe("This event starts after Final Presentations is due. Not planned here: Friday has it Tue 2pm.")
    expect(heldSaid({ ...held, due_before: false }, false, today)).toBe("Not planned here: Friday has it Tue 2pm.")
  })

  // 1 Dec, a tester's LING 1100: Final Presentations waits for Rubric, Rubric took the class's time, and the panel
  // didn't say why
  it("says what the task waits for when that isn't done by the event", () => {
    expect(heldSaid({ elsewhere: "2026-11-30T21:15", waits: "Rubric" }, true, "2026-11-30")).toBe("Not planned here: it waits for Rubric, not done by then. Friday has it 9:15pm.")
    expect(heldSaid({ elsewhere: null, waits: "Rubric" }, true, today)).toBe("Not planned here: it waits for Rubric, not done by then. It isn't planned anywhere yet.")
  })
  it("with nothing to wait for, as before", () => {
    expect(heldSaid({ elsewhere: "2026-12-01T15:00" }, true, today)).not.toMatch(/waits/)
  })
  it("a reason never stands beside a time here", () => {
    expect(heldSaid({ here: ["2026-11-30T09:15", "2026-11-30T10:00"], waits: "Rubric" }, true, today)).toBe("Planned here, 9:15am–10am; any work can have the rest.")
  })
  it("the due before the event and the wait both said, due first", () => {
    const said = heldSaid({ title: "Final Presentations", due_before: true, elsewhere: "2026-11-24T14:00", waits: "Rubric" }, false, today)
    expect(said).toBe("This event starts after Final Presentations is due. Not planned here: it waits for Rubric, not done by then. Friday has it Tue 2pm.")
  })
})
