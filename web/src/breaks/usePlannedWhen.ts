// When a to-do is next planned, said everywhere a row says it (To-do, the drawer, search, a project's step): on a break
// day the day's list, since a break day has no times (breaks/).

import { useQuery } from "@tanstack/react-query"
import { query } from "@/api/client"
import { startWhen } from "@/lib/format"
import { plannedWords } from "./words"

export function usePlannedWhen(): (start: string, today: string) => string {
  const breaks = useQuery({ queryKey: ["vacations"], queryFn: () => query("vacations") }).data?.vacations ?? []
  return (start, today) => plannedWords(start, today, breaks, (at) => startWhen(at, today))
}

/** The same for a page that writes a session's own times: a break day's list ("Thu's list"), or null on any other day. */
export function useDayList(): (start: string, today: string) => string | null {
  const breaks = useQuery({ queryKey: ["vacations"], queryFn: () => query("vacations") }).data?.vacations ?? []
  return (start, today) => plannedWords(start, today, breaks, () => "") || null
}
