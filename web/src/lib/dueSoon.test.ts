import { describe, expect, it } from "vitest"
import type { Item } from "@/api/client"
import { dayLabel, dueGroups, dueSoon, isDeadline, lateWarning, overdueBy, stillMatters } from "./dueSoon"
import { addDays, toMin } from "./time"

const NOW = toMin("2026-11-03T22:00") // a Tuesday evening
const item = (id: number, due: string | null, extra: Partial<Item> = {}): Item =>
  ({ id, title: `T${id}`, status: "todo", due, firmness: "hard", pointless_late: false, fading_late: false, ...extra }) as Item
const ids = (rows: { item: Item }[]) => rows.map((r) => r.item.id)

// black box: what the list shows

describe("due this week", () => {
  it("lists the next seven days' work day by day, soonest first", () => {
    const out = dueSoon(
      [
        item(1, "2026-11-05T23:59"),
        item(2, "2026-11-03T23:59"),
        item(3, "2026-11-05T09:00"),
        item(4, "2026-11-09T23:59"),
        item(5, "2026-11-10T00:00"), // a week from today's start: next week
        item(6, null),
      ],
      NOW,
    )
    expect(out.days.map((d) => [d.day, ids(d.rows)])).toEqual([
      ["2026-11-03", [2]],
      ["2026-11-05", [3, 1]],
      ["2026-11-09", [4]],
    ])
  })

  // 24 Dec, the audit: a repeat's window ends as the planning day starts, which is the end of the day before
  it("lists a window that ends at your day start under the day it ends", () => {
    const out = dueSoon([item(1, "2026-11-04T04:00"), item(2, "2026-11-05T04:00"), item(3, "2026-11-05T09:00"), item(4, "2026-11-10T04:00")], NOW)
    expect(out.days.map((d) => [d.day, ids(d.rows)])).toEqual([
      ["2026-11-03", [1]],
      ["2026-11-04", [2]],
      ["2026-11-05", [3]],
      ["2026-11-09", [4]],
    ])
    const nights = dueSoon([item(1, "2026-11-05T03:00"), item(2, "2026-11-05T04:00"), item(3, "2026-11-05T09:00")], NOW)
    expect(nights.days.map((d) => [d.day, ids(d.rows)])).toEqual([["2026-11-04", [2]], ["2026-11-05", [1, 3]]]) // 3am's is that night's own day
    const afterMidnight = dueSoon([item(1, "2026-11-04T04:00")], toMin("2026-11-04T01:00"))
    expect(afterMidnight.overdue).toEqual([])
    expect(afterMidnight.days.map((d) => d.day)).toEqual(["2026-11-04"]) // still today's, and named so
  })

  it("keeps overdue work that still matters on top, and leaves off what stopped mattering at its due", () => {
    const out = dueSoon(
      [
        item(1, "2026-11-02T23:59"), // a hard deadline: still to do
        item(2, "2026-11-01T23:59", { firmness: "soft" }),
        item(3, "2026-11-02T12:00", { pointless_late: true }),
        item(4, "2026-10-30T23:59", { fading_late: true }), // a late reading
        item(5, "2026-11-03T21:00"), // an hour ago
        item(6, "2026-11-02T23:59", { status: "done" }),
      ],
      NOW,
    )
    expect(ids(out.overdue)).toEqual([1, 5])
    expect(out.days).toEqual([])
  })

  it("leaves out meals and other soft repeats, whose due only ends their window", () => {
    const out = dueSoon(
      [
        item(1, "2026-11-04T14:30", { title: "Lunch", firmness: "soft", series_id: 7 }),
        item(2, "2026-11-02T14:30", { title: "Lunch", firmness: "soft", series_id: 7 }),
        item(3, "2026-11-05T23:59", { title: "Weekly quiz", series_id: 8 }), // a hard repeat is a deadline
      ],
      NOW,
    )
    expect(out.overdue).toEqual([])
    expect(out.days.flatMap((d) => ids(d.rows))).toEqual([3])
  })

  it("says which work Friday has late or hasn't found time for", () => {
    const late = [{ item_id: 1, hours: 3 }, { item_id: 2, hours: 0, planned: false }]
    const out = dueSoon([item(1, "2026-11-04T17:00"), item(2, "2026-11-01T17:00"), item(3, "2026-11-04T18:00")], NOW, late)
    expect(out.overdue[0].late).toEqual(late[1])
    expect(out.days[0].rows.map((r) => r.late?.hours)).toEqual([3, undefined])
  })

  it("names days the way you say them", () => {
    expect(dayLabel("2026-11-03", "2026-11-03")).toBe("Today")
    expect(dayLabel("2026-11-04", "2026-11-03")).toBe("Tomorrow")
    expect(dayLabel("2026-11-06", "2026-11-03")).toBe("Fri 6")
  })

  it("says how long work has been overdue", () => {
    expect(overdueBy("2026-11-03T21:30", NOW)).toBe("just overdue")
    expect(overdueBy("2026-11-03T17:00", NOW)).toBe("5h overdue")
    expect(overdueBy("2026-11-02T22:00", NOW)).toBe("1 day overdue")
    expect(overdueBy("2026-10-30T12:00", NOW)).toBe("4 days overdue")
  })
})

