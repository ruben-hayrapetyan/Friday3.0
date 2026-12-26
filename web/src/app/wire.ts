// How Friday's pages in its iPhone app reach Friday (26 Dec, the user: Projects, Rules, Insights and Settings "Behind the
// eye, top left"): the app answers them (iPhone/Sources/PagesView.swift, Pages.swift), from what your Mac said last, and
// asks your Mac through your iCloud.

import type { Stream, Wire } from "@/api/wire"

type Answer = { status: number; body: string }
export type Said =
  | { ask: string; kept: boolean } // one of Friday's questions, by its path; kept: worth keeping for the next opening
  | { do: string; input: unknown } // a change, by its command
  | { go: string } // a place of the app's own: a day, a to-do
  | { drawn: true } // there's something to look at

type App = { postMessage: (said: Said) => Promise<Answer | null> }

const app = (): App | undefined => (window as unknown as { webkit?: { messageHandlers?: { fridayPages?: App } } }).webkit?.messageHandlers?.fridayPages

export const tell = (said: { go: string } | { drawn: true }): void => void app()?.postMessage(said).catch(() => undefined)

/** Asked anew with every few letters typed: each is of those words alone, so none is kept or asked again. */
const AS_YOU_TYPE = new Set(["rule_read", "parse"])

const refused = (message: string) => new Response(JSON.stringify({ message }), { status: 422 })

async function ask(url: string, init?: RequestInit): Promise<Response> {
  const at = new URL(url, "http://friday")
  const [, api, kind, name] = at.pathname.split("/")
  const given = init?.body == null ? undefined : (JSON.parse(String(init.body)) as unknown)
  const theirs = api === "api" ? app() : undefined
  let answer: Promise<Answer | null> | undefined
  if (kind === "q" && given === undefined) answer = theirs?.postMessage({ ask: at.pathname + at.search, kept: !AS_YOU_TYPE.has(name) })
  // a preview changes nothing and its answer is of that moment: sent as a change, it would be made
  if (kind === "c" && !at.search) answer = theirs?.postMessage({ do: name, input: given ?? {} })
  if (!answer) return refused("That's done in Friday on your Mac, not on your phone")
  const said = await Promise.race([answer, stopped(init?.signal)])
  if (!said) return refused("Friday's app didn't answer. Close this and open it again.")
  return new Response(said.body, { status: said.status, headers: { "content-type": "application/json" } })
}

/** Never, but when whoever asked stops waiting. */
function stopped(signal?: AbortSignal | null): Promise<never> {
  return new Promise((_, no) => {
    const stop = () => no(new DOMException("Stopped", "AbortError"))
    if (signal?.aborted) stop()
    else signal?.addEventListener("abort", stop, { once: true })
  })
}

/** Told by the app when something a page shows is another now: all of it is read again, from the app. */
function events(): Stream {
  const target = new EventTarget()
  const stream: Stream = {
    onopen: null,
    onerror: null,
    addEventListener: (event, heard) => target.addEventListener(event, heard),
    close: () => window.removeEventListener("friday:changed", hear),
  }
  const hear = () => void target.dispatchEvent(new MessageEvent("items.changed", { data: "{}" }))
  window.addEventListener("friday:changed", hear)
  queueMicrotask(() => stream.onopen?.(new Event("open")))
  return stream
}

export const throughTheApp: Wire = { ask, events }
