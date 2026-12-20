// The month view (v22): weeks of day cells with the planned hours, a load bar, dues and the first few blocks. A
// click opens that day; a click on an event shows it in the popover, as the week does. Blocks exist only inside the planning horizon, so later days show fixed items and dues.

import { useShownPlan } from "@/plan/shown"
import { useDragging } from "@/components/calendar/useDrag"
import { useCalendar, useSettings } from "@/hooks/queries"
import { useDate } from "@/hooks/useClock"
import { clock } from "@/lib/format"
import { eventPaint, wash } from "@/lib/pigments"
import { addDays, toMin } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { DueCount, dueBlock } from "./DueCount"
import { asBlock } from "./Pieces"
import { isOnDay, isWholeDay } from "./wholeDay"
import { dockRoom } from "@/now/dockRoom"
import type { Schemas } from "@/api/client"
import { useBreakDay } from "@/breaks/BreakDay"
import { lineWords } from "@/breaks/BreakRow"
import { keptOnBreakDay } from "@/breaks/words"
import { inSpan, spanDay, useSpan } from "@/breaks/daySpan"

const DOWS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
const SHOWN = 3

export function monthStart(date: string): string {
  return `${date.slice(0, 8)}01`
}

export function MonthView({ first, onDay }: { first: string; onDay: (date: string) => void }) {
  const { select } = useShell()
  const today = useDate() // the calendar's date, turning at midnight (15 Nov)
  const { skinOf, light } = useLook()
  const { drag } = useDragging()
  const span = useSpan() // days dragged across, to make a break (breaks/daySpan)
  const settings = useSettings().data as Record<string, { week_start?: string }> | undefined
  const weekStart = settings?.time?.week_start ?? "mon"
  const offset = DOWS.findIndex((d) => d.toLowerCase() === weekStart)
  const dow = (new Date(toMin(first) * 60000).getUTCDay() + 6) % 7 // Monday is 0
  const gridStart = addDays(first, -((dow - offset + 7) % 7))
  const days = Array.from({ length: 42 }, (_, i) => addDays(gridStart, i))
  const calendar = useCalendar(gridStart, 42).data
  const plan = useShownPlan(`${gridStart}T00:00`, `${addDays(gridStart, 42)}T00:00`).data
  const caps = new Map(calendar?.days.map((d) => [d.date, d.cap_hours]))
  const breaks = new Map((calendar?.days ?? []).filter((d) => d.vacation).map((d) => [d.date, d.vacation as NonNullable<(typeof d)["vacation"]>]))
  const month = first.slice(0, 7)
  const weeks = days.filter((_, i) => i % 7 === 0).filter((d, w) => w < 5 || addDays(d, 0).slice(0, 7) === month)
  const dows = [...DOWS.slice(offset), ...DOWS.slice(0, offset)]
  return (
    // A week is at least 132px (its own min-height) and never shorter than its fullest day, the weeks sharing what's
    // left of the page: a narrow day, its deadline count under its date, no longer squeezes its things to slivers
    // (14 Nov; a 132px track's minimum held even when the month ran past the page and the day needed more).
    <div className="fr-panel" style={{ overflowY: "auto", display: "grid", gridTemplateRows: `max-content repeat(${weeks.length}, minmax(min-content, 1fr))`, paddingBottom: dockRoom(116) }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0,1fr))" }}>
        {dows.map((d) => (
          <div key={d} style={{ padding: "10px 12px 8px", fontSize: 12, color: "var(--color-neutral-500)" }}>
            {d}
          </div>
        ))}
      </div>
      {weeks.map((start) => (
        <div key={start} className="fr-row" style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0,1fr))", minHeight: 132 }}>
          {Array.from({ length: 7 }, (_, i) => addDays(start, i)).map((date) => {
            const hrs = plan?.day_hours[date] ?? 0
            const cap = caps.get(date) ?? 8
            const away = breaks.get(date) // a break day: its list, not times (breaks/)
            const items = [
              ...(plan?.blocks ?? []).filter((b) => b.start.startsWith(date) && keptOnBreakDay(!!away, { event: false })).map((b) => ({ key: b.key, start: b.start, whole: false, title: b.title, s: skinOf(b.pinned === "locked" ? "locked" : "planned", b.area, undefined, b.preset), event: null })),
              // a whole-day event on every day it covers, first and without a time (3 Nov stress test: "12am Study abroad")
              ...(plan?.fixed ?? []).filter((f) => isOnDay(f, date) && keptOnBreakDay(!!away, { event: true, left_out: f.left_out })).map((f) => ({ key: `F${f.id}`, start: isWholeDay(f) ? `${date}T00:00` : (f.start as string), whole: isWholeDay(f), title: f.title, s: { ...skinOf("fixed", f.area), bg: wash(eventPaint(f, light), light), stripe: eventPaint(f, light), fg: "var(--color-text)" }, event: asBlock({ ...f, start: f.start as string, end: f.end ?? (f.start as string) }) })),
            ].sort((a, b) => Number(b.whole) - Number(a.whole) || a.start.localeCompare(b.start))
            const dues = (calendar?.dues ?? []).filter((d) => d.due.startsWith(date))
            const inMonth = date.slice(0, 7) === month
            const isToday = date === today
            return (
              <div
                key={date}
                data-drop-day={date}
                {...spanDay(date)}
                data-spanned={inSpan(span, date) ? "" : undefined}
                className="fr-hover-accent fr-month-day"
                data-break={away ? "" : undefined}
                onClick={() => onDay(date)}
                style={{
                  outline: drag?.moved && drag.over === "day" && drag.day === date ? "2px solid var(--color-accent)" : inSpan(span, date) ? "2px solid var(--fr-break)" : undefined,
                  background: inSpan(span, date) ? "color-mix(in srgb, var(--fr-break) 18%, transparent)" : undefined,
                  userSelect: "none",
                  outlineOffset: -2,
                  padding: "8px 8px 10px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 4,
                  minWidth: 0,
                  minHeight: 0,
                  overflow: "hidden", // a day with sixty things due keeps to its own square
                  boxShadow: "inset 1px 0 0 color-mix(in srgb, var(--color-text) 7%, transparent)",
                  opacity: inMonth ? 1 : 0.45,
                  cursor: "pointer",
                }}
              >
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "4px 6px" }}>
                  <span
                    className="fr-h tnum"
                    style={{
                      fontSize: 22,
                      lineHeight: 1,
                      color: isToday ? "var(--color-accent-200)" : date < today ? "var(--color-neutral-500)" : undefined,
                      textShadow: isToday ? "0 0 calc(18px * var(--g-today)) var(--color-accent)" : undefined,
                    }}
                  >
                    {Number(date.slice(8, 10))}
                  </span>
                  {/* the day's deadlines as the week's header has them: one red count that opens the list */}
                  <span onClick={(e) => e.stopPropagation()} style={{ minWidth: 0 }}>
                    <DueCount dues={dues} onPick={(d) => select(dueBlock(d))} />
                  </span>
                </div>
                <div style={{ height: 2, borderRadius: 1, background: "color-mix(in srgb, var(--color-text) 8%, transparent)" }}>
                  <div style={{ height: "100%", width: `${Math.min(100, (hrs / cap) * 100)}%`, borderRadius: 1, background: hrs > cap ? "var(--fr-warn)" : "var(--color-neutral-400)" }} />
                </div>
                {away && <MonthBreak date={date} away={away} />}
                {items.slice(0, SHOWN).map((it) => (
                  <div
                    key={it.key}
                    data-block-key={it.event ? it.key : undefined}
                    onClick={it.event ? (e) => (e.stopPropagation(), select(it.event)) : undefined}
                    style={{ position: "relative", display: "flex", alignItems: "center", gap: 6, padding: "2px 6px 2px 8px", borderRadius: 4, background: it.s.bg, border: it.s.bd, color: it.s.fg, fontSize: 12, whiteSpace: "nowrap", overflow: "hidden" }}
                  >
                    <span style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 3, background: it.s.stripe }} />
                    {!it.whole && (
                      <span className="tnum fr-month-time" style={{ color: it.s.sub, fontSize: 11 }}>
                        {clock(it.start)}
                      </span>
                    )}
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{it.title}</span>
                  </div>
                ))}
                {items.length > SHOWN && <span style={{ fontSize: 11, color: "var(--color-neutral-500)", paddingLeft: 2 }}>{items.length - SHOWN} more</span>}
              </div>
            )
          })}
        </div>
      ))}
    </div>
  )
}

/** A break day in the month (20 Dec, of the round-1 mockup the user kept): how far along it is and its first two
 * things still to do, then how many more; the day opens with its whole list. Off, or nothing to do, in a line. Wraps
 * in a narrow day rather than cut (UI-PRINCIPLES). */
function MonthBreak({ date, away }: { date: string; away: NonNullable<Schemas["CalendarDay"]["vacation"]> }) {
  const listed = away.mode !== "off" && !!away.things
  const left = (useBreakDay(listed ? date : null).data?.items ?? []).filter((t) => !t.ticked)
  return (
    <span className="fr-month-break" data-month-break={date} title={`${away.name}: open the day to see its list`}>
      {listed ? `${away.name} · ${away.ticked ?? 0} of ${away.things} done` : `${away.name} · ${lineWords(away).toLowerCase()}`}
      {left.slice(0, 2).map((t) => (
        <span key={t.item_id} className="fr-month-break-thing">
          {t.title}
        </span>
      ))}
      {left.length > 2 && <span className="fr-month-break-thing fr-month-break-more">{left.length - 2} more</span>}
    </span>
  )
}
