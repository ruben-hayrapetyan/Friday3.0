// Work that matters less the longer it's overdue (3 Nov: "have the importance of doing a reading on time deteriorate
// as time goes on"), said on a task's page under "After it's due". Same maths as settings `FadingLate.factor`.

import { plural } from "./groups"

/** What's left of its importance `days` late: 1 on time, ½ one half-life late. */
export function left(days: number, halfLife: number): number {
  return 0.5 ** (Math.max(0, days) / halfLife)
}

/** Why it's pointless or fades once late, when that's a setting and not your choice for this one: its kind, or else its
 * name (24 Dec, the audit: laundry, pointless late by its name, said "As for all exam prep"). Null until it's known. */
export function whyLate(kind: string | null | undefined, setting: { kinds?: string[] } | undefined): string | null {
  if (!setting) return null
  return kind && setting.kinds?.includes(kind) ? forAll(kind) : "As for others named like it"
}

const forAll = (kind: string) => `As for all ${plural(kind).toLowerCase()}`

/** "Planned late, mattering half as much for every 3 days late (a week late, about a fifth)." */
export function fadingSaid(kind: string | null | undefined, halfLife: number, why = kind ? forAll(kind) : null): string {
  const days = halfLife === 1 ? "day" : `${Number(halfLife.toFixed(1))} days`
  const week = Math.round(left(7, halfLife) * 100)
  const as = why ? `${why}: p` : "P"
  return `${as}lanned late if it can't be on time, mattering half as much for every ${days} late (a week late, ${week}%), so work still on time comes first.`
}
