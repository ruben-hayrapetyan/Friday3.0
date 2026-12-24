// The month view (v22): weeks of day cells with the planned hours, a load bar, dues and the first few things the week
// draws there (plan/drawn.ts). A click opens that day; a click on an event shows it in the popover, as the week does.
// Blocks exist only inside the planning horizon, so later days show fixed items and dues.
// The weeks scroll on past the month's end under the weekday names (monthScroll.ts, 22 Dec); the title, the arrows and
// the small month follow the month reached, and the days of the others are dimmed.

import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useShownPlan } from "@/plan/shown"
import { useDragging } from "@/components/calendar/useDrag"
import { useCalendar, useSettings } from "@/hooks/queries"
import { useDate } from "@/hooks/useClock"
import { clock, dayLabel } from "@/lib/format"
import { eventPaint, wash } from "@/lib/pigments"
import { addDays } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { type CalendarPlace, useShell } from "@/shell/ShellContext"
import { DueCount, dueBlock } from "./DueCount"
import { monthOfWeek, monthStart, near, useMonthScroll, useSettled, weekStart } from "./monthScroll"
import { Reading, SoonInDay } from "./Loading"
import { useDrawn } from "./drawn"
import { isOff } from "./layers"
import { OFF, TRIED, type TriedLook } from "./Pieces"
import { useTried } from "./tried"
import { allOfDay, isOnDay, timeOnDay } from "./wholeDay"
import { dockRoom } from "@/now/dockRoom"
import type { Block, Item, Schemas } from "@/api/client"
import { useBreakDay } from "@/breaks/BreakDay"
import { lineWords } from "@/breaks/BreakRow"
import { keptOnBreakDay } from "@/breaks/words"
import { inSpan, spanDay, useSpan } from "@/breaks/daySpan"

const DOWS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
const SHOWN = 3

export { monthStart }

export function MonthView({ at, first, onPlace, onDay }: { at: CalendarPlace; first: string; onPlace: (place: CalendarPlace) => void; onDay: (date: string) => void }) {
  const settings = useSettings().data as Record<string, { week_start?: string }> | undefined
  const offset = Math.max(0, DOWS.findIndex((d) => d.toLowerCase() === (settings?.time?.week_start ?? "mon")))
  const month = monthStart(first)
  const { box, list, weeks } = useMonthScroll({ at, month, offset, onPlace })
  const read = useSettled(month)
  const shown = near(month)
  const months = useMemo(() => {
    const by = new Map<string, string[]>()
    for (const w of weeks) by.set(monthOfWeek(w), [...(by.get(monthOfWeek(w)) ?? []), w])
    return [...by]
  }, [weeks])
  const open = useRef(onDay)
  open.current = onDay
  const day = useCallback((date: string) => open.current(date), [])
  const dows = [...DOWS.slice(offset), ...DOWS.slice(0, offset)]
  const gutter = { scrollbarGutter: "stable" } as const // the names stay over their days beside a scroll bar
  // the month shown, while it's read: its days have their dates, and shapes where things will be (Loading.tsx)
  const [reading, setReading] = useState<string | null>(null)
  const onReading = useCallback((m: string, loading: boolean) => setReading((was) => (loading ? m : was === m ? null : was)), [])
  return (
    <div className="fr-panel" aria-busy={reading === month} style={{ display: "grid", gridTemplateRows: "max-content minmax(0, 1fr)", overflow: "hidden" }}>
      <div style={{ ...COLUMNS, ...gutter, overflow: "hidden" }}>
        {dows.map((d) => (
          <div key={d} style={{ padding: "10px 12px 8px", fontSize: 12, color: "var(--color-neutral-500)" }}>
            {d}
          </div>
        ))}
      </div>
      <div ref={box} data-month-scroll="" className="fr-month-scroll" style={{ ...gutter, position: "relative", overflowY: "auto", overscrollBehavior: "contain", paddingBottom: dockRoom(116) }}>
        <div ref={list}>
          {months.map(([m, its]) =>
            !shown.includes(m) ? <Empty key={m} weeks={its} /> : read.includes(m) ? <Filled key={m} month={m} offset={offset} weeks={its} shown={month} onDay={day} onReading={m === month ? onReading : undefined} /> : <Weeks key={m} weeks={its} shown={month} onDay={day} />,
          )}
        </div>
      </div>
      {reading === month && <Reading key={month} what="month" />}
    </div>
  )
}

