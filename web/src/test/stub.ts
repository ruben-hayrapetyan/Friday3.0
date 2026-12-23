// An answer of the server's made in the test (23 Dec, the audit): what the page does when a read fails, comes late, or
// says what the sample never would. Everything else still reaches the real Friday. Call the function it returns in a
// finally: it puts fetch back.

/** Every `name` query or command is answered by `reply`: JSON to send, a Response, or a promise of either (one that
 * rejects is a server that didn't answer); undefined lets the call through. `asked` has each call's address and body. */
export function stub(name: string, reply: (body: unknown, url: string) => unknown) {
  const real = globalThis.fetch
  const asked: { url: string; body: unknown }[] = []
  const stubbed = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    if (!new RegExp(`/api/[qc]/${name}(\\?|$)`).test(url)) return real(input, init)
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : null
    asked.push({ url, body })
    const stopped = new Promise<never>((_, no) => init?.signal?.addEventListener("abort", () => no(new DOMException("Stopped", "AbortError"))))
    const said = await Promise.race([Promise.resolve().then(() => reply(body, url)), stopped])
    if (said === undefined) return real(input, init)
    return said instanceof Response ? said : new Response(JSON.stringify(said), { status: 200, headers: { "content-type": "application/json" } })
  }) as typeof fetch
  globalThis.fetch = stubbed
  window.fetch = stubbed
  return {
    asked,
    restore: () => {
      globalThis.fetch = real
      window.fetch = real
    },
  }
}

/** A server that isn't there: what fetch does when nothing answers. */
export const noAnswer = () => Promise.reject(new TypeError("Failed to fetch"))

/** An answer that comes when you say. */
export function later<T>() {
  let give!: (said: T) => void
  const promise = new Promise<T>((go) => (give = go))
  return { promise, give }
}
