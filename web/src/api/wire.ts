// How the app reaches Friday: its server on this computer, or, with no computer of its own to run on, the Friday inside
// the page (src/page/, change 1). Every question, change and live update goes through here.

/** The live updates, as much of an EventSource as the app uses. */
export type Stream = {
  onopen: ((e: Event) => void) | null
  onerror: ((e: Event) => void) | null
  addEventListener: (event: string, heard: (e: Event) => void) => void
  close: () => void
}

export type Wire = {
  ask: (url: string, init?: RequestInit) => Promise<Response>
  events: () => Stream
}

/** This page runs a Friday of its own (`vite build --mode page`). */
export const IN_PAGE = import.meta.env.MODE === "page"

/** These are Friday's pages in its iPhone app, answered by your Mac through your iCloud (`vite build --mode phone`). */
export const IN_THE_APP = import.meta.env.MODE === "phone"

/** How every read is made. `networkMode`: Friday's server is on this computer, so no Wi-Fi is no reason to wait (23 Dec,
 * the audit: with none, every read stopped, and a page showed nothing new and never finished loading). */
export const READS = { staleTime: 30_000, retry: 1, networkMode: "always" } as const

/** When an answer the page came with was given (page/start.ts firstAnswers): never by this Friday, so it's asked again. */
export const FROM_THE_BUILD = 0

/** The Friday in the page couldn't start; its message says why, and only opening the page again tries again. */
export class CouldNotStart extends Error {}

export const THE_SERVER: Wire = {
  ask: (...given) => fetch(...given),
  events: () => new EventSource("/events"),
}

let wire = THE_SERVER

export function setWire(to: Wire): void {
  wire = to
}

export const ask: Wire["ask"] = (...given) => wire.ask(...given)
export const events: Wire["events"] = () => wire.events()
