// What the Inbox reads, and the messages it makes of them (messages.ts): what only you can decide, the day's planned
// time to account for, sleep taps you missed, what came in from mail and calendars, copies, a go-over and repeating
// events to import. One list, and one count everywhere the Inbox is counted (29 Oct: "there are too many
// subcategories of inbox, simplify it and make everything just a message the user needs to deal with").

import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useMemo } from "react"
import { query, type Schemas } from "@/api/client"
import { useStatus } from "@/hooks/queries"
import { addDays } from "@/lib/time"
import { useShell } from "@/shell/ShellContext"
import { type Answer, settled, unanswer, useAnswers } from "./answers"
import { useAsks, useAsksReads } from "./asks"
import { type Message, messagesOf, waitingCount } from "./messages"

// When the list now shown was asked for: one read a moment before Friday had your answer comes in after it, and says it's
// still waiting (24 Dec, the audit: of two accepted quickly, the second went back to waiting, then left with no word)
const askedAt = new WeakMap<QueryClient, number>()
const readInbox = async ({ client }: { client: QueryClient }) => {
  const asked = Date.now()
  const inbox = await query("inbox")
  askedAt.set(client, asked)
  return inbox
}
export const useInbox = () => useQuery({ queryKey: ["inbox"], queryFn: readInbox })
export const useDuplicates = () => useQuery({ queryKey: ["duplicates"], queryFn: () => query("duplicates") })
export const useToReview = () => useQuery({ queryKey: ["to_review"], queryFn: () => query("to_review") })
const useReviewed = (date: string) => useQuery({ queryKey: ["review", date], queryFn: () => query("review", { date }) })
export const useReview = (date: string) => useReviewed(date).data
// one empty list, the same each time: a new [] each render while status loads re-made every message and looped
// (12 Nov: opening /inbox before status answered hit React's "Maximum update depth exceeded")
const NO_DECISIONS: Schemas["Decision"][] = []
export const useDecisions = (): Schemas["Decision"][] => useStatus().data?.decisions ?? NO_DECISIONS
export const useCalendarRepeats = () => useQuery({ queryKey: ["calendar_repeats"], queryFn: () => query("calendar_repeats") })

const NONE: Schemas["SuggestionOut"][] = []

/** Everything waiting in the Inbox, in order; `answered` are suggestions dealt with here, kept (grayed) after the
 * ones still to answer. */
export function useInboxMessages(answered: Schemas["SuggestionOut"][] = NONE): Message[] {
  const { today } = useShell()
  const yesterday = addDays(today, -1)
  const decisions = useDecisions()
  const before = useReview(yesterday)
  const now = useReview(today)
  const inbox = useInbox().data
  const copies = useDuplicates().data
  const again = useToReview().data
  const repeats = useCalendarRepeats().data
  const asks = useAsks()
  return useMemo(
    () =>
      messagesOf({
        decisions,
        days: [before, now].filter((d) => !!d).map((d) => ({ date: d.date, gaps: d.gaps ?? [], sleep: d.sleep ?? [] })),
        suggestions: inbox?.suggestions ?? [],
        answered,
        copies: copies?.groups ?? [],
        copySources: copies?.sources ?? {},
        again: again?.items ?? [],
        againSources: again?.sources ?? {},
        repeats: repeats ?? [],
        asks,
      }),
    [decisions, before, now, inbox, copies, again, repeats, answered, asks],
  )
}

/** What the messages are made of. `loaded`: every part was asked for once, so the one open holds from then on (the list
 * fills in by parts, the most pressing one opening as it does). `reading`: a part is still to come, so nothing waiting
 * isn't yet "all clear"; `error`: a part couldn't be read, and `again` asks for those (24 Dec, the audit: "Inbox is
 * clear" stood there before anything had been read, and for good when Friday couldn't be). */
export function useInboxRead(): { loaded: boolean; reading: boolean; error: unknown; again: () => void } {
  const { today } = useShell()
  const read = [useStatus(), useReviewed(addDays(today, -1)), useReviewed(today), useInbox(), useDuplicates(), useToReview(), useCalendarRepeats(), ...useAsksReads()]
  const unread = read.filter((q) => q.data === undefined)
  const failed = unread.filter((q) => q.isError)
  return { loaded: read.every((q) => q.isFetched), reading: unread.length > failed.length, error: failed[0]?.error ?? null, again: () => failed.forEach((q) => void q.refetch()) }
}

/** The answers that still hold against the server's list (answers.ts `settled`); one it lists as waiting again is let
 * go, so it's waiting here too. */
export function useLiveAnswers(): Answer[] {
  const all = useAnswers()
  const client = useQueryClient()
  const inbox = useInbox()
  const live = useMemo(() => {
    const listed = new Set((inbox.data?.suggestions ?? []).map((s) => s.id))
    return settled(all, listed, askedAt.get(client) ?? inbox.dataUpdatedAt)
  }, [all, client, inbox.data, inbox.dataUpdatedAt])
  useEffect(() => {
    for (const r of all) if (!live.includes(r)) unanswer(r.s.id)
  }, [all, live])
  return live
}

/** How many things wait in the Inbox: its badge in the sidebar, the window's title and the Plan's tray. */
export function useInboxCount(): number {
  // and work archived at its due, until you've seen it (20 Nov, H232: "Archive it, say so")
  const answers = useLiveAnswers()
  const answered = useMemo(() => answers.map((r) => r.s), [answers]) // answered at once, while Friday saves them
  return waitingCount(useInboxMessages(answered)) + (useInbox().data?.archived?.length ?? 0)
}