const COLUMNS = { display: "grid", gridTemplateColumns: "repeat(7, minmax(0,1fr))" } as const

/** Weeks far from the month shown: their place, and nothing in it. */
const Empty = memo(function Empty({ weeks }: { weeks: string[] }) {
  return weeks.map((start) => <div key={start} className="fr-row fr-month-week" />)
})

interface Shown {
  weeks: string[]
  shown: string // the month shown: the days of the others are dimmed
  onDay: (date: string) => void
}

/** A month's weeks with what's on them, read for the six weeks its page holds. */
const Filled = memo(function Filled({ month, offset, onReading, ...rest }: Shown & { month: string; offset: number; onReading?: (month: string, loading: boolean) => void }) {
  const from = weekStart(month, offset)
  const days = useCalendar(from, 42)
  const calendar = days.data // the most it answers at once (api/commands.py CalendarInput)
  const eve = useCalendar(addDays(from, -1), 1).data // the day before too: its night is on the first (plan/drawn.ts)
  const planned = useShownPlan(`${from}T00:00`, `${addDays(from, 42)}T00:00`)
  const plan = planned.data
  const loading = (!calendar && !days.isError) || (!plan && !planned.isError)
  useEffect(() => {
    onReading?.(month, loading)
    return () => onReading?.(month, false)
  }, [onReading, month, loading])
  return <Weeks {...rest} calendar={calendar} eve={eve} plan={plan} loading={loading} />
})

