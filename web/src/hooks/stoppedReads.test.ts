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
})
