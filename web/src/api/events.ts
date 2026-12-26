// Live updates over SSE (DESIGN §18.2). Each server event refreshes the queries it affects. A change's quick
// placement comes with the plan query itself until the solver's plan replaces it; ghosts are what Other ways lays
// over the calendar.

import { type Query, type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useEffect } from "react"
import { forgetAll } from "@/lib/forgetAll"
import type { Block } from "./client"
import { events, IN_THE_APP, type Stream } from "./wire"

export const GHOSTS = ["ghosts"] as const

const EVERYTHING = "*"
const REFRESH: Record<string, string[]> = {
  // Every command sends it, and any query may read what a command changed (rules, tokens, calendars, mail…), so a
  // list kept by hand here went stale whenever a page was added.
  "items.changed": [EVERYTHING],
  "plan.changed": ["plan", "lighten", "now", "items", "item", "calendar", "vacation_day", "status", "why", "review", "projects", "exams", "ongoing_projects", "projects_finished", "project_options", "load", "triage", "brief", "week", "rule_clashes", "changes", "whatif"], // a try too: something done while trying (23 Dec, the audit: it stayed drawn, unfinished)
  // the night's questions: comparisons, and which of two clashing rules should win (server/jobs.py)
  "status.changed": ["status", "questions", "rule_clashes"],
  // A change's quick placement, made after it answered (server/placer.py): the calendar, the Now bar and an item's own
  // details show it (23 Dec, the audit: two times for one to-do until the replan landed).
  "plan.provisional": ["plan", "now", "item"],
  // A downloaded Friday looked for a newer version (commands/updates.py): the popup and Settings → Updates.
  "updates.changed": ["updates"],
}

// What the commands you click most change (the server names the command with items.changed, server/app.py
// announce): the to-dos and what's read from them, not settings, rules, terms, meals or sleep. Any other command
// still refreshes everything; the plan's own queries come with plan.changed once it's planned again (12 Nov: a click
// had the page read some 35 things at once, and the next click waited behind them).
const WORK = ["items", "item", "status", "now", "calendar", "vacation_day", "review", "week_review", "projects", "exams", "ongoing_projects", "projects_finished", "project_options", "inbox", "to_review", "duplicates", "questions", "asks_later", "apart", "insights", "load", "triage", "brief", "why", "why_not", "rule_totals", "series_list", "log_list", "events", "changes"]
const BY_COMMAND: Record<string, string[]> = Object.fromEntries([
  ...["suggestion_reject", "suggestion_restore", "done", "reopen", "drop", "stop", "pin", "unpin", "skip", "settle", "depend", "undepend", "event_hold", "event_keep", "event_choice", "reorder", "progress", "log", "stuck", "sitting_edit", "sitting_delete", "review_task"].map((c) => [c, WORK]),
  // A tag these name is made when it's new: the tags too (24 Dec, the audit: "#biology" typed for the first time wore its
  // kind's color, and no Tag menu had it, until something else had the page read everything).
  ...["add", "edit", "suggestion_accept", "batch_accept"].map((c) => [c, [...WORK, "areas"]]),
  // It ends another timer's sitting, which the calendar draws, and no plan.changed comes: a start changes none (24 Dec,
  // the audit: the 40 minutes just worked were gone from the calendar). A meal's routine started is a meal eaten.
  ["start", [...WORK, "plan", "meals"]],
  ...["meal_start", "meal_end", "meal_skip", "meal_log", "meal_edit", "meal_remove"].map((c) => [c, [...WORK, "meals"]]),
  ...["sleep_mark", "sleep_mark_edit", "sleep_mark_remove", "nap_start", "nap_end"].map((c) => [c, [...WORK, "sleep"]]),
])

/** The query keys (by their first part) an event makes stale; "*" is all of them. `command`: the one that changed
 * things, for items.changed. */
export function refreshFor(event: string, command?: string): string[] {
  if (event === "items.changed" && command && BY_COMMAND[command]) return BY_COMMAND[command]
  return REFRESH[event] ?? []
}

export function setGhosts(client: QueryClient, ghosts: Block[]): void {
  client.setQueryData(GHOSTS, ghosts)
}

/** Whether the live stream is open: while it is, its events refresh what changed and a command needn't do it too. */
export let streamLive = false

// Events close together refresh once (12 Nov: a command's items.changed, then plan.changed, then its own refresh, each
// read the page's queries again): what they make stale is gathered for a moment, then read once.
const GATHER_MS = 120
const gathered = new Map<QueryClient, { keys: Set<string>; since: number }>()

