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

// 24 Dec, change 7: with a length of Friday's, how much is done moves how long it takes, and the details already hold
// what each share would leave (`left_if`), so the bar and the sentence are right before the answer.
describe("a length of Friday's", () => {
  const left_if = Array.from({ length: 21 }, (_, n) => (20 - n) * 15)
  const friday = { id: 7, status: "todo", amount: "fixed", length_by: "friday", guess_min: 240, duration_min: 270, done_min: 150, timed_min: 150, remaining_min: 120, share: null, length_range: [200, 400] } as unknown as Item
  const open = (item: Item, more: Record<string, unknown> = {}) => {
    const c = new QueryClient()
    c.setQueryData(["item", 7], { item, blocks: [], left_if })
    c.setQueryData(["items", { status: "all" }], [item])
    for (const [k, v] of Object.entries(more)) c.setQueryData([k], v)
    return c
  }

  it("is as the server will say, in its details and its row", () => {
    const c = open(friday)
    progressSet(c, { id: 7, share: 0.5 })
    for (const i of [detail(c, 7), listed(c, 7)]) expect(i).toMatchObject({ share: 0.5, done_min: 150, timed_min: 150, remaining_min: 150, duration_min: 300 })
  })

  it("said with little of it timed, that share of the guess is done", () => {
    const c = open({ ...friday, done_min: 0, timed_min: 0, duration_min: 240, remaining_min: 240 } as Item)
    progressSet(c, { id: 7, share: 0.75 })
    expect(detail(c, 7)).toMatchObject({ share: 0.75, done_min: 180, timed_min: 0, remaining_min: 75 })
  })

  it("Start over: nothing done, nothing said, all of the guess", () => {
    const c = open(friday)
    progressSet(c, { id: 7, share: 0 })
    expect(detail(c, 7)).toMatchObject({ share: null, done_min: 0, timed_min: 0, remaining_min: 300, duration_min: 300 })
  })

  it("while it's timed, the time so far is counted in, and its timer goes on from now", () => {
    const c = open({ ...friday, left_after: [120, 110] } as Item, { status: { timer: { item_id: 7, title: "x", started: "2026-12-24T09:00", elapsed_s: 1800, at: Date.now() }, alongside: [] } })
    progressSet(c, { id: 7, share: 0.5 })
    expect(detail(c, 7)).toMatchObject({ share: 0.5, done_min: 180, timed_min: 180, remaining_min: 150 })
    expect(detail(c, 7)?.left_after?.[0]).toBe(150)
    expect(c.getQueryData<{ timer: { elapsed_s: number } }>(["status"])?.timer.elapsed_s).toBe(0)
  })
})
