/// <reference lib="webworker" />
// The service worker (DESIGN §18.11): the app shell offline, and the last answer to each query when fridayd can't be
// reached (marked so the app shows its offline banner). Plain Cache API; vite-plugin-pwa only injects the list of
// files to keep. (Web Push went with notifications, 27 Oct.)

declare const self: ServiceWorkerGlobalScope & { __WB_MANIFEST: { url: string; revision: string | null }[] }

const SHELL = "friday-shell"
const DATA = "friday-data"
const OFFLINE_HEADER = "x-friday-offline" // read by api/client.ts

self.addEventListener("install", (event) => {
  // The plugin lists the manifest's icons a second time, and addAll refuses duplicates.
  const files = [...new Set(["/", ...self.__WB_MANIFEST.map((f) => (f.url.startsWith("/") ? f.url : `/${f.url}`))])]
  event.waitUntil(
    caches
      .delete(SHELL)
      .then(() => caches.open(SHELL))
      .then((cache) => cache.addAll(files))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener("activate", (event) => event.waitUntil(Promise.all([self.clients.claim(), tidyAll()])))

self.addEventListener("fetch", (event) => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname === "/events") return
  if (url.pathname.startsWith("/api/q/")) event.respondWith(lastKnown(request, event))
  else if (request.mode === "navigate") event.respondWith(fetch(request).catch(() => shell("/")))
  // A file the cache doesn't have (a newer build's) comes from the network; otherwise a new build loads blank.
  else if (!url.pathname.startsWith("/api/")) event.respondWith(cached(request).then((hit) => hit ?? fetch(request)))
})

async function cached(request: Request | string): Promise<Response | undefined> {
  return caches.match(request, { cacheName: SHELL })
}

async function shell(request: Request | string): Promise<Response> {
  return (await cached(request)) ?? Response.error()
}

// How many answers to one question are kept, the newest (23 Dec, the audit: every range of days ever opened, and every
// piece of text ever searched for, was kept for good).
const KEEP = 20

/** What a copy answers: its question, by name; null for what you searched for, which isn't kept. */
function question(request: Request): string | null {
  const url = new URL(request.url)
  return url.searchParams.has("text") ? null : url.pathname
}

/** Keeps an answer, and lets the oldest of its question go. */
async function keep(request: Request, answer: Response): Promise<void> {
  const mine = question(request)
  if (!mine) return
  const cache = await caches.open(DATA)
  await cache.put(request, answer)
  const alike = (await cache.keys()).filter((r) => question(r) === mine) // the oldest first, as they were put
  await Promise.all(alike.slice(0, -KEEP).map((r) => cache.delete(r)))
}

/** What piled up before there was a limit. */
async function tidyAll(): Promise<void> {
  const cache = await caches.open(DATA)
  const seen = new Map<string | null, number>()
  for (const r of [...(await cache.keys())].reverse()) {
    const mine = question(r)
    const nth = (seen.get(mine) ?? 0) + 1
    seen.set(mine, nth)
    if (mine === null || nth > KEEP) await cache.delete(r)
  }
}

/** The network's answer, kept; without a network, the last one kept, marked as such. */
async function lastKnown(request: Request, event: ExtendableEvent): Promise<Response> {
  try {
    const response = await fetch(request)
    // on its own: with no room to keep it, a good answer is still the answer (23 Dec, the audit: an old one was shown)
    if (response.ok) event.waitUntil(keep(request, response.clone()).catch(() => undefined))
    return response
  } catch (error) {
    const kept = await caches.match(request, { cacheName: DATA })
    if (!kept) throw error
    const headers = new Headers(kept.headers)
    headers.set(OFFLINE_HEADER, "1")
    return new Response(await kept.blob(), { status: kept.status, headers })
  }
}