// glass box: the rule for what still matters, and the edges of the week

describe("dueSoon's edges", () => {
  it("still matters: hard, and neither fading nor pointless once late", () => {
    expect(stillMatters(item(1, "x"))).toBe(true)
    expect(stillMatters(item(1, "x", { firmness: "soft" }))).toBe(false)
    expect(stillMatters(item(1, "x", { firmness: "none" }))).toBe(false)
    expect(stillMatters(item(1, "x", { fading_late: true }))).toBe(false)
    expect(stillMatters(item(1, "x", { pointless_late: true }))).toBe(false)
  })

  it("a deadline: a one-off, or a repeat that is hard", () => {
    expect(isDeadline(item(1, "x", { firmness: "soft" }))).toBe(true)
    expect(isDeadline(item(1, "x", { series_id: 3 }))).toBe(true)
    expect(isDeadline(item(1, "x", { series_id: 3, firmness: "soft" }))).toBe(false)
  })

  it("work due this very minute is due today, not overdue", () => {
    const out = dueSoon([item(1, "2026-11-03T22:00")], NOW)
    expect(out.overdue).toEqual([])
    expect(ids(out.days[0].rows)).toEqual([1])
  })

  it("soft work still to come is listed: only its lateness stops it mattering", () => {
    expect(ids(dueSoon([item(1, "2026-11-04T23:59", { firmness: "soft" })], NOW).days[0].rows)).toEqual([1])
  })

  it("every open item due in the window lands in exactly one day, days in order", () => {
    const items = Array.from({ length: 60 }, (_, n) => item(n, `2026-11-${String(3 + (n % 9)).padStart(2, "0")}T${String(n % 24).padStart(2, "0")}:00`))
    const out = dueSoon(items, NOW)
    const listed = out.days.flatMap((d) => ids(d.rows))
    expect(new Set(listed).size).toBe(listed.length)
    // 24 Dec, the audit: at 4am, your day start, it's the end of the day before
    const dayOf = (i: Item) => (i.due!.endsWith("T04:00") ? addDays(i.due!.slice(0, 10), -1) : i.due!.slice(0, 10))
    expect(items.some((i) => i.due!.endsWith("T04:00"))).toBe(true)
    const expected = items.filter((i) => toMin(i.due!) >= NOW && dayOf(i) < "2026-11-10").map((i) => i.id)
    expect([...listed].sort((a, b) => a - b)).toEqual([...expected].sort((a, b) => a - b))
    expect(out.days.map((d) => d.day)).toEqual([...out.days.map((d) => d.day)].sort())
    for (const d of out.days) expect(d.rows.every((r) => dayOf(r.item) === d.day)).toBe(true)
  })
})

