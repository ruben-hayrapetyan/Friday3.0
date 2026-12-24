// The week's whole-day events (birthdays, holidays, a break), under the day headers: one bar per event across the days
// it covers, painted as the grid's events are (its pigment as a spine, an 11% wash), and opened by a click. In What if
// one deleted, changed or being tried looks and acts as in the hours (plan/tried.ts).

import { useState } from "react"
import type { Item } from "@/api/client"
import { eventPaint, wash } from "@/lib/pigments"
import { useLook } from "@/theme/LookProvider"
import type { TrialPlan } from "@/whatif/store"
import { isOff } from "./layers"
import { OFF, TRIED } from "./Pieces"
import { useTried } from "./tried"
import { bars, folded, MAX_ROWS } from "./wholeDay"

type Event = Item & { start: string; end: string }

export function WholeDays({ events, dates, plan }: { events: Event[]; dates: string[]; plan?: TrialPlan }) {
  const { lookOf, openEvent } = useTried(plan)
  const { light } = useLook()
  const [open, setOpen] = useState(false)
  const placed = bars(events, dates)
  if (!placed.length) return null
  // A pile of them keeps to three rows, the rest a count under each day that opens them all (3 Nov, stress test).
  const { shown, more } = open ? { shown: placed, more: [] as number[] } : folded(placed, dates.length)
  const folding = !open && more.some((n) => n > 0)
  const rows = placed.reduce((n, b) => Math.max(n, b.row + 1), 0)
  // All of a pile scrolls in a part of the calendar, Show less under it (23 Dec, the audit: fourteen of them filled the
  // page, in a header that stays put, so the hours and Show less were past its foot).
  const piled = open && rows > MAX_ROWS
  const grid = (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(${dates.length}, minmax(0,1fr))`, gap: "3px 0", padding: "0 0 8px" }}>
      {shown.map(({ event, from, to, row, clippedStart, clippedEnd }) => {
        const paint = eventPaint(event, light)
        const tried = lookOf(event.id)
        const off = isOff(event) || tried === "gone" // not going: crossed out, as in the hours below (23 Dec, the audit: it looked as before)
        return (
          <button
            key={event.id}
            className="fr-plain fr-whole-day"
            onClick={() => openEvent(event)}
            title={event.title}
            style={{
              gridColumn: `${from + 1} / ${to + 2}`,
              gridRow: row + 1,
              margin: `0 ${clippedEnd ? 0 : 6}px 0 ${clippedStart ? 0 : 6}px`,
              background: off ? OFF.bg : wash(paint, light),
              borderTop: off ? OFF.bd : "none",
              borderRight: off ? OFF.bd : "none",
              borderBottom: off ? OFF.bd : "none",
              borderLeft: off ? OFF.bd : clippedStart ? "none" : `3px solid ${paint}`,
              color: off ? OFF.fg : undefined,
              textDecoration: off ? "line-through" : undefined,
              ...(tried === "gone" ? { opacity: TRIED.gone.opacity } : tried ? TRIED[tried] : {}),
              borderRadius: `${clippedStart ? 0 : 4}px ${clippedEnd ? 0 : 4}px ${clippedEnd ? 0 : 4}px ${clippedStart ? 0 : 4}px`,
            }}
          >
            {clippedStart && <span aria-hidden>‹ </span>}
            {event.title}
            {clippedEnd && <span aria-hidden> ›</span>}
          </button>
        )
      })}
      {folding &&
        more.map((n, c) =>
          n ? (
            <button key={`more${c}`} className="fr-plain fr-whole-more" onClick={() => setOpen(true)} style={{ gridColumn: c + 1, gridRow: MAX_ROWS }} title="Show every whole-day event">
              +{n} more
            </button>
          ) : null,
        )}
    </div>
  )
  return (
    <div style={{ gridColumn: "2 / -1", minWidth: 0 }}>
      <div style={piled ? { maxHeight: "40vh", overflowY: "auto" } : undefined}>{grid}</div>
      {piled && (
        <button className="fr-plain fr-whole-more" onClick={() => setOpen(false)} style={{ marginBottom: 8 }}>
          Show less
        </button>
      )}
    </div>
  )
}
