// The suggestions you answered in the Inbox, kept outside the page (22 Nov: accepted quickly, one after another, they
// looked unanswered while Friday saved them; the Inbox left and opened again showed them waiting, and accepting them a
// second time said "no pending suggestion"). Each stays answered while Friday saves it and until the server's list no
// longer has it; one Friday refuses goes back to waiting.

import { useSyncExternalStore } from "react"
import type { Schemas } from "@/api/client"

export interface Answer {
  s: Schemas["SuggestionOut"] // as you answered it, your changes in; as it was read, it's in the server's list
  accepted: boolean
  commandId: number | null // null while Friday saves it
  savedAt?: number // when Friday said it had it (ms)
}

let answers: Answer[] = []
const listeners = new Set<() => void>()
const changed = (next: Answer[]) => {
  answers = next
  for (const tell of listeners) tell()
}

export const answersNow = (): Answer[] => answers

export function answer(rs: Answer[]): void {
  const now = Date.now()
  const saved = rs.map((r) => (r.commandId !== null && r.savedAt === undefined ? { ...r, savedAt: now } : r))
  changed([...answers.filter((r) => !saved.some((x) => x.s.id === r.s.id)), ...saved])
}

/** What's still answered against the server's list: an answer while Friday saves it, and once saved, until a list
 * asked for (`listedAt`) after that still has it waiting. Then it waits again: you undid it, from its toast, ⌘Z or
 * anywhere (23 Nov, found debugging 0.6.6: an undone accept stayed "Accepted" all session and the Inbox's count was one
 * short). */
export function settled(rs: Answer[], listed: Set<number>, listedAt: number): Answer[] {
  return rs.filter((r) => r.commandId === null || !listed.has(r.s.id) || listedAt <= (r.savedAt ?? 0))
}

export function unanswer(id: number): void {
  if (answers.some((r) => r.s.id === id)) changed(answers.filter((r) => r.s.id !== id))
}

/** A new visit to the Inbox: answers the server has taken (gone from its list of `waiting`) are let go; those still
 * being saved, or still on its list, stay answered. `all` (tests) lets every one go. */
export function forgetTaken(waiting: Set<number>, all = false): void {
  const kept = all ? [] : answers.filter((r) => r.commandId === null || waiting.has(r.s.id))
  if (kept.length !== answers.length) changed(kept)
}

// What you've changed in a suggestion's fields and not sent yet, by the suggestion (23 Dec, the audit: kept in its open
// pane, they went when Friday refused them, with the next one open, or when you looked at another).
const edits = new Map<number, Record<string, unknown>>()

export const editsOf = (id: number): Record<string, unknown> => edits.get(id) ?? {}

export function keepEdits(id: number, of: Record<string, unknown>): void {
  edits.set(id, of)
}

/** What's changed once a field is edited. An event's start and end go together, as the card shows them (24 Dec, the
 * audit: only the end was sent, and a weekly event read last week, its card at the next one, got an end a week long). */
export function withEdit(changed: Record<string, unknown>, shown: Record<string, unknown>, key: string, value: unknown): Record<string, unknown> {
  const other = key === "start" ? "end" : key === "end" ? "start" : null
  const kept = other && shown[other] != null && !(other in changed) ? { [other]: shown[other] } : {}
  return { ...changed, ...kept, [key]: value }
}

/** Friday has the answer (`id`), or (tests) every one goes. */
export function forgetEdits(id?: number): void {
  if (id === undefined) edits.clear()
  else edits.delete(id)
}

const subscribe = (tell: () => void) => (listeners.add(tell), () => void listeners.delete(tell))

export const useAnswers = (): Answer[] => useSyncExternalStore(subscribe, answersNow)
