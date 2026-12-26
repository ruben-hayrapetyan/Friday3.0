// A break on the calendar (18 Nov): a band with its name across its days, and under it one line a day saying what's
// left on that day's list, which opens it. The line never grows with the list, so the calendar keeps its height ("the
// longest task list dictates how few of the calendar is seen"). The band is one line too (22 Nov, the user's
// screenshot: the week with the To-do list open wrapped it over five lines): its note shows whole or not at all, and a
// name longer than the band ends in an ellipsis, as the all-day events beside it do.

import { useState } from "react"
import type { Schemas } from "@/api/client"
import { Check, Icon } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { useLook } from "@/theme/LookProvider"
import { tickedNow, useBreakDay } from "./BreakDay"
import { BreakSheet } from "./BreakSheet"
import { useShell } from "@/shell/ShellContext"
import { dur } from "@/lib/format"
import { BREAK_ICON, dayWords, inView, rangeWords, things } from "./words"

type Day = Schemas["CalendarDay"]
type OnBreak = NonNullable<Day["vacation"]>

/** The breaks among these days, each with the run of days it covers here. */
export function breaksIn(days: Day[], dates: string[]): { vacation: OnBreak; start: string; end: string }[] {
  const out: { vacation: OnBreak; start: string; end: string }[] = []
  for (const date of dates) {
    const v = days.find((d) => d.date === date)?.vacation
    if (!v) continue
    const last = out[out.length - 1]
    if (last && last.vacation.id === v.id) last.end = date
    else out.push({ vacation: v, start: date, end: date })
  }
  return out
}

/** The first and last day of a break, from where this day is in it. */
export function breakSpan(date: string, v: OnBreak): { first: string; last: string } {
  const at = new Date(`${date}T00:00:00Z`).getTime()
  const day = 86_400_000
  const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10)
  return { first: iso(at - (v.day_n - 1) * day), last: iso(at + (v.days - v.day_n) * day) }
}

/** What a break day's line says: what's left, or that it's done, or that there's nothing. */
export function lineWords(v: OnBreak): string {
  if (v.mode === "off") return "Off"
  if (!v.things) return "Nothing to do"
  const left = v.things - (v.ticked ?? 0)
  return left ? `${things(left)} to do` : "All done"
}

export function BreakRow({ days, dates }: { days: Day[]; dates: string[] }) {
  const { setBreakEdit, layout } = useShell()
  const runs = breaksIn(days, dates)
  if (!runs.length) return null
  if (layout.phone && dates.length === 1) return <PhoneBreak key={dates[0]} date={dates[0]} v={runs[0].vacation} />
  return (
    <div style={{ gridColumn: "2 / -1", display: "grid", gridTemplateColumns: `repeat(${dates.length}, minmax(0,1fr))`, gap: "3px 0", padding: "0 0 8px" }}>
      {runs.map(({ vacation, start, end }) => {
        const at = inView(start, end, dates)
        if (!at) return null
        const span = breakSpan(start, vacation)
        const clippedStart = span.first < start
        const clippedEnd = span.last > end
        return (
          <button
            key={`band${vacation.id}`}
            className="fr-plain fr-break-band"
            data-one-line
            onClick={() => setBreakEdit({ id: vacation.id })}
            title={`${vacation.name}, ${rangeWords(span.first, span.last)}: click to change it`}
            style={{
              gridColumn: `${at.from + 1} / ${at.to + 2}`,
              gridRow: 1,
              margin: `0 ${clippedEnd ? 0 : 6}px 0 ${clippedStart ? 0 : 6}px`,
              borderLeft: clippedStart ? "none" : undefined,
              borderRadius: `${clippedStart ? 0 : 4}px ${clippedEnd ? 0 : 4}px ${clippedEnd ? 0 : 4}px ${clippedStart ? 0 : 4}px`,
            }}
          >
            <span className="fr-break-band-head">
              {clippedStart && <span aria-hidden>‹</span>}
              <Icon name={BREAK_ICON} size={12} style={{ flex: "none" }} />
              <span className="fr-break-band-name">{vacation.name}</span>
              {clippedEnd && <span aria-hidden>›</span>}
            </span>
            <span className="fr-break-band-note">{vacation.mode === "off" ? "Off" : `Light · about ${dur(vacation.work_min)} a day`}</span>
          </button>
        )
      })}
      {dates.map((date, n) => {
        const v = days.find((d) => d.date === date)?.vacation
        if (!v) return null
        if (dates.length === 1 && v.mode !== "off") return null // the day view: its list is the lane (BreakLane)
        return <BreakSlip key={`slip${date}`} date={date} v={v} column={n + 1} />
      })}
    </div>
  )
}

