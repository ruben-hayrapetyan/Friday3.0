// 23 Dec, the audit: a step ticked, or given another length, in a project's popup showed nothing until the projects
// were read again, and a second click in between was refused ("That's done already"). What `done`, `reopen` and
// `edit` show at once is shown on the Projects page too, where a step is one of its project's and prep its exam's; a
// refusal puts both back (hooks/useCommand.ts OPTIMISTIC).
import { QueryClient } from "@tanstack/react-query"
import { describe, expect, it } from "vitest"
import { laneOf } from "@/hooks/useCommand"
import { itemEdited, markedDone, markedOpen } from "./instant"

const item = (id: number, over: object = {}) => ({ id, title: `T${id}`, status: "todo", length_by: "you", duration_min: 120, remaining_min: 120, done_min: 0, ...over })

function page() {
  const client = new QueryClient()
  client.setQueryData(["projects"], [
    { item: item(1), children: [item(2), item(3)] },
    { item: item(4), children: [item(5)] },
  ])
  client.setQueryData(["exams"], [{ item: item(10), prep: [{ item: item(11), blocks: [] }, { item: item(12), blocks: [] }] }])
  const read = () => {
    const projects = client.getQueryData<{ item: { id: number }; children: { id: number; status: string; duration_min: number; title: string }[] }[]>(["projects"])!
    const exams = client.getQueryData<{ item: { id: number; title: string }; prep: { item: { id: number; status: string; duration_min: number } }[] }[]>(["exams"])!
    return { projects, exams }
  }
  return { client, read }
}

describe("on the Projects page, at once", () => {
  it("a step ticked is done, and opened again is not; the others stay as they are", () => {
    const { client, read } = page()
    markedDone(client, { id: 3 })
    expect(read().projects.map((p) => p.children.map((c) => c.status))).toEqual([["todo", "done"], ["todo"]])
    markedOpen(client, { id: 3 })
    expect(read().projects.map((p) => p.children.map((c) => c.status))).toEqual([["todo", "todo"], ["todo"]])
  })
  it("so is an exam's prep", () => {
    const { client, read } = page()
    markedDone(client, { id: 11 })
    expect(read().exams[0].prep.map((p) => p.item.status)).toEqual(["done", "todo"])
    markedOpen(client, { id: 11 })
    expect(read().exams[0].prep.map((p) => p.item.status)).toEqual(["todo", "todo"])
  })
  it("a step's or prep's new length and name are what the edit says", () => {
    const { client, read } = page()
    itemEdited(client, { id: 2, duration_min: 30 })
    itemEdited(client, { id: 5, title: "Sources read" })
    itemEdited(client, { id: 12, duration_min: 240 })
    itemEdited(client, { id: 10, title: "Final" })
    expect(read().projects[0].children.map((c) => c.duration_min)).toEqual([30, 120])
    expect(read().projects[1].children[0].title).toBe("Sources read")
    expect(read().exams[0].prep.map((p) => p.item.duration_min)).toEqual([120, 240])
    expect(read().exams[0].item.title).toBe("Final")
  })
  it("and nothing is made up while the page hasn't read them", () => {
    const client = new QueryClient()
    markedDone(client, { id: 3 })
    itemEdited(client, { id: 3, title: "x" })
    expect(client.getQueryData(["projects"])).toBeUndefined()
    expect(client.getQueryData(["exams"])).toBeUndefined()
  })
})

describe("steps added one after another", () => {
  // 23 Dec, the audit: the second of two typed quickly waits for the first, so they stand in the order you typed them
  it("wait their turn in their project, and nobody else's", () => {
    expect(laneOf({ text: "Lay bricks", parent_id: 4 })).toBe("steps 4")
    expect(laneOf({ parent_id: 4, ids: [6, 5] })).toBe("steps 4") // moved after they're in
    expect(laneOf({ text: "Laundry" })).toBeNull()
    expect(laneOf({ id: 9, parent_id: 4 })).toBe("id 9")
  })
})
