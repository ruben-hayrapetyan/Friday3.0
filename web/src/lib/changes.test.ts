import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { because, lines, summary } from "./changes"

const block = (item_id: number, title: string, start: string) => ({ key: `T${item_id}@${start}`, item_id, title, start, end: start })

const changes: Schemas["ChangeOut"] = {
  added: [block(1, "essay", "2026-10-20T14:00"), block(1, "essay", "2026-10-21T09:00")],
  removed: [block(2, "book", "2026-10-20T20:00")],
  moved: [{ item_id: 3, title: "PS5", before: [["2026-10-20T09:00", "2026-10-20T11:00"]], after: [["2026-10-22T09:00", "2026-10-22T11:00"]] }],
}

describe("change list", () => {
  it("counts items, not blocks, and says when deadlines hold", () => {
    expect(summary(changes)).toBe("3 items change · all deadlines met")
    expect(summary({ late_hours: { PS5: 1.5 } })).toBe("Nothing moves · PS5 1h 30m late")
  })

  // 24 Dec, the audit: a preview that moved one thing read "1 item change"
  it("one item changes, several change", () => {
    expect(summary({ added: [block(1, "essay", "2026-10-20T14:00")] })).toBe("1 item changes · all deadlines met")
    expect(summary({ added: [block(1, "essay", "2026-10-20T14:00"), block(1, "essay", "2026-10-21T14:00")] })).toBe("1 item changes · all deadlines met")
    expect(summary({ removed: [block(1, "essay", "2026-10-20T14:00"), block(2, "book", "2026-10-20T14:00")] })).toBe("2 items change · all deadlines met")
  })

  it("a preview names only what the change makes later (18 Nov: Push said an overdue draft was 11.02 h late)", () => {
    const draft = { late_hours: { "edit article draft": 11.02 } }
    expect(summary({ ...draft, late_hours_before: { "edit article draft": 11.02 } })).toBe("Nothing moves · nothing new is late")
    expect(summary({ late_hours: { "edit article draft": 11.02, essay: 2 }, late_hours_before: { "edit article draft": 11.02, essay: 0.5 } })).toBe("Nothing moves · essay 2h late")
    expect(summary({ late_hours: { PS5: 1.5 }, late_hours_before: {} })).toBe("Nothing moves · PS5 1h 30m late")
    expect(summary({ late_hours_before: { PS5: 1.5 } })).toBe("Nothing moves · all deadlines met")
    expect(summary(draft)).toBe("Nothing moves · edit article draft 11h late") // What changed: the plan's lateness
  })

  // 23 Dec, the audit: two projects' "Prep", both late, were one "Prep" with one of the two latenesses, and a Prep a
  // pace made late hid behind another's hours: told apart by item, and named with whose each is
  it("two late things with one name are two", () => {
    const late = [{ item_id: 4, title: "Prep: Bio project", hours: 27.25 }, { item_id: 9, title: "Prep: Chem project", hours: 7 }]
    expect(summary({ late, late_hours: { Prep: 7 } })).toBe("Nothing moves · Prep: Bio project 1 day late, Prep: Chem project 7h late")
  })
  it("a preview compares each with itself, not with another of its name", () => {
    const late = [{ item_id: 4, title: "Prep", hours: 9, before: 9 }, { item_id: 9, title: "Prep", hours: 7, before: 0 }]
    expect(summary({ late, late_hours: { Prep: 7 }, late_hours_before: { Prep: 9 } })).toBe("Nothing moves · Prep 7h late")
    expect(summary({ late: [late[0]], late_hours: { Prep: 9 }, late_hours_before: { Prep: 9 } })).toBe("Nothing moves · nothing new is late")
  })
  it("each line has its item, for two with one name", () => {
    const two = lines({ added: [block(1, "Prep", "2026-10-20T14:00"), block(2, "Prep", "2026-10-21T09:00")] }, "2026-10-20")
    expect(two.map((l) => [l.item_id, l.title, l.text])).toEqual([[1, "Prep", "new at 2pm"], [2, "Prep", "new at Wed 9am"]])
  })
  it("one that starts as your day does starts then, not at the end of the day before", () => {
    expect(lines({ added: [block(1, "Flight", "2026-10-21T04:00")] }, "2026-10-20")[0].text).toBe("new at Wed 4am")
    expect(lines({ moved: [{ item_id: 7, title: "Run", before: [["2026-10-21T04:00", "2026-10-21T05:00"]], after: [["2026-10-22T04:00", "2026-10-22T05:00"]] }] }, "2026-10-20")[0].text).toBe("Wed 4am → Thu 4am")
  })

  it("gives each item one line", () => {
    expect(lines(changes, "2026-10-20")).toEqual([
      { item_id: 3, title: "PS5", text: "9am → Thu 9am" },
      { item_id: 1, title: "essay", text: "new at 2pm" },
      { item_id: 2, title: "book", text: "off the plan" },
    ])
  })
})

