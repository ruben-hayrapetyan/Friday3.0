import { readFileSync } from "node:fs"
import { join } from "node:path"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { between, type Devices, type Going, inStep, open, pair, run, seal } from "./post"

const bytes = (words: string) => new TextEncoder().encode(words)
const words = (of: Uint8Array | undefined) => new TextDecoder().decode(of)
// the same letter a computer's Friday opens (tests/devices/test_carrier.py)
const KEPT = JSON.parse(readFileSync(join(__dirname, "../../../tests/devices/sealed.json"), "utf8")) as { key: string; said: string; sealed: string }
const sealedThen = () => Uint8Array.from(Buffer.from(KEPT.sealed, "hex"))

describe("sealing", () => {
  it("opens what it sealed, and never seals the same twice", async () => {
    const sealed = await seal(KEPT.key, bytes("Essay due Friday"))
    expect(words(await open(KEPT.key, sealed))).toBe("Essay due Friday")
    expect(words(sealed)).not.toContain("Essay")
    expect(await seal(KEPT.key, bytes("Essay due Friday"))).not.toEqual(sealed)
  })

  it("opens what a computer's Friday sealed", async () => {
    expect(words(await open(KEPT.key, sealedThen()))).toBe(KEPT.said)
  })

  it.each([0, 1, 20, -1])("doesn't open one changed at %i on the way", async (at) => {
    const sealed = sealedThen()
    sealed[at < 0 ? sealed.length + at : at] ^= 3
    expect(await open(KEPT.key, sealed)).toBeUndefined()
  })

  it("doesn't open one with another's key, nor what isn't a letter", async () => {
    expect(await open("00" + KEPT.key.slice(2), sealedThen())).toBeUndefined()
    for (const length of [0, 1, 10, 20]) expect(await open(KEPT.key, sealedThen().slice(0, length))).toBeUndefined()
  })
})

const hex = (of: Uint8Array) => Buffer.from(of).toString("hex")

describe("a key two devices have between them", () => {
  it("is worked out alike by both, and by nobody else", async () => {
    const [laptop, phone, thief] = await Promise.all([pair(), pair(), pair()])
    const ours = hex(await between(hex(laptop[0]), hex(phone[1])))
    expect(hex(await between(hex(phone[0]), hex(laptop[1])))).toBe(ours)
    expect(ours).toHaveLength(64)
    expect(hex(await between(hex(thief[0]), hex(phone[1])))).not.toBe(ours)
  })

  it("is the same with a computer's Friday (tests/devices/test_carrier.py)", async () => {
    const PAIRS = JSON.parse(readFileSync(join(__dirname, "../../../tests/devices/pairs.json"), "utf8")) as Record<"python" | "browser", { private: string; public: string }> & { between: string }
    expect(hex(await between(PAIRS.browser.private, PAIRS.python.public))).toBe(PAIRS.between)
  })
})

/** Steps as Python has them: each what it asks, and the last what came of it. Keeps what it was answered. */
function steps(...asks: unknown[][]): Going & { told: unknown[]; let_go: number } {
  const going = {
    told: [] as unknown[],
    let_go: 0,
    next(reply?: unknown) {
      going.told.push(reply)
      return { toJs: () => asks[going.told.length - 1] as never, destroy: () => void going.let_go++ }
    },
  }
  return going
}
const python = (of: object) => ({ python: of })

describe("steps", () => {
  afterEach(() => vi.unstubAllGlobals())

  it("asks the postbox as it's told, and hands on what came", async () => {
    const fetch = vi.fn(async () => new Response("came", { status: 404 }))
    vi.stubGlobal("fetch", fetch)
    const going = steps(["fetch", "POST", "letters?upto=3", "abc", bytes("sealed"), 25], ["done", "all"])
    expect(await run(going, python)).toBe("all")
    const [at, how] = fetch.mock.calls[0] as unknown as [string, RequestInit]
    expect([at, how.method, how.headers]).toEqual(["/post/letters?upto=3", "POST", { authorization: "abc" }]) // the address is in no URL
    expect(going.told).toEqual([undefined, { python: [404, bytes("came")] }])
    expect(going.let_go).toBe(2) // nothing of Python's is held on to
  })

  it("makes a pair, and works out a key", async () => {
    const [mine, theirs] = await Promise.all([pair(), pair()])
    const going = steps(["pair"], ["between", hex(mine[0]), hex(theirs[1])], ["done", null])
    await run(going, python)
    const [, made, key] = going.told as { python: Uint8Array | Uint8Array[] }[]
    expect((made.python as Uint8Array[]).map((half) => half.length)).toEqual([138, 65])
    expect(hex(key.python as Uint8Array)).toBe(hex(await between(hex(theirs[0]), hex(mine[1]))))
  })

  it("says so when nothing came", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")))
    const going = steps(["fetch", "GET", "letters", "abc", undefined, 0], ["done", null])
    await run(going, python)
    expect(going.told[1]).toEqual({ python: [0, new Uint8Array()] })
  })

  it("seals and opens", async () => {
    const going = steps(["open", KEPT.key, sealedThen()], ["open", KEPT.key, bytes("no")], ["seal", KEPT.key, bytes("said")], ["done", null])
    await run(going, python)
    const [, opened, not, sealed] = going.told as { python: Uint8Array }[]
    expect([words(opened.python), not]).toEqual([KEPT.said, undefined])
    expect(sealed.python[0]).toBe(1)
  })
})

