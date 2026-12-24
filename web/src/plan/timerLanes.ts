// Everything being timed, drawn live on the calendar side by side (15 Nov, a client: "timing two tasks at once but only
// one is getting recorded in the calendar as im doing it"; you chose both, side by side): the main timer, when the
// calendar draws it from the timer, and each one timed alongside it, each in its share of the column.
import { type Counting, secondsOn } from "@/hooks/useClock"
import { fromMin, type Span } from "@/lib/time"

/** The least a timer is drawn at: a line of words. */
export const LEAST_MIN = 15

export type Timed = { key: string; title: string; seconds: number }
export type Lane = Timed & { lane: number; lanes: number }

/** The timers to draw, in lanes: `main` (null when the plan's block already shows it) first, then those alongside.
 * One alongside counts from when it was read (`at`), as every timer does; `drift`, the seconds since the main one was
 * read, stands in for one that doesn't say. */
export function timerLanes(main: Timed | null, alongside: (Counting & { item_id: number | null; title?: string | null })[], drift: number): Lane[] {
  const all: Timed[] = [...(main ? [main] : []), ...alongside.map((a) => ({ key: `along-${a.item_id}`, title: a.title ?? "", seconds: a.at != null ? secondsOn({ ...a, at: a.at }) : (a.elapsed_s ?? 0) + drift }))]
  return all.map((t, lane) => ({ ...t, lane, lanes: all.length }))
}

/** A lane's place across its column. */
export function laneBox(lane: number, lanes: number): { left: string; width: string } {
  return { left: `calc(${(lane * 100) / lanes}% + 3px)`, width: `calc(${100 / lanes}% - 6px)` }
}

/** A running timer as a stretch of the calendar, from when it began to now (at least the quarter hour it's drawn at, so
 * one just started isn't drawn over what comes next; none of it tomorrow's), laid out with the blocks, sittings and meals of those hours, side by side (11 Dec, the user: the current
 * timing was "overshadowwing" what else was timed and eaten meanwhile). One begun before midnight is in both days'
 * columns, as any block over midnight is (17 Nov: "when tasks roll over to the next day it doesn't show progress"). */
export type Running = Span & { key: string; timer: Lane }

export function runningSpans(timers: Lane[], now: number): Running[] {
  return timers.map((timer) => {
    const start = Math.floor(now - timer.seconds / 60)
    const midnight = (Math.floor(start / 1440) + 1) * 1440
    return { key: `R${timer.key}`, start: fromMin(start), end: fromMin(Math.max(Math.min(start + LEAST_MIN, midnight), Math.ceil(now))), timer }
  })
}