// While a change you made is on its way the page already shows it, so nothing is read again until Friday has it: a
// read in between answers from before it (23 Dec, the audit: two to-dos ticked quickly, the second's tick flicked off
// and on again when the first one's refresh came). Never for longer than HOLD_MS: on the iPhone, for as long as the app
// waits for your Mac (iPhone/Sources/Pages.swift patience).
export const HOLD_MS = IN_THE_APP ? 45_000 : 3000
const onTheirWay = new WeakMap<QueryClient, number>()

/** A change shown before Friday has it; what this returns is called once Friday has answered. */
export function changeSent(client: QueryClient): () => void {
  const count = (by: number) => onTheirWay.set(client, (onTheirWay.get(client) ?? 0) + by)
  count(1)
  return () => void count(-1)
}

export function refresh(client: QueryClient, event: string, command?: string): void {
  staleSoon(client, refreshFor(event, command))
}

/** Marks these query families stale (EVERYTHING: all) once the moment's events are in. */
export function staleSoon(client: QueryClient, keys: string[]): void {
  const now = gathered.get(client)
  if (now) {
    for (const k of keys) now.keys.add(k)
    return
  }
  gathered.set(client, { keys: new Set(keys), since: Date.now() })
  setTimeout(() => flush(client), GATHER_MS)
}

function flush(client: QueryClient): void {
  const pending = gathered.get(client)
  if (!pending) return
  if (onTheirWay.get(client) && Date.now() - pending.since < HOLD_MS) return void setTimeout(() => flush(client), GATHER_MS)
  gathered.delete(client)
  const all = pending.keys.has(EVERYTHING)
  // Ghosts are put there by hand (Other ways' preview): refetching them would only empty them.
  askAgain(client, (q) => q.queryKey[0] !== GHOSTS[0] && (all || pending.keys.has(String(q.queryKey[0]))))
}

/** Marks these queries stale and reads those on the page again. A page's first read still on its way isn't asked again
 * by that, and may answer from before the change: once it's in, it's asked again (24 Dec: the page kept the older answer
 * until something else changed). */
function askAgain(client: QueryClient, predicate: (q: Query) => boolean): void {
  const stale = { predicate }
  const first = client.getQueryCache().findAll({ ...stale, fetchStatus: "fetching" }).filter((q) => q.state.data === undefined)
  void client.invalidateQueries(stale)
  for (const q of first) void q.promise?.then(() => client.invalidateQueries({ queryKey: q.queryKey, exact: true }), () => undefined)
}

/** Events sent while the stream wasn't open are lost: once it's back, refresh everything; the first time it opens,
 * whatever was asked before it opened (8 Nov: Friday's update, found a second after launch, never popped up). */
export function refreshMissed(client: QueryClient, dropped: boolean, opened: number): void {
  askAgain(client, (q) => dropped || (q.queryKey[0] !== GHOSTS[0] && (q.state.fetchStatus === "fetching" || q.state.dataUpdatedAt < opened)))
}

/** How long a tab is out of sight before it lets its live stream go. A browser allows six connections to one address,
 * over all its tabs, and each stream holds one (24 Dec, the audit: with six tabs of Friday, none could load or save). */
export const HIDDEN_MS = 60_000

/** Friday's own window (the Mac app's, or the Linux one's): one page, which goes on hearing while it's hidden. */
const ownWindow = () => !!(window as unknown as { webkit?: { messageHandlers?: { friday?: unknown } } }).webkit?.messageHandlers?.friday

export function useServerEvents(): void {
  const client = useQueryClient()
  useEffect(() => {
    let dropped = false
    let source: Stream | null = null
    let leaving: ReturnType<typeof setTimeout> | undefined
    const open = () => {
      const mine = (source = events())
      mine.onerror = () => {
        dropped = true
        streamLive = false
      }
      mine.onopen = () => {
        refreshMissed(client, dropped, Date.now())
        dropped = false
        streamLive = true
      }
      mine.addEventListener("erased", () => void forgetAll().then(() => location.reload()))
      for (const event of Object.keys(REFRESH)) {
        mine.addEventListener(event, (e) => {
          if (event === "plan.changed") setGhosts(client, [])
          let command: string | undefined
          try {
            command = (JSON.parse((e as MessageEvent).data ?? "{}") as { command?: string }).command
          } catch {
            command = undefined
          }
          refresh(client, event, command)
        })
      }
    }
    const close = () => {
      source?.close()
      source = null
      dropped = true // what's sent meanwhile is missed, as on a stream that dropped
      streamLive = false
    }
    const seen = () => {
      clearTimeout(leaving)
      if (document.visibilityState === "hidden") leaving = ownWindow() ? undefined : setTimeout(close, HIDDEN_MS)
      else if (!source) open()
    }
    open()
    document.addEventListener("visibilitychange", seen)
    return () => {
      document.removeEventListener("visibilitychange", seen)
      clearTimeout(leaving)
      close()
    }
  }, [client])
}
