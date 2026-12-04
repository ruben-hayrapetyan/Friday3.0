import { describe, expect, it } from "vitest"
import { reportText } from "./Diagnose"

// Settings → Advanced → Diagnose's "Copy for a bug report" (3 Dec): what went wrong, with each detail indented under
// it, then what Friday did in the last day; "Nothing." where there's nothing.
describe("the bug report Diagnose copies", () => {
  it("says what went wrong with its detail, then what Friday did", () => {
    const text = reportText(
      [{ at: "2026-12-02T21:40", where: "Apple Reminders", what: "Friday couldn't read Apple Reminders", detail: "Traceback\nFieldError: title" }],
      [{ at: "2026-12-02T21:39", kind: "command", summary: "C12 you add" }],
    )
    expect(text).toBe(
      [
        "What went wrong (the last two weeks)",
        "2026-12-02T21:40  Apple Reminders: Friday couldn't read Apple Reminders",
        "    Traceback",
        "    FieldError: title",
        "",
        "What Friday did (the last day)",
        "2026-12-02T21:39  command  C12 you add",
      ].join("\n"),
    )
  })
  it("says nothing went wrong rather than leaving it blank", () => {
    expect(reportText([], [])).toBe("What went wrong (the last two weeks)\nNothing.\n\nWhat Friday did (the last day)\nNothing.")
  })
})
