// The calendar's top on a phone (change 1, drawn 25 Dec), as the iPhone app's: what it shows, the month, and + over
// seven days from today, with the chosen day's date under them.
import { Icon } from "@/components/fr/controls"
import { useDate } from "@/hooks/useClock"
import { dayLabel, weekday } from "@/lib/format"
import { addDays, dayRange, toMin } from "@/lib/time"
import { useShell, type View } from "@/shell/ShellContext"
import { useWhatIf } from "@/whatif/store"
import { WhatIfBar } from "@/whatif/WhatIfPanel"
import { AddButton } from "./AddSheet"
import { useSwipe } from "./swipe"

/** The first of the seven days `chosen` is among, counted in sevens from today: the strip holds still as you press them. */
export function stripFrom(chosen: string, today: string): string {
  return addDays(today, 7 * Math.floor((toMin(chosen) - toMin(today)) / 1440 / 7))
}

export function PlanHead({ view, first, title, show, marks }: { view: View; first: string; title: string; show: React.ReactNode; marks: React.ReactNode }) {
  const { place, setPlace } = useShell()
  const today = useDate()
  const chosen = place.first ?? today
  const go = (day: string) => setPlace({ view: view === "month" ? 1 : view, first: day === today ? null : day })
  const swipe = useSwipe((by) => go(addDays(chosen, 7 * by)))
  const trying = useWhatIf().on
  const month = view === "month"
  return (
    <div className="ph-head">
      <div className="ph-bar">
        {show}
        <button className="fr-plain fr-h" onClick={() => setPlace(month ? { view: 1, first: null } : { view: "month", first: `${first.slice(0, 7)}-01` })} aria-label={month ? `${title}: back to today` : `${title}: the whole month`}>
          {title}
          <Icon name={month ? "caret-up" : "caret-down"} size={12} />
        </button>
        <AddButton />
      </div>
      {trying && (
        <div style={{ display: "flex", padding: "0 12px 6px", minWidth: 0 }}>
          <WhatIfBar tight />
        </div>
      )}
      {!month && (
        <div className="ph-strip" role="group" aria-label="Days" {...swipe}>
          {dayRange(stripFrom(chosen, today), 7).map((day) => (
            <button key={day} aria-pressed={day === chosen} aria-label={dayLabel(day, { long: true })} data-today={day === today || undefined} onClick={() => go(day)}>
              <small>{weekday(day).slice(0, 1)}</small>
              <span className="tnum">{Number(day.slice(8, 10))}</span>
            </button>
          ))}
        </div>
      )}
      <div className="ph-date">
        {!month && <span className="fr-h">{dayLabel(chosen, { long: true })}</span>}
        {marks}
      </div>
    </div>
  )
}
