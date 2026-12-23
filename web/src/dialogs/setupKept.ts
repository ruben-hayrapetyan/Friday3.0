// Setup's answers kept on this device while you give them the first time (23 Dec, the audit: they lived only in the
// window, so quitting Friday part way, as macOS asks after allowing the calendars, lost every one). Friday itself still
// gets them once, at the end, as one change you can undo.

import type { Schemas } from "@/api/client"

type Answers = Schemas["SetupInput"]
type Calendar = Schemas["SetupCalendar"]
export interface Kept {
  id: string // the question you were on
  answers: Answers
}

const KEY = "friday-setup"

export function keep(kept: Kept): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(kept))
  } catch {
    // no storage here: asked again next time, as before
  }
}

export function forget(): void {
  try {
    localStorage.removeItem(KEY)
  } catch {
    // none here
  }
}

/** Where you were and what you'd answered, over what Friday has now: an answer it no longer asks, or one that reads
 * wrong, is left out, and the calendars are the ones there are now, with what you chose for those you'd seen. */
export function resumed(now: Answers): Kept | null {
  let kept: Partial<Kept> | null = null
  try {
    kept = JSON.parse(localStorage.getItem(KEY) ?? "null")
  } catch {
    return null
  }
  if (!kept || typeof kept.id !== "string" || !kept.answers || typeof kept.answers !== "object") return null
  const was = kept.answers as Record<string, unknown>
  const has = now as Record<string, unknown>
  const answers = { ...has }
  for (const key of Object.keys(has)) if (key !== "calendars" && typeof was[key] === typeof has[key]) answers[key] = was[key]
  const chosen = new Map((Array.isArray(was.calendars) ? (was.calendars as Calendar[]) : []).map((c) => [c?.name, c]))
  answers.calendars = (now.calendars ?? []).map((c) => chosen.get(c.name) ?? c)
  return { id: kept.id, answers: answers as unknown as Answers }
}
