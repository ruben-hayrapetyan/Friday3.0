// Server state (DESIGN §18.2). Keys start with the query's name so server events can refresh them by name.

import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { type Block, query } from "@/api/client"
import { GHOSTS } from "@/api/events"
import { followServer } from "@/hooks/useClock"
import { usePending } from "@/plan/pending"

/** Friday's status, each timer with when it was read: its seconds are as of then (hooks/useClock.ts useElapsed). Every
 * reader of ["status"] asks through this, as they share one answer. */
export async function readStatus() {
  const status = await query("status")
  const at = Date.now()
  return { ...status, timer: status.timer && { ...status.timer, at }, alongside: status.alongside?.map((t) => ({ ...t, at })) }
}

export const useStatus = () => useQuery({ queryKey: ["status"], queryFn: readStatus })

// The clock moves what "now" means, so it is refetched every minute as well as on plan.changed.
export const useNow = () => useQuery({ queryKey: ["now"], queryFn: () => query("now"), refetchInterval: 60_000 })

export const useItems = () => useQuery({ queryKey: ["items"], queryFn: () => query("items", {}) })

export const useItem = (id: number | null) =>
  useQuery({ queryKey: ["item", id], queryFn: () => query("item", { id: id ?? 0 }), enabled: id !== null })

/** Blocks from now to the end of the planning horizon. */
export const useHorizon = () => useQuery({ queryKey: ["plan", "horizon"], queryFn: () => query("plan", {}) })

/** The plan the calendar reads (every ["plan", start, end] query asks for it alike, as they share a cache entry): with
 * a hidden calendar's events, marked `hidden_calendar`, for the plan's Show to switch on (plan/shown.ts). */
export const planWithHidden = (start: string, end: string) => query("plan", { start, end, with_hidden: true })

export const usePlan = (start: string, end: string) =>
  usePending(useQuery({ queryKey: ["plan", start, end], queryFn: () => planWithHidden(start, end) }))

/** These days. The page's clock follows Friday's from each answer, whatever page is open (24 Dec: only the Plan page
 * set it), never from one remembered or kept from before, whose `now` is when it was read (23 Dec, the audit). */
export const useCalendar = (start: string, days: number) =>
  useQuery({
    queryKey: ["calendar", start, days],
    queryFn: async () => {
      const out = await query("calendar", { start, days })
      followServer(out.now)
      return out
    },
  })

export const useAreas = () => useQuery({ queryKey: ["areas"], queryFn: () => query("areas") })

export const usePaces = () => useQuery({ queryKey: ["paces"], queryFn: () => query("paces") })

export const useWhy = (key: string | null) =>
  useQuery({ queryKey: ["why", key], queryFn: () => query("why", { key: key ?? "" }), enabled: key !== null })

export const useGhosts = () =>
  useQuery<Block[]>({ queryKey: GHOSTS, queryFn: () => [], staleTime: Infinity, gcTime: Infinity })

export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: () => query("settings") })

export const useProjects = () => useQuery({ queryKey: ["projects"], queryFn: () => query("projects") })

export const useExams = () => useQuery({ queryKey: ["exams"], queryFn: () => query("exams") })

// Tracked sleep (Settings → Schedule): checked each minute, since what the Now bar offers ("I'm up", "Going to bed")
// changes with the clock.
// `weeks`: Insights' period, which the cards' figures and days come from (30 Nov); two weeks elsewhere
// The keys, kept per period: what reads or changes the cache by hand uses these (now/instant.ts), not ["meals"].
export const sleepKey = (weeks = 2) => ["sleep", weeks] as const
export const mealsKey = (weeks = 2) => ["meals", weeks] as const
export const useSleep = (weeks = 2) => useQuery({ queryKey: sleepKey(weeks), queryFn: () => query("sleep", { weeks }), refetchInterval: 60_000, placeholderData: keepPreviousData })
export const useMeals = (weeks = 2) => useQuery({ queryKey: mealsKey(weeks), queryFn: () => query("meals", { weeks }), refetchInterval: 60_000, placeholderData: keepPreviousData })

export const useLoad = (weeks: number) =>
  useQuery({ queryKey: ["load", weeks], queryFn: () => query("load", { weeks }), retry: false })
