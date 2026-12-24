// The service worker's copies of what Friday last said (sw.ts), run with stand-ins for the browser's cache and network.
import { beforeEach, describe, expect, it, vi } from "vitest"

type Listener = (event: unknown) => void
const HOST = "http://friday.test"

/** The browser's cache, as far as the worker uses it: by address, the newest put last. */
function cacheOf(full = () => false) {
  const kept = new Map<string, Response>()
  return {
    kept,
    put: async (r: Request, answer: Response) => {
      if (full()) throw new DOMException("no room", "QuotaExceededError")
      kept.delete(r.url)
      kept.set(r.url, answer)
    },
    keys: async () => [...kept.keys()].map((url) => new Request(url)),
    delete: async (r: Request) => kept.delete(r.url),
    match: async (r: Request) => kept.get(r.url)?.clone(),
    addAll: async () => {},
  }
}

async function worker(network: () => Promise<Response>, full = () => false) {
  const listeners = new Map<string, Listener>()
  const data = cacheOf(full)
  vi.stubGlobal("self", { addEventListener: (name: string, run: Listener) => listeners.set(name, run), location: { origin: HOST }, clients: { claim: async () => {} }, skipWaiting: async () => {}, __WB_MANIFEST: [] })
  vi.stubGlobal("caches", { open: async () => data, match: async (r: Request) => data.match(r), delete: async () => true, keys: async () => ["friday-data"] })
  vi.stubGlobal("fetch", vi.fn(network))
  vi.resetModules()
  const file = new URL("./sw.ts", import.meta.url).pathname // by path: its types are the worker's, not the page's (tsconfig.sw.json)
  await import(/* @vite-ignore */ file)
  const waits: Promise<unknown>[] = []
  const waitUntil = (p: Promise<unknown>) => void waits.push(p)
  const settled = async () => {
    for (let n = -1; n !== waits.length; ) {
      n = waits.length
      await Promise.allSettled(waits)
    }
  }
  return {
    data,
    async read(path: string): Promise<Response> {
      let answer: Promise<Response> | undefined
      listeners.get("fetch")?.({ request: new Request(`${HOST}${path}`), respondWith: (r: Promise<Response>) => (answer = r), waitUntil })
      const out = await answer
      await settled()
      return out as Response
    },
    async activate() {
      listeners.get("activate")?.({ waitUntil })
      await settled()
    },
  }
}

const said = (text: string) => new Response(JSON.stringify(text), { status: 200 })

describe("the service worker's copies", () => {
  beforeEach(() => void vi.unstubAllGlobals())

  it("answer when the server doesn't, marked so", async () => {
    let up = true
    const w = await worker(async () => (up ? said("today") : Promise.reject(new TypeError("Failed to fetch"))))
    await w.read("/api/q/status")
    up = false
    const kept = await w.read("/api/q/status")
    expect(await kept.json()).toBe("today")
    expect(kept.headers.get("x-friday-offline")).toBe("1")
  })

  it("never stand in for a good answer when there's no room to keep it (23 Dec, the audit)", async () => {
    // Keeping the copy failed on a full disk, and the fresh answer was thrown away for an old one, marked offline
    let full = false
    let answer = "old"
    const w = await worker(async () => said(answer), () => full)
    await w.read("/api/q/status")
    full = true
    answer = "new"
    const out = await w.read("/api/q/status")
    expect(await out.json()).toBe("new")
    expect(out.headers.get("x-friday-offline")).toBeNull()
  })

  it("are a few of each question, the newest, and none of what you searched for (23 Dec, the audit)", async () => {
    // every range of days ever opened and every piece of text ever typed in Search was kept, for good
    const w = await worker(async () => said("an answer"))
    await w.read("/api/q/settings")
    for (let i = 0; i < 60; i++) await w.read(`/api/q/plan?start=2026-10-${i}`)
    await w.read("/api/q/events?text=den&limit=5")
    await w.read("/api/q/events?text=dentist&limit=5")
    const kept = [...w.data.kept.keys()].map((url) => url.replace(HOST, ""))
    expect(kept.filter((u) => u.includes("text="))).toEqual([])
    expect(kept.filter((u) => u.includes("/plan")).length).toBeLessThanOrEqual(20)
    expect(kept.at(-1)).toBe("/api/q/plan?start=2026-10-59") // the newest stays
    expect(kept).toContain("/api/q/settings") // and what's asked one way only is never pushed out by the rest
  })

  it("that piled up before are cleared out when a new worker starts", async () => {
    const w = await worker(async () => said("an answer"))
    for (let i = 0; i < 60; i++) w.data.kept.set(`${HOST}/api/q/calendar?start=${i}`, said("old"))
    w.data.kept.set(`${HOST}/api/q/events?text=dentist`, said("old"))
    await w.activate()
    const kept = [...w.data.kept.keys()]
    expect(kept.filter((u) => u.includes("text="))).toEqual([])
    expect(kept.length).toBeLessThanOrEqual(20)
    expect(kept.at(-1)).toContain("start=59")
  })
})

