// A change shown at once stops reads under way of what it may change: one finishing after the change was drawn would
// bring back the list from before it. With the live stream on, as in the app, a stopped read was never made again,
// since the stream only refreshes what its events name. A page whose first read it was stayed empty, or showed the
// list as it was before (18 Dec: the Calendars page, while a setting changed). Each stopped read is made again once
// Friday has answered, or refused.
import { QueryClient, QueryObserver } from "@tanstack/react-query"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Toast } from "@/components/Toasts"

vi.mock("@/api/events", async (original) => ({ ...(await original<typeof import("@/api/events")>()), streamLive: true }))
const { clearLanes, runCommand } = await import("./useCommand")

afterEach(() => (vi.unstubAllGlobals(), clearLanes()))

describe("a read stopped by a change shown at once, with the live stream on", () => {
  it.each([
    [200, { command_id: 19, result: { message: "ok" } }],
    [422, { field: "name", message: "Not that one" }],
  ] as const)("is made again once Friday answers (%s)", async (status, body) => {
    const client = new QueryClient()
    const toast = (_: Toast) => {}
    let reads = 0
    const queryFn = () => (++reads === 1 ? new Promise<never>(() => {}) : Promise.resolve([{ id: 1, name: "School" }]))
    const unsubscribe = new QueryObserver(client, { queryKey: ["areas"], queryFn }).subscribe(() => {})
    await vi.waitFor(() => expect(reads).toBe(1))
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })))
    await runCommand(client, toast, "pace_delete", { name: "sprint" })
    await vi.waitFor(() => expect(client.getQueryData(["areas"])).toEqual([{ id: 1, name: "School" }]))
    unsubscribe()
  })

  it("only what was being read: a list read already isn't read again", async () => {
    const client = new QueryClient()
    let reads = 0
    const unsubscribe = new QueryObserver(client, { queryKey: ["areas"], queryFn: () => (++reads, Promise.resolve([])), staleTime: Infinity }).subscribe(() => {})
    await vi.waitFor(() => expect(client.getQueryState(["areas"])?.fetchStatus).toBe("idle")) // read, and done
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ command_id: 20, result: { message: "ok" } }), { status: 200 })))
    await runCommand(client, () => {}, "pace_delete", { name: "sprint" })
    await new Promise((r) => setTimeout(r, 400))
    expect(reads).toBe(1)
    unsubscribe()
  })

  // 24 Dec, the audit: calendars ticked one after another in a break's Pauses while Friday answered slowly. The read the
  // second tick stopped was made again as soon as Friday had answered it, with the third still on its way: the answer
  // had no third tick, the page put it off, and the fourth tick saved the list without it.
  it("waits for a change still on its way: a list ticked in quickly keeps every tick", async () => {
    const client = new QueryClient()
    let saved: string[] = []
    let hold: Promise<string[]> | null = null
    const reads: string[][] = []
    const queryFn = () => hold ?? Promise.resolve([...saved]).then((x) => (reads.push(x), x))
    const unsubscribe = new QueryObserver(client, { queryKey: ["areas"], queryFn, staleTime: Infinity }).subscribe(() => {})
    await vi.waitFor(() => expect(client.getQueryData(["areas"])).toEqual([]))
    const answers: (() => void)[] = []
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => new Promise<Response>((done) => {
        const { value } = JSON.parse(String(init.body)) as { value: string[] }
        answers.push(() => (saved = value, done(new Response(JSON.stringify({ command_id: 30 + answers.length, result: { message: "ok" } }), { status: 200 }))))
      })),
    )
    const tick = (name: string) => {
      const now = [...(client.getQueryData<string[]>(["areas"]) ?? []), name]
      return runCommand(client, () => {}, "settings_set", { key: "pauses", value: now } as never, { optimistic: (c) => void c.setQueryData(["areas"], now) })
    }
    const shown = () => client.getQueryData<string[]>(["areas"])
    hold = new Promise(() => {}) // the first tick's refresh, slow to answer
    void client.refetchQueries({ queryKey: ["areas"] })
    const work = tick("Work")
    await vi.waitFor(() => expect(answers.length).toBe(1))
    hold = null
    const school = tick("School")
    await new Promise((r) => setTimeout(r, 20))
    answers[0]()
    await work
    await vi.waitFor(() => expect(answers.length).toBe(2))
    expect(shown()).toEqual(["Work", "School"]) // the read stopped waits for School's answer
    await new Promise((r) => setTimeout(r, 300))
    expect(shown()).toEqual(["Work", "School"])
    const gym = tick("Gym")
    answers[1]()
    await vi.waitFor(() => expect(answers.length).toBe(3))
    answers[2]()
    await Promise.all([school, gym])
    expect(saved).toEqual(["Work", "School", "Gym"])
    await vi.waitFor(() => expect(reads.at(-1)).toEqual(["Work", "School", "Gym"])) // and read again once all are in
    expect(shown()).toEqual(["Work", "School", "Gym"])
    unsubscribe()
  })
})
