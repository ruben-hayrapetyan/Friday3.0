// How much is done, set by hand, shown before the server answers (6 Dec: Start over left the bar full for over ten
// seconds on a busy Mac, until the item was read again): the item's detail and every list holding it, as the server
// will count it.
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { progressSet } from "./instant"

type Item = Schemas["ItemOut"]
const item = (id: number, done_min: number, remaining_min: number | null) => ({ id, done_min, remaining_min }) as unknown as Item

function client(...items: Item[]) {
  const c = new QueryClient()
  for (const i of items) c.setQueryData(["item", i.id], { item: i, blocks: [] })
  c.setQueryData(["items", { status: "all" }], items)
  return c
}
const detail = (c: QueryClient, id: number) => c.getQueryData<{ item: Item }>(["item", id])?.item
const listed = (c: QueryClient, id: number) => c.getQueryData<Item[]>(["items", { status: "all" }])?.find((i) => i.id === id)
const minutes = (i?: Item) => i && [i.done_min, i.remaining_min]

describe("progress set by hand", () => {
  it("Start over: nothing done, all of it left, in its detail and its list", () => {
    const c = client(item(1, 120, 120))
    progressSet(c, { id: 1, share: 0 })
    expect(minutes(detail(c, 1))).toEqual([0, 240])
    expect(minutes(listed(c, 1))).toEqual([0, 240])
  })
  it("all of it: none left", () => {
    const c = client(item(1, 30, 90))
    progressSet(c, { id: 1, share: 1 })
    expect(minutes(detail(c, 1))).toEqual([120, 0])
  })
  it("a share of its whole length, to the minute, as the server rounds it", () => {
    const c = client(item(1, 0, 125))
    progressSet(c, { id: 1, share: 0.25 })
    expect(minutes(detail(c, 1))).toEqual([31, 94])
  })
  it("only that item changes", () => {
    const c = client(item(1, 60, 60), item(2, 10, 50))
    progressSet(c, { id: 1, share: 0 })
    expect(minutes(listed(c, 2))).toEqual([10, 50])
    expect(minutes(detail(c, 2))).toEqual([10, 50])
  })
  it("an item with no length left to share, or no input, is left as it is", () => {
    const c = client(item(1, 30, null))
    progressSet(c, { id: 1, share: 0 })
    progressSet(c, null)
    progressSet(c, { id: 1 })
    expect(minutes(detail(c, 1))).toEqual([30, null])
  })
})