/** A phone's day (26 Dec, as the iPhone app's): one line to tap, with what's left of the day's list, which it opens. An
 * Off day has none: the break's settings. */
function PhoneBreak({ date, v }: { date: string; v: OnBreak }) {
  const { setBreakEdit } = useShell()
  const [open, setOpen] = useState(false)
  const off = v.mode === "off"
  return (
    <>
      <button className="fr-plain ph-break-line" onClick={() => (off ? setBreakEdit({ id: v.id }) : setOpen(true))} aria-label={`${v.name}: ${lineWords(v)}`}>
        <Icon name={BREAK_ICON} size={16} />
        <span>
          <b>{v.name}</b>
          {!off && <small>{`Light · about ${dur(v.work_min)} a day`}</small>}
        </span>
        <span className="tnum">{lineWords(v)}</span>
        <Icon name="caret-right" size={12} />
      </button>
      {open && <BreakSheet date={date} on={v} onClose={() => setOpen(false)} />}
    </>
  )
}

const SHOWN = 3 // a day's next three things; more on request, that day only

/** A break day's list under its date (20 Dec, the user chose design A: "i like A"): its next three things, what's
 * done folded into a line, "N more" opening that day only ("opening a todo list for one day shouldn't do it for all
 * days") and "Show less" folding it again. Off, or nothing to do, says so in a line. */
function BreakSlip({ date, v, column }: { date: string; v: OnBreak; column: number }) {
  const quiet = v.mode === "off" || !v.things
  const items = useBreakDay(quiet ? null : date).data?.items ?? []
  const [open, setOpen] = useState(false)
  const tick = useCommand("vacation_tick", { optimistic: tickedNow, label: (o) => o.result.message })
  const { color } = useLook()
  const done = items.filter((t) => t.ticked).length
  const left = items.filter((t) => !t.ticked) // done elsewhere isn't on a day's list unless ticked here (vacation_things)
  const shown = open ? left : left.slice(0, SHOWN)
  const ticked = v.ticked ?? 0
  return (
    <div className="fr-break-slip" style={{ gridColumn: column, gridRow: 2, margin: "0 6px", minWidth: 0 }}>
      {quiet ? (
        <span className="fr-break-slip-note">{lineWords(v)}</span>
      ) : (
        <>
          <span className="fr-break-slip-head" title={`${ticked} of ${things(v.things ?? 0)} done`}>
            <span className="tnum">
              {ticked}/{v.things}
            </span>
            <span className="fr-break-bar" aria-hidden>
              <span style={{ width: `${Math.round((ticked / (v.things || 1)) * 100)}%` }} />
            </span>
          </span>
          {done > 0 && <span className="fr-break-slip-done">{`✓ ${done} done`}</span>}
          <ul aria-label={`${dayWords(date)}'s list`} className="fr-break-slip-rows" data-open={open || undefined}>
            {shown.map((t) => (
              <li key={t.item_id} title={t.title}>
                <Check small done={false} label={t.title} onToggle={() => tick({ date, item_id: t.item_id, ticked: true })} />
                <span className="fr-break-slip-stripe" style={{ background: color(t.area, t.preset) }} />
                <span className="fr-break-slip-title">{t.title}</span>
              </li>
            ))}
          </ul>
          {left.length > SHOWN && (
            <button className="fr-link fr-break-slip-more" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Show less" : `${left.length - SHOWN} more`}
            </button>
          )}
          {items.length > 0 && !left.length && <span className="fr-break-slip-note">All done</span>}
        </>
      )}
    </div>
  )
}