const Weeks = memo(function Weeks({ weeks, shown, onDay, calendar, eve, plan, loading = false }: Shown & { calendar?: Schemas["CalendarOut"]; eve?: Schemas["CalendarOut"]; plan?: Schemas["PlanOut"]; loading?: boolean }) {
  const { select } = useShell()
  const { lookOf, openEvent } = useTried(plan) // What if's changes, as in the week
  const today = useDate() // the calendar's date, turning at midnight (15 Nov)
  const { skinOf, light } = useLook()
  const { drag } = useDragging()
  const span = useSpan() // days dragged across, to make a break (breaks/daySpan)
  const caps = new Map(calendar?.days.map((d) => [d.date, d.cap_hours]))
  const breaks = new Map([...(eve?.days ?? []), ...(calendar?.days ?? [])].filter((d) => d.vacation).map((d) => [d.date, d.vacation as NonNullable<(typeof d)["vacation"]>]))
  const month = shown.slice(0, 7)
  const drawn = useDrawn(plan, breaks)
  const workLook = (b: Block) => {
    const s = skinOf(b.state === "done" ? "done" : b.pinned === "locked" ? "locked" : "planned", b.area, { bare: b.state === "missed" }, b.preset)
    // not done, and planned again: an outline, as in the week
    return b.state !== "missed" ? s : { ...s, bg: "transparent", bd: `1px dashed color-mix(in srgb, ${s.stripe} 55%, transparent)`, fg: "var(--color-neutral-500)", sub: "var(--color-neutral-500)", stripe: "transparent" }
  }
  const eventLook = (f: Item) => {
    const paint = eventPaint(f, light)
    return { ...skinOf("fixed", f.area), bg: wash(paint, light), stripe: paint, fg: "var(--color-text)", ...(isOff(f) ? OFF : {}) }
  }
  // A week is at least a sixth of the page or 132px (friday.css .fr-month-week) and never shorter than its fullest
  // day: a narrow day, its deadline count under its date, doesn't squeeze its things to slivers (14 Nov).
  return (
    <>
      {weeks.map((start) => (
        <div key={start} className="fr-row fr-month-week" style={COLUMNS}>
          {Array.from({ length: 7 }, (_, i) => addDays(start, i)).map((date, column) => {
            const hrs = plan?.day_hours[date] ?? 0
            const cap = caps.get(date) ?? 8
            const away = breaks.get(date) // a break day: its list, not times (breaks/)
            const work = (b: Block, tried?: TriedLook) => ({ key: b.key, start: b.start, time: clock(b.start), whole: false, off: false, title: b.title, s: workLook(b), tried, open: null })
            const items = [
              ...[...[...drawn.blocks, ...drawn.sessions].map((b) => work(b, lookOf(b.item_id))), ...drawn.meals.map((m) => work(m.block))].filter((w) => w.start.startsWith(date)),
              // a whole-day event, or a trip, on every day it covers: one that takes the day first and without a time
              // (3 Nov stress test: "12am Study abroad")
              ...(plan?.fixed ?? []).filter((f) => isOnDay(f, date) && keptOnBreakDay(!!away, { event: true, left_out: f.left_out })).map((f) => {
                const span = { start: f.start as string, end: f.end ?? (f.start as string) }
                const whole = allOfDay(span, date)
                return { key: `F${f.id}`, start: span.start.startsWith(date) ? span.start : `${date}T00:00`, time: timeOnDay(span, date), whole, off: isOff(f), title: f.title, s: eventLook(f), tried: lookOf(f.id), open: () => openEvent({ ...f, ...span }) }
              }),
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
                  {/* the day by its date, for the keyboard and a screen reader: its press is the day's, around it */}
                  <button
                    className="fr-plain fr-h fr-month-date tnum"
                    aria-label={dayLabel(date, { long: true })}
                    style={{
                      fontSize: 22,
                      lineHeight: 1,
                      color: isToday ? "var(--color-accent-200)" : date < today ? "var(--color-neutral-500)" : undefined,
                      textShadow: isToday ? "0 0 calc(18px * var(--g-today)) var(--color-accent)" : undefined,
                    }}
                  >
                    {date.endsWith("-01") && <small style={{ fontSize: 13 }}>{MONTHS[Number(date.slice(5, 7)) - 1]} </small>}
                    {Number(date.slice(8, 10))}
                  </button>
                  {/* the day's deadlines as the week's header has them: one red count that opens the list */}
                  <span onClick={(e) => e.stopPropagation()} style={{ minWidth: 0 }}>
                    <DueCount dues={dues} onPick={(d) => select(dueBlock(d))} />
                  </span>
                </div>
                <div style={{ height: 2, borderRadius: 1, background: "color-mix(in srgb, var(--color-text) 8%, transparent)" }}>
                  <div style={{ height: "100%", width: `${Math.min(100, (hrs / cap) * 100)}%`, borderRadius: 1, background: hrs > cap ? "var(--fr-warn)" : "var(--color-neutral-400)" }} />
                </div>
                {loading && <SoonInDay column={column} />}
                {away && <MonthBreak date={date} away={away} />}
                {items.slice(0, SHOWN).map((it) => (
                  <div
                    key={it.key}
                    data-month-item=""
                    data-block-key={it.open ? it.key : undefined}
                    {...(it.open ? pressable(it.open) : {})}
                    style={{ position: "relative", display: "flex", alignItems: "center", gap: 6, padding: "2px 6px 2px 8px", borderRadius: 4, background: it.s.bg, border: it.s.bd, color: it.s.fg, fontSize: 12, whiteSpace: "nowrap", overflow: "hidden", ...(it.tried ? TRIED[it.tried] : {}) }}
                  >
                    <span style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 3, background: it.s.stripe }} />
                    {!it.whole && (
                      <span className="tnum fr-month-time" style={{ color: it.s.sub, fontSize: 11 }}>
                        {it.time}
                      </span>
                    )}
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis", textDecoration: it.off ? "line-through" : undefined }}>{it.title}</span>
                  </div>
                ))}
                {items.length > SHOWN && <span style={{ fontSize: 11, color: "var(--color-neutral-500)", paddingLeft: 2 }}>{items.length - SHOWN} more</span>}
              </div>
            )
          })}
        </div>
      ))}
    </>
  )
})

/** An event in a day's square, pressed as the week's are, with Enter or Space too (23 Dec, the audit: only the mouse
 * could): the press is the event's alone, not the day's under it. */
function pressable(open: () => void) {
  return {
    role: "button",
    tabIndex: 0,
    onClick: (e: React.MouseEvent) => (e.stopPropagation(), open()),
    onKeyDown: (e: React.KeyboardEvent) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), e.stopPropagation(), open()),
  }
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