// 24 Dec, the audit: the copy the page runs on was let go before the new one was in, so an update cut short left none
describe("the page kept for when Friday is stopped", () => {
  /** A browser over several builds: what it keeps, by name, and a server that can go away in the middle. */
  function browser() {
    const kept = new Map<string, Map<string, string>>()
    let version = ""
    let fails = false
    const at = (r: Request | string) => (typeof r === "string" ? r : new URL(r.url).pathname)
    const open = async (name: string) => {
      if (!kept.has(name)) kept.set(name, new Map())
      const files = kept.get(name) as Map<string, string>
      return { addAll: async (urls: string[]) => { if (fails) throw new TypeError("Failed to fetch"); for (const url of urls) files.set(url, version) }, keys: async () => [], put: async () => {}, delete: async () => true } // all or none, as a browser's
    }
    const match = async (r: Request | string, { cacheName }: { cacheName: string }) => {
      const found = kept.get(cacheName)?.get(at(r))
      return found === undefined ? undefined : new Response(found)
    }
    /** A build's worker, read in and installed; it runs the page once it's activated. */
    async function build(name: string, files: { url: string; revision: string | null }[]) {
      version = name
      const listeners = new Map<string, Listener>()
      vi.stubGlobal("self", { addEventListener: (event: string, run: Listener) => listeners.set(event, run), location: { origin: HOST }, clients: { claim: async () => {} }, skipWaiting: async () => {}, __WB_MANIFEST: files })
      vi.stubGlobal("caches", { open, match, keys: async () => [...kept.keys()], delete: async (cache: string) => kept.delete(cache) })
      vi.stubGlobal("fetch", async () => Promise.reject(new TypeError("Failed to fetch"))) // Friday is stopped
      vi.resetModules()
      await import(/* @vite-ignore */ new URL("./sw.ts", import.meta.url).pathname)
      const run = async (event: string) => {
        const waits: Promise<unknown>[] = []
        listeners.get(event)?.({ waitUntil: (p: Promise<unknown>) => void waits.push(p) })
        await Promise.all(waits)
      }
      const page = async () => {
        let answer: Promise<Response> | undefined
        const request = Object.defineProperty(new Request(`${HOST}/`), "mode", { value: "navigate" })
        listeners.get("fetch")?.({ request, respondWith: (r: Promise<Response>) => (answer = r), waitUntil: () => {} })
        return (await answer)?.text()
      }
      return { install: () => run("install"), activate: () => run("activate"), page }
    }
    return { build, kept, cutOff: (on: boolean) => (fails = on) }
  }
  const files = (revision: string) => [{ url: "index.html", revision }, { url: `assets/index-${revision}.js`, revision: null }]

  it("stays the old build's when a new one's files can't all be read", async () => {
    const { build, cutOff } = browser()
    const old = await build("old", files("1"))
    await old.install()
    await old.activate()
    cutOff(true)
    const next = await build("new", files("2"))
    await expect(next.install()).rejects.toThrow()
    expect(await old.page()).toBe("old")
  })
  it("is the new build's once it runs, and the old one's is let go", async () => {
    const { build, kept } = browser()
    const old = await build("old", files("1"))
    await old.install()
    await old.activate()
    kept.set("friday-shell", new Map([["/", "from before builds had names"]]))
    const next = await build("new", files("2"))
    await next.install()
    expect(await old.page()).toBe("old") // still running the page
    await next.activate()
    expect(await next.page()).toBe("new")
    expect([...kept.keys()].filter((name) => name.startsWith("friday-shell"))).toHaveLength(1)
    expect(kept.has("friday-data")).toBe(true) // what Friday last said is no build's
  })
})
