import { describe, expect, it } from "vitest"
import { kindRead, kindSaid } from "./kind"

// 23 Dec, the audit: in What if, "finish essay by thu 5pm" was tried as the rule "Essay before 5pm on Thu", and "Don’t
// work after 10pm" with a curly apostrophe as an event
describe("a rule or a to-do, by the words alone", () => {
  it("a rule when it starts as only a rule does, whatever its apostrophe", () => {
    for (const text of ["No work after 10pm", "never study on sundays", "don't work after 10pm", "Don’t work after 10pm", "dont work late", "do not plan anything before 9am", "always keep lunch free", "at most 6h a day"]) expect([text, kindSaid(text)]).toEqual([text, "rule"])
  })
  it("something to do when nothing in it could be a rule", () => {
    for (const text of ["essay ~3h due thu 5pm", "dinner with Sam fri 7–10pm", "laundry", "notes for bio", ""]) expect([text, kindSaid(text)]).toEqual([text, "todo"])
  })
  it("else Friday reads it", () => {
    for (const text of ["finish essay by thu 5pm", "keep sundays free", "only study in the morning", "avoid homework on fridays", "prefer gym in the mornings", "I prefer gym in the mornings", "lunch before 1pm"]) expect([text, kindSaid(text)]).toEqual([text, null])
  })
})

describe("read by Friday", () => {
  const todo = (spans: string[], preset = "Assignment") => ({ fields: { preset }, spans: spans.map((kind) => ({ start: 0, end: 1, kind, value: null })) })
  it("a due or a length makes it something to do", () => {
    expect(kindRead(todo(["due_local"]), { subject: "essay" })).toBe("todo")
    expect(kindRead(todo(["length"]), { subject: "bio" })).toBe("todo")
  })
  it("a rule when it reads as one, else something to do", () => {
    expect(kindRead(todo(["repeat"], "Errand"), { subject: "work" })).toBe("rule")
    expect(kindRead(todo([], "Reading"), null)).toBe("todo")
  })
  it("about all your work it's a rule, though it has a time", () => {
    expect(kindRead(todo(["due_local"], "Task"), { subject: "work" })).toBe("rule")
    expect(kindRead(todo(["length"], "Task"), { subject: "work" })).toBe("todo")
  })
  it("a time alone is a rule for what you do each day, an event for the rest", () => {
    expect(kindRead(todo(["at"], "Routine"), { subject: "lunch" })).toBe("rule")
    expect(kindRead(todo(["at"], "Event"), { subject: "call mom" })).toBe("todo")
  })
})
