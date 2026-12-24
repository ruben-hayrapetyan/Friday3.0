// The Mac app's menus and hotkeys (Mac/Sources/HostAction.swift): each arrives as a `friday:host`
// event, so the Mac app and the page share one implementation of every action. A browser never sends one.

import { useEffect, useRef } from "react"
import { fromMin } from "@/lib/time"
import { monthStart } from "@/plan/MonthView"
import type { CalendarPlace, View } from "./ShellContext"

export type HostName =
  | "newEvent"
  | "newTodo"
  | "search"
  | "ask"
  | "today"
  | "previous"
  | "next"
  | "view"
  | "drawer"
  | "go"
  | "ways"
  | "shove"
  | "pace"
  | "brief"
  | "tour"
  | "setup"
  | "triage"
  | "join"

export interface HostRequest {
  action: HostName
  argument?: string
  why?: string // newTodo: why Friday didn't add this to-do, which came by a link (23 Dec)
}

const NAMES = new Set<string>(["newEvent", "newTodo", "search", "ask", "today", "previous", "next", "view", "drawer", "go", "ways", "shove", "pace", "brief", "triage", "tour", "setup", "join"])
// "/review" stays for a Mac app built before Review moved into the Inbox: its menu still sends it, and it opens the Inbox.
const PAGES = ["/", "/todo", "/projects", "/review", "/inbox", "/insights", "/body", "/rules", "/settings"]

/** The request in an event's detail, or null for anything Friday doesn't know. */
export function readHost(detail: unknown): HostRequest | null {
  if (typeof detail !== "object" || detail === null) return null
  const { action: name, argument, why } = detail as Record<string, unknown>
  if (typeof name !== "string" || !NAMES.has(name)) return null
  const action = name as HostName
  if (argument !== undefined && typeof argument !== "string") return null
  if (why !== undefined && typeof why !== "string") return null
  if (action === "view" && !["day", "three", "week", "month"].includes(argument ?? "")) return null
  if (action === "go" && !PAGES.some((p) => argument === p || (p !== "/" && argument?.startsWith(`${p}/`)))) return null
  if (action === "join" && !/^[A-Za-z0-9_-]{16,}$/.test(argument ?? "")) return null // an invite (H233), nothing else
  return { action, ...(argument === undefined ? {} : { argument }), ...(why === undefined ? {} : { why }) }
}

export function shiftMonth(first: string, by: number): string {
  const y = Number(first.slice(0, 4))
  const m = Number(first.slice(5, 7)) - 1 + by
  return new Date(Date.UTC(y, m, 1)).toISOString().slice(0, 10)
}

/** What the calendar shows of the view you chose: a week in a window too narrow to read one is its day. */
export const shownView = (view: View, weekFits: boolean): View => (view === 7 && !weekFits ? 1 : view)

/** Where the calendar goes for today, previous, next or a view; null when the request doesn't move it. It steps by what
 * it shows (24 Dec, the audit: seven days from the menu, of a week drawn as one day), and keeps the view you chose. */
export function placeAfter(request: HostRequest, place: CalendarPlace, today: string, weekFits = true): CalendarPlace | null {
  // A day, three days or a week are centered on `first` (lib/time.ts pageStart), so they step from it.
  const center = place.first ?? today
  const shown = place.view === "month" ? (place.first ?? monthStart(today)) : center
  const view = shownView(place.view, weekFits)
  const step = (by: number) => ({
    view: place.view,
    first: view === "month" ? shiftMonth(shown, by) : addDaysTo(center, by * view),
  })
  switch (request.action) {
    case "today":
      return { view: place.view, first: null }
    case "previous":
      return step(-1)
    case "next":
      return step(1)
    case "view":
      return switchView(place, request.argument === "day" ? 1 : request.argument === "three" ? 3 : request.argument === "week" ? 7 : "month", today)
    default:
      return null
  }
}

/** The calendar in another view, still on the day you're looking at: the View buttons, the keys and the Mac app's menus
 * all change it so (the audit, 12 Nov: the buttons went back to today). A month starts on the 1st; out of this month
 * to the days goes around today (the audit, 12 Nov: m then w showed the week around the 1st), out of another month
 * from its first day. */
export function switchView(place: CalendarPlace, view: View, today: string): CalendarPlace {
  const center = place.first ?? today
  if (view === "month") return { view, first: monthStart(center) }
  const thisMonth = place.view === "month" && monthStart(center) === monthStart(today)
  return { view, first: thisMonth ? null : place.first }
}

function addDaysTo(date: string, days: number): string {
  const d = new Date(`${date}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

/** A new event from the menu starts on the next whole hour, as a double-click on that hour would. */
export function nextHour(nowMinutes: number): string {
  return fromMin(Math.floor(nowMinutes / 60) * 60 + 60)
}

// What was asked before anything here could do it: a friday:// link that starts Friday is told to the page while its
// first answers, or your OK to the terms, are still to come (23 Dec: it opened the Plan, not its page). The last thing
// asked is done, not every menu item pressed at the terms, one over the other (24 Dec, the audit); an invite and a to-do
// Friday refused, which nothing else tells you of, are never lost to a later one.
const early: HostRequest[] = []
let listening = 0
const kept = (r: HostRequest) => r.action === "join" || !!r.why
globalThis.window?.addEventListener("friday:host", (e) => { // (none in a test without a page)
  const request = listening ? null : readHost((e as CustomEvent).detail)
  if (!request) return
  const again = JSON.stringify(request)
  early.splice(0, early.length, ...early.filter((r) => kept(r) && JSON.stringify(r) !== again), request)
})

export function useHost(handle: (request: HostRequest) => void): void {
  const current = useRef(handle)
  current.current = handle
  useEffect(() => {
    const listen = (e: Event) => {
      const request = readHost((e as CustomEvent).detail)
      if (request) current.current(request)
    }
    window.addEventListener("friday:host", listen)
    listening++
    for (const request of early.splice(0)) current.current(request)
    return () => {
      listening--
      window.removeEventListener("friday:host", listen)
    }
  }, [])
}
