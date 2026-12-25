// The web app and the Friday inside its page (change 1): a question goes over as it would to the server, and what comes
// back reads as the server's answer. The other side here is made up; the real one is asked in a real Chrome
// (e2e/in-page.mjs).
import { describe, expect, it, vi } from "vitest"
import { CouldNotStart } from "../api/wire"
import { linkTo, type Port } from "./link"
import type { FromFriday, ToFriday } from "./messages"

function madeUp() {
  const sent: ToFriday[] = []
  const port: Port = { postMessage: (m) => void sent.push(m), onmessage: null }
  return { port, sent, says: (m: FromFriday) => port.onmessage?.({ data: m } as MessageEvent<FromFriday>) }
}

describe("a question to the Friday in the page", () => {
  it("goes over whole, and its answer reads as the server's", async () => {
    const friday = madeUp()
    const answer = linkTo(friday.port).ask("/api/c/add?preview=true", { method: "POST", headers: { "Idempotency-Key": "k" }, body: '{"text":"essay"}' })
    expect(friday.sent).toEqual([{ id: 1, method: "POST", url: "/api/c/add?preview=true", headers: { "idempotency-key": "k" }, body: '{"text":"essay"}' }])
    friday.says({ id: 1, status: 422, body: '{"field":"due","message":"no such day"}' })
    const said = await answer
    expect([said.ok, said.status, await said.json()]).toEqual([false, 422, { field: "due", message: "no such day" }])
  })

  it("is a reading when nothing else is said", () => {
    const friday = madeUp()
    void linkTo(friday.port).ask("/api/q/status")
    expect(friday.sent).toEqual([{ id: 1, method: "GET", url: "/api/q/status", headers: {}, body: null }])
  })

  it("gets its own answer, whatever order they come in", async () => {
    const friday = madeUp()
    const { ask } = linkTo(friday.port)
    const [first, second] = [ask("/api/q/plan"), ask("/api/q/items")]
    friday.says({ id: 2, status: 200, body: '"items"' })
    friday.says({ id: 1, status: 200, body: '"plan"' })
    expect([await (await first).json(), await (await second).json()]).toEqual(["plan", "items"])
  })

  it("can be given up: its answer is dropped, and one given up before it's asked never goes", async () => {
    const friday = madeUp()
    const { ask } = linkTo(friday.port)
    const stop = new AbortController()
    const answer = ask("/api/q/ask", { signal: stop.signal })
    stop.abort()
    await expect(answer).rejects.toMatchObject({ name: "AbortError" })
    friday.says({ id: 1, status: 200, body: "{}" }) // nobody waits for it: nothing happens
    await expect(ask("/api/q/plan", { signal: stop.signal })).rejects.toMatchObject({ name: "AbortError" })
    expect(friday.sent).toHaveLength(1)
  })

  it("carries a file each way as it is: a backup you chose, and one to keep", async () => {
    const friday = madeUp()
    const { ask } = linkTo(friday.port)
    const [chosen, kept] = [new Uint8Array([83, 0, 255, 10]), new Uint8Array([0, 200, 13, 10])]
    const brought = ask("/api/backup", { method: "POST", body: new Blob([chosen]) })
    await vi.waitFor(() => expect(friday.sent).toHaveLength(1))
    expect(friday.sent[0].body).toEqual(chosen)
    friday.says({ id: 1, status: 200, body: '{"file":"chosen.db"}' })
    expect(await (await brought).json()).toEqual({ file: "chosen.db" })
    const saved = ask("/api/backup")
    friday.says({ id: 2, status: 200, body: kept })
    expect(new Uint8Array(await (await saved).arrayBuffer())).toEqual(kept)
  })

  it("opens the page again for a newer version, once every change made here is answered", async () => {
    const friday = madeUp()
    const again = vi.fn()
    const { ask } = linkTo(friday.port, again)
    void ask("/api/q/plan") // a reading: the newer page reads for itself
    const added = ask("/api/c/add", { method: "POST", body: '{"text":"essay"}' })
    friday.says({ newer: true })
    expect(again, "the essay isn't kept yet").not.toHaveBeenCalled()
    friday.says({ id: 2, status: 200, body: "{}" })
    expect((await added).ok).toBe(true)
    expect(again).toHaveBeenCalledTimes(1)
  })

  it("opens it at once when nothing's waiting, or only a reading that's sent as a change is, given up", async () => {
    const [friday, again, stop] = [madeUp(), vi.fn(), new AbortController()]
    const { ask } = linkTo(friday.port, again)
    const fit = ask("/api/q/fit", { method: "POST", body: "{}", signal: stop.signal })
    friday.says({ newer: true })
    expect(again).toHaveBeenCalledTimes(1)
    stop.abort()
    await expect(fit).rejects.toMatchObject({ name: "AbortError" })
    const other = [madeUp(), vi.fn()] as const
    linkTo(...([other[0].port, other[1]] as const))
    other[0].says({ newer: true })
    expect(other[1]).toHaveBeenCalledTimes(1)
  })

  it("fails as a server that can't be reached when Friday couldn't be started, then and after", async () => {
    const friday = madeUp()
    const { ask } = linkTo(friday.port)
    const waiting = ask("/api/q/status")
    friday.says({ failed: "Python didn't load" })
    await expect(waiting).rejects.toThrow(new CouldNotStart("Python didn't load"))
    await expect(ask("/api/q/status")).rejects.toThrow("Python didn't load")
  })
})

describe("what the Friday in the page tells", () => {
  it("is heard as the server's events are", () => {
    const friday = madeUp()
    const stream = linkTo(friday.port).events()
    const heard = vi.fn()
    const opened = vi.fn()
    stream.onopen = opened
    stream.addEventListener("items.changed", (e) => heard((e as MessageEvent).data))
    friday.says({ ready: true })
    friday.says({ event: "items.changed", data: '{"command":"add"}' })
    friday.says({ event: "plan.changed", data: "{}" })
    expect(opened).toHaveBeenCalledTimes(1)
    expect(heard.mock.calls).toEqual([['{"command":"add"}']])
    stream.close()
    friday.says({ event: "items.changed", data: "{}" })
    expect(heard).toHaveBeenCalledTimes(1)
  })

  it("is open at once for one that begins to listen later", async () => {
    const friday = madeUp()
    const link = linkTo(friday.port)
    link.events()
    friday.says({ ready: true })
    const late = link.events()
    const opened = vi.fn()
    late.onopen = opened
    await Promise.resolve()
    expect(opened).toHaveBeenCalledTimes(1)
  })
})
