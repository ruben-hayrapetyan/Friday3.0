// Where the app's questions go: the server on this computer, unless Friday runs inside the page (change 1).
import { afterEach, describe, expect, it, vi } from "vitest"
import { command, query } from "./client"
import { setWire, THE_SERVER } from "./wire"

afterEach(() => (setWire(THE_SERVER), vi.unstubAllGlobals()))

describe("the app's questions", () => {
  it("go to the server, by whatever fetch there is as they're asked", async () => {
    const fetched = vi.fn(async (_url: string, _init?: RequestInit) => new Response("[]", { status: 200 }))
    vi.stubGlobal("fetch", fetched)
    expect(await query("items")).toEqual([])
    expect(fetched.mock.calls[0][0]).toBe("/api/q/items")
  })

  it("all go to the Friday in the page once there is one, and none to a server", async () => {
    const fetched = vi.fn()
    vi.stubGlobal("fetch", fetched)
    const asked: string[] = []
    setWire({ ask: async (url) => (asked.push(url), new Response("{}", { status: 200 })), events: THE_SERVER.events })
    await query("items", { limit: 3 } as never)
    await command("done", { id: 1 } as never)
    expect(asked).toEqual(["/api/q/items?limit=3", "/api/c/done"])
    expect(fetched).not.toHaveBeenCalled()
  })
})