describe("a moved item's line names what actually moved (23 Nov, Friday Notes: \"HW 12: Sun 19:45 → Sun 19:45\")", () => {
  const move = (before: string[][], after: string[][]) => lines({ moved: [{ item_id: 7, title: "HW 12", before, after }] }, "2026-10-20")[0].text
  it("its start, when that moves", () => {
    expect(move([["2026-10-25T19:45", "2026-10-25T21:00"]], [["2026-10-25T20:30", "2026-10-25T21:45"]])).toBe("Sun 7:45pm → Sun 8:30pm")
  })
  it("where its first stretch ends, when only that moves", () => {
    expect(move([["2026-10-25T19:45", "2026-10-25T21:00"]], [["2026-10-25T19:45", "2026-10-25T20:30"]])).toBe("Sun 7:45pm, until 8:30pm instead of 9pm")
  })
  it("its later times, when only those move", () => {
    expect(move([["2026-10-25T19:45", "2026-10-25T21:00"], ["2026-10-26T09:00", "2026-10-26T10:00"]], [["2026-10-25T19:45", "2026-10-25T21:00"], ["2026-10-27T09:00", "2026-10-27T10:00"]])).toBe("Sun 7:45pm; its later times move")
  })
})

describe("because (What changed, 3 Nov)", () => {
  it("says what you did, each kind once, in order", () => {
    expect(because([{ actor: "you", command: "drop" }, { actor: "you", command: "settings_set" }, { actor: "you", command: "drop" }])).toBe("After you deleted something and changed a setting.")
  })
  it("three or more read as a list", () => {
    expect(because([{ actor: "you", command: "add" }, { actor: "you", command: "pin" }, { actor: "you", command: "pace" }])).toBe("After you added something, pinned a block and changed the pace.")
  })
  it("a command it has no words for changed something (23 Dec: it was said by its name, \"used meal log\")", () => {
    expect(because([{ actor: "you", command: "frobnicate_all" }])).toBe("After you changed something.")
  })
  it("nothing in particular", () => {
    expect(because([])).toBe("Friday planned again on its own.")
  })
  it("Friday's own runs aren't said as yours", () => {
    expect(because([{ actor: "worker", command: "sync" }])).toBe("After Friday read your calendars.")
  })
})

// 23 Dec, the audit: Friday's night read "After used close day and used materialize.", a finish on the iPhone "After
// finished something.", and what Canvas brought was said as yours beside a thing you added
describe("because says who did each thing", () => {
  const did = (...inputs: [string, string][]) => because(inputs.map(([actor, command]) => ({ actor, command })))
  it("Friday's nightly run", () => {
    expect(did(["job", "close_day"], ["job", "materialize"])).toBe("After Friday's nightly run.")
    expect(did(["job", "close_day"], ["job", "materialize"], ["you", "add"])).toBe("After Friday's nightly run, and you added something.")
    expect(did(["job", "materialize"])).toBe("After Friday filled in your repeats.")
  })
  it("your iPhone", () => {
    expect(did(["phone", "done"])).toBe("After you finished something on your iPhone.")
    expect(did(["phone", "done"], ["phone", "add"])).toBe("After you finished something and added something on your iPhone.")
    expect(did(["you", "add"], ["phone", "done"])).toBe("After you added something, and you finished something on your iPhone.")
  })
  it("a service or an assistant, by its name", () => {
    expect(did(["sync:Canvas", "suggestion_accept"])).toBe("After Canvas added something.")
    expect(did(["sync:Canvas", "suggestion_accept"], ["you", "add"])).toBe("After Canvas added something, and you added something.")
    expect(did(["mcp:Claude", "pin"])).toBe("After Claude pinned a block.")
    expect(did(["sync:Todoist", "done"], ["mcp:Claude", "add"], ["you", "drop"])).toBe("After Todoist finished something, Claude added something, and you deleted something.")
  })
  it("the command line and one with no name are you; Friday's own settings are Friday", () => {
    expect(did(["cli", "add"], ["you", "drop"])).toBe("After you added something and deleted something.")
    expect(because([{ command: "add" }])).toBe("After you added something.")
    expect(did(["config", "settings_set"])).toBe("After Friday changed a setting.")
    expect(did(["job", "drop"], ["job", "nap_end"])).toBe("After Friday deleted something and ended a nap.")
  })
})
