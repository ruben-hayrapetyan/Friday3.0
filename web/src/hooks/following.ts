// What every page follows: your day start, your clock, and the day it is.

import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { useCalendar, useSettings } from "@/hooks/queries"
import { nowMin } from "@/hooks/useClock"
import { setClock } from "@/lib/clock"
import { setDayStart } from "@/lib/dayStart"
import { fromMin } from "@/lib/time"

/** Your day start, given to the helpers that place things by day (lib/dayStart.ts): set while rendering, so what
 * draws below already follows it. */
export function useDayStart(): void {
  const settings = useSettings().data as Record<string, { day_start?: string }> | undefined
  setDayStart(settings?.time?.day_start)
}

/** Your clock, given to the helpers that write times (lib/clock.ts): set while rendering, as the day start is, so a
 * change of clock shows on everything drawn below at once. */
export function useClockSetting(): void {
  const settings = useSettings().data as { clock?: unknown } | undefined
  setClock(settings?.clock)
}

/** The planning date, which starts at `day_start`, as the server counts it. Asked again every few minutes and when
 * the window comes back: read only when the calendar was, a Friday left open overnight stayed on yesterday past
 * day_start until something changed (audit, 12 Nov). */
export function useToday(): string {
  const [today, setToday] = useState(() => fromMin(nowMin()).slice(0, 10))
  const calendar = useCalendar(today, 1).data
  const client = useQueryClient()
  useEffect(() => {
    if (calendar && calendar.today !== today) setToday(calendar.today)
  }, [calendar, today])
  useEffect(() => {
    const ask = () => void client.invalidateQueries({ queryKey: ["calendar", today, 1], exact: true })
    const back = () => document.visibilityState === "visible" && ask()
    const every = window.setInterval(ask, TODAY_EVERY)
    document.addEventListener("visibilitychange", back)
    return () => (window.clearInterval(every), document.removeEventListener("visibilitychange", back))
  }, [client, today])
  return today
}

export const TODAY_EVERY = 5 * 60_000