// 24 Dec, the audit: a weekly problem set ("every friday") is due as Saturday starts, 4am. Its row said "due Fri, end of
// day" under "Sat 24", and on the Friday itself it was under Tomorrow; one due at the end of the last day was left out
describe("work due at the end of a day, kept as the next day's start", () => {
  const FRI_END = "2026-10-24T04:00"
  const names = (now: string, due = FRI_END) => dueGroups([item(1, due, { series_id: 7 })], toMin(now)).map((g) => g.name)
  it("is under the day it's the end of, all week", () => {
    expect(names("2026-10-21T14:00")).toEqual(["Fri 23"])
    expect(names("2026-10-22T14:00")).toEqual(["Tomorrow"])
    expect(names("2026-10-23T14:00")).toEqual(["Today"])
  })
  it("shares that day with what's due by the clock on it, in order", () => {
    const groups = dueGroups([item(1, FRI_END, { series_id: 7 }), item(2, "2026-10-23T23:59"), item(3, "2026-10-24T09:00")], toMin("2026-10-21T14:00"))
    expect(groups.map((g) => [g.name, g.items.map((i) => i.id)])).toEqual([["Fri 23", [2, 1]], ["Sat 24", [3]]])
  })
  it("and one due in the small hours, before your day starts, is under the day it says, once each", () => {
    const groups = dueGroups([item(1, FRI_END, { series_id: 7 }), item(2, "2026-10-24T01:00"), item(3, "2026-10-23T09:00")], toMin("2026-10-21T14:00"))
    expect(groups.map((g) => [g.name, g.items.map((i) => i.id)])).toEqual([["Fri 23", [3, 1]], ["Sat 24", [2]]])
  })
  it("is listed on the last of the seven days, and not a day before its week comes", () => {
    expect(names("2026-10-17T14:00")).toEqual(["Fri 23"])
    expect(names("2026-10-16T14:00")).toEqual([])
  })
  it("is still today's in the small hours before it's due, never under a day gone by, and overdue after", () => {
    expect(names("2026-10-24T01:30")).toEqual(["Today"])
    expect(names("2026-10-24T04:30")).toEqual(["Overdue"])
  })
})

describe("the to-do drawer's Due view", () => {
  it("is Overdue in red, then each day by name", () => {
    const groups = dueGroups([item(1, "2026-11-02T23:59"), item(2, "2026-11-03T23:00"), item(3, "2026-11-04T09:00"), item(4, "2026-11-06T12:00")], NOW)
    expect(groups.map((g) => [g.name, g.items.map((i) => i.id), !!g.red])).toEqual([
      ["Overdue", [1], true],
      ["Today", [2], false],
      ["Tomorrow", [3], false],
      ["Fri 6", [4], false],
    ])
    expect(groups[0].overdue).toBe(true)
  })

  it("has no Overdue group when nothing overdue still matters", () => {
    expect(dueGroups([item(1, "2026-11-02T23:59", { firmness: "soft" })], NOW)).toEqual([])
  })

  it("carries the plan's late work to each row", () => {
    const groups = dueGroups([item(1, "2026-11-04T09:00")], NOW, [{ item_id: 1, hours: 2 }])
    expect(groups[0].late?.get(1)).toEqual({ item_id: 1, hours: 2 })
  })
})

describe("what a row says of Friday's lateness", () => {
  it("says how late, or that there's no time for it", () => {
    expect(lateWarning(undefined)).toBeNull()
    expect(lateWarning({ item_id: 1, hours: 0.5 })).toBe("Friday has it 30m late")
    expect(lateWarning({ item_id: 1, hours: 2.25 })).toBe("Friday has it 2h 15m late")
    expect(lateWarning({ item_id: 1, hours: 14.8 })).toBe("Friday has it 14h 45m late")
    // the same words as the To-do row, the Plan page's note and the Inbox (lateBy): 30 hours is a day, not "30h"
    expect(lateWarning({ item_id: 1, hours: 30 })).toBe("Friday has it 1 day late")
    expect(lateWarning({ item_id: 1, hours: 0, planned: false })).toBe("Friday has no time for it")
  })
})
