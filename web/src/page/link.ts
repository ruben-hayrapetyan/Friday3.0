// The app's side of the Friday inside its page: questions go to the worker it runs in (worker.ts) and come back by
// number, as they'd go to the server, and what it tells is heard as the server's live updates are.
import { CouldNotStart, type Stream, type Wire } from "../api/wire"
import { changes, type Body, type FromFriday, type ToFriday } from "./messages"

/** The worker, as much of one as is used. */
export type Port = { postMessage: (message: ToFriday) => void; onmessage: ((e: MessageEvent<FromFriday>) => void) | null }

const typed = (body: Body) => ({ "content-type": typeof body === "string" ? "application/json" : "application/octet-stream" })

/** `again` opens the page again, once a newer version is open in another tab: this one's then too. */
export function linkTo(port: Port, again: () => void = () => location.reload()): Wire {
  const waiting = new Map<number, { change: boolean; answered: (r: Response) => void; failed: (e: unknown) => void }>()
  const streams = new Set<Live>()
  let asked = 0
  let ready = false
  let failure: Error | null = null
  let newer = false

  /** To the newer version, but not before what you did here is kept. */
  function goOver(): void {
    if (!newer || [...waiting.values()].some((w) => w.change)) return
    newer = false
    again()
  }

  port.onmessage = ({ data: said }) => {
    if ("id" in said) {
      waiting.get(said.id)?.answered(new Response(said.body, { status: said.status, headers: typed(said.body) }))
      waiting.delete(said.id)
      goOver()
    } else if ("newer" in said) {
      newer = true
      goOver()
    } else if ("event" in said) {
      for (const s of streams) s.dispatchEvent(new MessageEvent(said.event, { data: said.data }))
    } else if ("ready" in said) {
      ready = true
      for (const s of streams) s.opened()
    } else {
      failure = new CouldNotStart(said.failed)
      for (const w of waiting.values()) w.failed(failure)
      waiting.clear()
    }
  }

  return {
    ask: async (url, init = {}) => {
      const body = init.body instanceof Blob ? new Uint8Array(await init.body.arrayBuffer()) : ((init.body as string | null | undefined) ?? null)
      return new Promise((answered, failed) => {
        const { signal } = init
        const given = () => new DOMException("No longer wanted", "AbortError")
        if (failure || signal?.aborted) return failed(failure ?? given())
        const id = ++asked
        const method = init.method ?? "GET"
        waiting.set(id, { change: changes({ method, url }), answered, failed })
        signal?.addEventListener("abort", () => (waiting.delete(id), failed(given()), goOver()), { once: true })
        port.postMessage({ id, method, url, headers: Object.fromEntries(new Headers(init.headers)), body })
      })
    },
    events: () => {
      const stream = new Live(() => streams.delete(stream))
      streams.add(stream)
      if (ready) queueMicrotask(() => stream.opened()) // its `onopen` is set once it's made
      return stream
    },
  }
}

class Live extends EventTarget implements Stream {
  onopen: Stream["onopen"] = null
  onerror: Stream["onerror"] = null
  close: () => void

  constructor(closed: () => void) {
    super()
    this.close = closed
  }

  opened(): void {
    this.onopen?.(new Event("open"))
  }
}
