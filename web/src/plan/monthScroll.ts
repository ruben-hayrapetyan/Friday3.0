// The month as one long scroll of weeks, as Apple's Calendar has it (22 Dec, the user: "the scrolling on the months, on
// the friday app is really bad": it moved 43 pixels and stopped at the month's end). The weeks run on for years either
// way; those near the month shown are filled in, the rest keep their place empty. A week is as tall as its fullest day,
// so filling one in above moves what's below: the page is held still by the week at its top (`anchor`), and a glide to a
// month reads where that month is again each frame.

import { type RefObject, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { addDays, toMin } from "@/lib/time"
import type { CalendarPlace } from "@/shell/ShellContext"

const YEARS = 5 // of weeks before and after; further on, the weeks are taken around where you've got to
const GLIDE_MS = 380
const READ_AT = 0.4 // the month shown is the one this far down the page: past the last of one, well before its end

export const monthStart = (date: string): string => `${date.slice(0, 8)}01`

const addMonths = (month: string, by: number): string => new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1 + by, 1)).toISOString().slice(0, 10)

/** How many months on `to` is from `from`. */
export const monthsApart = (from: string, to: string): number => (Number(to.slice(0, 4)) - Number(from.slice(0, 4))) * 12 + Number(to.slice(5, 7)) - Number(from.slice(5, 7))

/** The first day of `date`'s week; `offset` is your first weekday, Monday 0. */
export function weekStart(date: string, offset: number): string {
  const dow = (new Date(toMin(date) * 60000).getUTCDay() + 6) % 7
  return addDays(date, -((dow - offset + 7) % 7))
}

/** The month a week is in: its last day's, so the week holding the 1st is that month's first. */
export const monthOfWeek = (week: string): string => monthStart(addDays(week, 6))

export function weeksAround(month: string, offset: number): string[] {
  const from = toMin(weekStart(addMonths(month, -12 * YEARS), offset))
  const to = toMin(weekStart(addMonths(month, 12 * YEARS), offset))
  return Array.from({ length: (to - from) / 10080 + 1 }, (_, i) => new Date((from + i * 10080) * 60000).toISOString().slice(0, 10))
}

/** The months filled in around the one shown: one before, and two after, as a tall page shows into both. */
export const near = (month: string): string[] => [-1, 0, 1, 2].map((by) => addMonths(month, by))

/** The last of `count` weeks starting at or above `y`. */
export function weekAt(top: (i: number) => number, count: number, y: number): number {
  let low = 0
  let high = count - 1
  while (low < high) {
    const middle = Math.ceil((low + high) / 2)
    if (top(middle) <= y) low = middle
    else high = middle - 1
  }
  return low
}

/** Where the page is `k` (0 to 1) of the way through a glide of `far` pixels that ends at `to`: quick, then easing in. */
export const glideAt = (to: number, far: number, k: number): number => to - far * (1 - k) ** 3

const still = () => typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches

/** The scroll itself: its weeks, which months to fill in, and the refs for the column and the weeks in it. `at` is where
 * the calendar was last put: by a scroll here (`onPlace`, the title and the small month follow), or by an arrow, a key,
 * Today or the small month, which glide there. */
