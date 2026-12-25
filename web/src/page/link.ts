// The app's side of the Friday inside its page: questions go to the worker it runs in (worker.ts) and come back by
// number, as they'd go to the server, and what it tells is heard as the server's live updates are.
import type { Stream, Wire } from "../api/wire"

export type ToFriday = { id: number; method: string; url: string; headers: Record<string, string>; body: string | null }
export type FromFriday =
  | { id: number; status: number; body: string }
  | { event: string; data: string }
  | { ready: true }
  | { failed: string }

/** The worker, as much of one as is used. */
export type Port = { postMessage: (message: ToFriday) => void; onmessage: ((e: MessageEvent<FromFriday>) => void) | null }

const JSON_SAID = { "content-type": "application/json" }

export function linkTo(port: Port): Wire {
  const waiting = new Map<number, { answered: (r: Response) => void; failed: (e: unknown) => void }>()
  const streams = new Set<Live>()
  let asked = 0
  let ready = false
  let failure: Error | null = null

  port.onmessage = ({ data: said }) => {
    if ("id" in said) {
      waiting.get(said.id)?.answered(new Response(said.body, { status: said.status, headers: JSON_SAID }))
      waiting.delete(said.id)
    } else if ("event" in said) {
      for (const s of streams) s.dispatchEvent(new MessageEvent(said.event, { data: said.data }))
    } else if ("ready" in said) {
      ready = true
      for (const s of streams) s.opened()
    } else {
      failure = new Error(said.failed)
      for (const w of waiting.values()) w.failed(failure)
      waiting.clear()
    }
  }

  return {
    ask: (url, init = {}) =>
      new Promise((answered, failed) => {
        const { signal } = init
        const given = () => new DOMException("No longer wanted", "AbortError")
        if (failure || signal?.aborted) return failed(failure ?? given())
        const id = ++asked
        waiting.set(id, { answered, failed })
        signal?.addEventListener("abort", () => (waiting.delete(id), failed(given())), { once: true })
        port.postMessage({ id, method: init.method ?? "GET", url, headers: Object.fromEntries(new Headers(init.headers)), body: (init.body as string | null | undefined) ?? null })
      }),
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
