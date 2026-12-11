// The iPhone app lists To-do as the Mac does (11 Dec, the user: "what if you don't want to see it in sorted order but
// rather the order that you see it on the mac"): its Lists.swift copies these rules (grouped, sorter, dueGroups), and
// both are held to tests/phone/todo_views.json, whose `expected` this writes from the web's own functions when
// UPDATE_PHONE_VIEWS=1 and checks otherwise. A rule changed here fails this test until that file and the phone agree.
import { readFileSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"
import type { Block, Item } from "@/api/client"
import { dueGroups, type Late } from "@/lib/dueSoon"
import { toMin } from "@/lib/time"
import { withoutStepProjects } from "@/lib/todo"
import { GROUPS, grouped, plural, SORTS } from "./groups"

const FILE = join(__dirname, "..", "..", "..", "tests", "phone", "todo_views.json")
type Case = { today: string; now: string; items: Item[]; next: Record<string, string>; late: Late[]; done: Item[]; expected: Record<string, [string, number[]][]> }
const shared = JSON.parse(readFileSync(FILE, "utf8")) as Case

/** Every grouping and sort, and the Due view, as the Mac's To-do page and drawer list them; Done last when shown. */
function lists(c: Case): Record<string, [string, number[]][]> {
  const blocks = Object.entries(c.next).map(([id, start]) => ({ item_id: Number(id), start, end: start, key: `T${id}@${start}` }) as unknown as Block)
  const items = withoutStepProjects(c.items)
  const out: Record<string, [string, number[]][]> = {}
  for (const by of GROUPS)
    for (const sort of SORTS) {
      const groups = grouped([...items, ...c.done], blocks, c.today, by, sort, [], items)
      out[`${by}/${sort}`] = groups.map((g) => [by === "Kind" && g.name !== "Done" ? plural(g.name) : g.name, g.items.map((i) => i.id)])
    }
  out.Due = dueGroups(items, toMin(c.now), c.late).map((g) => [g.name, g.items.map((i) => i.id)])
  return out
}

describe("the To-do lists the iPhone app is held to", () => {
  it("are the web's own, for every grouping and sort and the Due view", () => {
    const made = lists(shared)
    if (process.env.UPDATE_PHONE_VIEWS === "1") writeFileSync(FILE, `${JSON.stringify({ ...shared, expected: made }, null, 2)}\n`)
    expect(made).toEqual(shared.expected)
    expect(Object.keys(made)).toHaveLength(13)
  })
})