export function useMonthScroll({ at, month, offset, onPlace }: { at: CalendarPlace; month: string; offset: number; onPlace: (place: CalendarPlace) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const mine = useRef<CalendarPlace | null>(null) // the place a scroll here gave: nowhere to go
  const anchor = useRef<{ week: string; into: number } | null>(null)
  const glide = useRef<number | null>(null)
  const [around, setAround] = useState(month)
  if (Math.abs(monthsApart(around, month)) > 12 * (YEARS - 1)) setAround(month)
  const weeks = useMemo(() => weeksAround(around, offset), [around, offset])
  const latest = useRef({ weeks, month, onPlace })
  latest.current = { weeks, month, onPlace }

  const row = useCallback((week: string) => {
    const { weeks } = latest.current
    return list.current?.children[Math.round((toMin(week) - toMin(weeks[0])) / 10080)] as HTMLElement | undefined
  }, [])

  /** What's at the top now, to hold still by. */
  const mark = useCallback(() => {
    const [b, rows] = [box.current, list.current?.children as HTMLCollectionOf<HTMLElement> | undefined]
    if (!b || !rows?.length) return
    const i = weekAt((n) => rows[n].offsetTop, rows.length, b.scrollTop)
    anchor.current = { week: latest.current.weeks[i], into: b.scrollTop - rows[i].offsetTop }
  }, [])

  const hold = useCallback(() => {
    const [b, a] = [box.current, anchor.current]
    const top = a && row(a.week)?.offsetTop
    if (!b || !a || top === undefined || top === null || glide.current !== null) return
    if (Math.abs(b.scrollTop - top - a.into) >= 1) b.scrollTop = top + a.into
  }, [row])

  const stop = useCallback(() => {
    if (glide.current !== null) cancelAnimationFrame(glide.current)
    glide.current = null
  }, [])

  const go = useCallback(
    (to: string, slide: boolean) => {
      stop()
      const b = box.current
      const target = () => row(weekStart(to, offset))?.offsetTop ?? 0
      if (!b) return
      // from further off than two pages, only the last of the way is shown
      const far = Math.max(-2 * b.clientHeight, Math.min(2 * b.clientHeight, target() - b.scrollTop))
      if (!slide || !far || still()) return void ((b.scrollTop = target()), mark())
      const began = performance.now()
      const frame = (now: number) => {
        const k = Math.min(1, Math.max(0, (now - began) / GLIDE_MS))
        b.scrollTop = glideAt(target(), far, k)
        glide.current = k < 1 ? requestAnimationFrame(frame) : null
        if (k === 1) mark()
      }
      glide.current = requestAnimationFrame(frame)
    },
    [mark, offset, row, stop],
  )

  const opened = useRef(false)
  const following = at.first ? null : month // today's month, which midnight can change with the calendar left open
  useLayoutEffect(() => {
    if (at !== mine.current) go(latest.current.month, opened.current)
    opened.current = true
  }, [at, following, go])
  useLayoutEffect(hold, [weeks, hold]) // the weeks taken around another month: the same week stays at the top

  useEffect(() => {
    const b = box.current
    if (!b || !list.current) return
    const scrolled = () => {
      mark()
      if (glide.current !== null) return // the title says where it's going
      const rows = list.current?.children as HTMLCollectionOf<HTMLElement>
      const { weeks, month, onPlace } = latest.current
      const down = (b.clientHeight - (parseFloat(getComputedStyle(b).paddingBottom) || 0)) * READ_AT
      const reached = monthOfWeek(weeks[weekAt((n) => rows[n].offsetTop, rows.length, b.scrollTop + down)])
      if (reached === month) return
      mine.current = { view: "month", first: reached }
      onPlace(mine.current)
    }
    // your own hand on the page ends a glide where it is
    const yours = ["wheel", "touchstart", "pointerdown"] as const
    b.addEventListener("scroll", scrolled, { passive: true })
    for (const e of yours) b.addEventListener(e, stop, { passive: true })
    const sizes = typeof ResizeObserver === "function" ? new ResizeObserver(hold) : null
    sizes?.observe(b)
    sizes?.observe(list.current)
    return () => {
      stop()
      b.removeEventListener("scroll", scrolled)
      for (const e of yours) b.removeEventListener(e, stop)
      sizes?.disconnect()
    }
  }, [hold, mark, stop])

  return { box: box as RefObject<HTMLDivElement>, list: list as RefObject<HTMLDivElement>, weeks }
}

/** The months to read from the server: the one shown at once, and those around it once the page has stayed there a
 * moment, so a long scroll doesn't ask for every month it passes. */
export function useSettled(month: string): string[] {
  const [settled, setSettled] = useState<string | null>(null)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(month), 150)
    return () => clearTimeout(timer)
  }, [month])
  return useMemo(() => [...new Set([...(settled ? near(settled) : []), ...(settled === null || settled === month ? [month] : [])])], [month, settled])
}