describe("in step", () => {
  let joined = false
  let heard: ((again: unknown) => void)[] = []
  let telling = 0 // at once
  const after = vi.fn()
  const devices: Devices = {
    joined: () => joined,
    hear: () => steps(["fetch", "GET", "letters", "", undefined, 25], ["done", 0]),
    send: () => steps(["seal", KEPT.key, bytes("")], ["done", true]),
    asked: () => steps(["done", [200, "{}"]]),
  }
  beforeEach(() => {
    vi.useFakeTimers()
    ;[joined, heard, telling] = [false, [], 0]
    after.mockClear()
    vi.stubGlobal("self", new EventTarget())
    vi.stubGlobal("fetch", () => new Promise((answer) => heard.push(() => answer(new Response("")))))
    vi.spyOn(devices, "hear")
    vi.spyOn(devices, "send").mockImplementation(() => {
      expect(++telling).toBe(1)
      return { next: () => ({ toJs: () => ["done", true], destroy: () => void telling-- }) }
    })
  })
  afterEach(() => (vi.useRealTimers(), vi.unstubAllGlobals(), vi.restoreAllMocks()))
  const later = (ms: number) => vi.advanceTimersByTimeAsync(ms)

  it("a Friday on its own asks nothing of any postbox", async () => {
    const mine = inStep(devices, python, after)
    mine.changed()
    await later(120_000)
    expect([devices.hear, devices.send].map((f) => vi.mocked(f).mock.calls.length)).toEqual([0, 0])
  })

  it("begins once a device is added, and listens once however often you add", async () => {
    const mine = inStep(devices, python, after)
    joined = true
    expect(await mine.ask("POST", "/api/devices/invite", "{}")).toEqual([200, "{}"])
    await mine.ask("POST", "/api/devices/invite", "{}")
    await later(0)
    expect(devices.hear).toHaveBeenCalledTimes(1)
  })

  it("tells what you changed in one go once, a moment later", async () => {
    joined = true
    const mine = inStep(devices, python, after)
    for (let n = 0; n < 5; n++) mine.changed(), await later(100)
    expect(devices.send).not.toHaveBeenCalled()
    await later(300)
    expect(devices.send).toHaveBeenCalledTimes(1)
  })

  it("listens again at once when a letter came, but not without end to a postbox that doesn't wait", async () => {
    joined = true
    inStep(devices, python, after)
    await later(30_000)
    heard.pop()!(0)
    await later(0)
    expect([after.mock.calls.length > 0, vi.mocked(devices.hear).mock.calls.length]).toEqual([true, 2])
    heard.pop()!(0) // at once
    await later(900)
    expect(devices.hear).toHaveBeenCalledTimes(2)
    await later(200)
    expect(devices.hear).toHaveBeenCalledTimes(3)
  })

  it("listens at once after you've asked for something, though it wasn't going to for a minute", async () => {
    joined = true
    vi.spyOn(devices, "hear").mockImplementation(() => steps(["done", 60])) // as one that left the others
    const mine = inStep(devices, python, after)
    await later(30_000)
    expect(devices.hear).toHaveBeenCalledTimes(1)
    await mine.ask("POST", "/api/devices/join", "{}")
    await later(0)
    expect(devices.hear).toHaveBeenCalledTimes(2)
  })

  it("tries again as soon as there's internet", async () => {
    joined = true
    vi.spyOn(devices, "hear").mockImplementation(() => steps(["done", 60]))
    inStep(devices, python, after)
    await later(30_000)
    expect(devices.hear).toHaveBeenCalledTimes(1)
    self.dispatchEvent(new Event("online"))
    await later(0)
    expect(devices.hear).toHaveBeenCalledTimes(2)
  })

  it("goes on after something went wrong", async () => {
    joined = true
    vi.spyOn(devices, "hear").mockImplementation(() => ({
      next: () => {
        throw new Error("a bug")
      },
    }))
    const mine = inStep(devices, python, after)
    await later(61_000)
    expect(devices.hear).toHaveBeenCalledTimes(2)
    vi.spyOn(devices, "asked").mockImplementationOnce(() => ({
      next: () => {
        throw new Error("a bug")
      },
    }))
    await expect(mine.ask("POST", "/api/devices/join", "{}")).rejects.toThrow("a bug")
    expect(await mine.ask("GET", "/api/devices", undefined)).toEqual([200, "{}"])
  })
})
