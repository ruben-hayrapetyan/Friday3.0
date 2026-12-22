// A length shows the moment it's picked (22 Dec: "Friday decides" waited for the list to be read again, and looked as if
// it did nothing): yours as you gave it, Friday's as the open details already say it would be.
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import type { Item, Schemas } from "@/api/client"
import { itemEdited } from "./instant"

const ITEM = { id: 7, title: "Problem set 4", duration_min: 120, done_min: 30, remaining_min: 90, length_by: "you", estimate: null, preset: "Assignment" } as unknown as Item
const GUESS = { minutes: 195, detail: { method: "similar", like: 1, range_min: [200, 200] } }

function client(item: Item = ITEM, guess: Schemas["GuessOut"] | null = GUESS) {
  const c = new QueryClient()
  c.setQueryData(["item", item.id], { item, blocks: [], guess })
  c.setQueryData(["items"], [item, { ...item, id: 8 }])
  return c
}
const both = (c: QueryClient) => [c.getQueryData<{ item: Item }>(["item", 7])?.item, c.getQueryData<Item[]>(["items"])?.[0]] as Item[]

describe("a length picked, before the server answers", () => {
  it("yours: the length, whose it is and what's left of it, in the list and the details", () => {
    const c = client()
    itemEdited(c, { id: 7, duration_min: 60 })
    for (const i of both(c)) expect(i).toMatchObject({ duration_min: 60, length_by: "you", remaining_min: 30 })
    expect(c.getQueryData<Item[]>(["items"])?.[1].duration_min).toBe(120) // another one's stays
  })

  it("Friday decides: what the details say it would be", () => {
    const c = client()
    itemEdited(c, { id: 7, duration_min: null })
    for (const i of both(c)) expect(i).toMatchObject({ duration_min: 195, length_by: "friday", remaining_min: 165, estimate: GUESS.detail })
  })

  it("nothing to go by: it keeps its length until the server answers, never shown with none", () => {
    const c = client(ITEM, null)
    itemEdited(c, { id: 7, duration_min: null })
    for (const i of both(c)) expect(i).toMatchObject({ duration_min: 120, length_by: "you" })
  })

  it("shorter than what's done of it leaves none left, not less than none", () => {
    const c = client()
    itemEdited(c, { id: 7, duration_min: 15 })
    expect(both(c)[0].remaining_min).toBe(0)
  })

  it("another edit leaves the length alone, and a goal has none to set", () => {
    const c = client()
    itemEdited(c, { id: 7, title: "Problem set 5" })
    expect(both(c)[0]).toMatchObject({ title: "Problem set 5", duration_min: 120, length_by: "you" })
    const goal = client({ ...ITEM, length_by: null, duration_min: null, remaining_min: null } as unknown as Item)
    itemEdited(goal, { id: 7, duration_min: 60 })
    expect(both(goal)[0].duration_min).toBeNull()
  })
})
