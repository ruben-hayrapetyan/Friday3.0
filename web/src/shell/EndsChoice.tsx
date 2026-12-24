// When a repeating event stops (4 Dec, the user: "add functionality for making an repeat have a stop date", "not for
// repeated tasks rather repeated events"; their choice: an Ends row): said as it is set ("Never", "Thu 10 Dec · 3 more
// times", "After 10 times"), a click opening a short list of choices that each say what they do, as To-do details'
// rows do (16 Nov: "Inline buttons, segments and number boxes were super unintuitive"). The event editor and Settings →
// Repeating use it; "Make this the last one" is on the event's card.

import { useState } from "react"
import { useVacations } from "@/breaks/BreakDialog"
import { Menu } from "@/components/fr/controls"
import { useClock } from "@/hooks/useClock"
import { when } from "@/lib/format"
import { addDays, fromMin } from "@/lib/time"
import { useDueReading } from "@/todo/Pickers"
import { splitCount, timesSaid } from "./repeats"

export type End = { last: string | null; times: number | null }

/** The last day of `today`'s month. */
export function monthEnd(today: string): string {
  const [y, m] = [Number(today.slice(0, 4)), Number(today.slice(5, 7))]
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10)
}

/** An end in words: "Never", "After 10 times", "Thu, Dec 10 · 3 more times" (`left`: its times still to come). */
export function endSaid(end: End, today: string, left?: number | null): string {
  if (end.times) return `After ${timesSaid(end.times)}`
  if (!end.last) return "Never"
  const day = when(end.last, today)
  if (left == null) return day
  if (left === 0) return `${day} · none left`
  return `${day} · ${left === 1 ? "this is the last" : `${left} more times`}`
}

/** A saved repeat's end, from its row in `series_list`. A calendar's own repeat of so many times says so (23 Dec, the
 * audit: "Never"), until you give it a last day here: that one counts then, though its rule still has the number. */
export function endOf(row: { ends?: string | null; external?: boolean; rule?: string }): End {
  return { last: row.ends ?? null, times: row.external && row.ends ? null : splitCount(`rrule:${row.rule}`).count }
}

const COMMON_TIMES = [5, 10, 15, 20]

export function EndsChoice(props: { end: End; today: string; left?: number | null; first?: string; next?: string | null; onPick: (end: End) => void; label?: string }) {
  // `first`: when a new repeat starts; `next`: a saved one's next time
  const { end, today, left, first, next, onPick, label = "Ends" } = props
  const [asking, setAsking] = useState<"date" | "times" | null>(null)
  const breaks = useVacations().data?.vacations ?? []
  const notBefore = first?.slice(0, 10) ?? today
  // The month's end and your next break, as long as it still happens before them (23 Dec, the audit: "Before your next
  // break" for one starting after that break ended it before its first day), and never one that's over: a saved one's
  // next time can be a day gone by (24 Dec, the audit: it offered the break you're back from, ending it in the past).
  const start = (first ?? next)?.slice(0, 10) ?? today
  const from = start > today ? start : today
  const nextBreak = breaks.filter((b) => b.start > from).sort((a, b) => a.start.localeCompare(b.start))[0]
  const month = monthEnd(today)
  const options = [
    ...(end.last || end.times ? [{ value: "now", label: endSaid(end, today, left) }] : []),
    { value: "never", label: "Never" },
    ...(month >= from ? [{ value: "month", label: "End of this month", hint: when(month, today) }] : []),
    ...(nextBreak ? [{ value: "break", label: "Before your next break", hint: `${when(addDays(nextBreak.start, -1), today)}, before ${nextBreak.name}` }] : []),
    { value: "date", label: "On a date…", hint: "Type it, like “dec 10” or “in 3 weeks”" },
    { value: "times", label: "After a number of times…" },
  ]
  return (
    <span style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
      <Menu
        label={label}
        options={options}
        value={end.last || end.times ? "now" : "never"}
        onPick={(v) => {
          setAsking(v === "date" || v === "times" ? v : null)
          // picked where it's so already, nothing changes (23 Dec, the audit: sent, it took off an end the calendar had)
          if (v === "never" && (end.last || end.times)) onPick({ last: null, times: null })
          if (v === "month") onPick({ last: month, times: null })
          if (v === "break" && nextBreak) onPick({ last: addDays(nextBreak.start, -1), times: null })
        }}
      />
      {asking === "date" && <DateAsk today={today} notBefore={notBefore} onPick={(last) => (setAsking(null), onPick({ last, times: null }))} />}
      {asking === "times" && <TimesAsk value={end.times} onPick={(times) => (setAsking(null), onPick({ last: null, times }))} />}
    </span>
  )
}

/** A day typed the way you'd say it, read as you type: "dec 10", "fri", "in 3 weeks". */
function DateAsk({ today, notBefore, onPick }: { today: string; notBefore: string; onPick: (day: string) => void }) {
  const now = fromMin(useClock())
  const [text, setText] = useState("")
  const { due, reading } = useDueReading(text, now, today)
  const day = due ? due.slice(0, 10) : null
  const early = day !== null && day < notBefore
  const said = !text.trim() ? "" : reading ? "Reading…" : !day ? "Not a date Friday can read" : early ? `That's before it starts (${when(notBefore, today)})` : `Last one on ${when(day, today)}`
  const set = () => day && !early && onPick(day)
  return (
    <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      <input
        className="input"
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && set()}
        placeholder="dec 10, in 3 weeks…"
        aria-label="Last day"
        style={{ width: 160, padding: "2px 8px", minHeight: 0 }}
      />
      <button className="btn btn-ghost" onClick={set} disabled={!day || early}>
        Set
      </button>
      <span className="fr-kicker" aria-live="polite">
        {said}
      </span>
    </span>
  )
}

/** How many times: the common amounts, and a box to type any. */
function TimesAsk({ value, onPick }: { value: number | null; onPick: (times: number) => void }) {
  const [typed, setTyped] = useState(value ? String(value) : "")
  const n = Number(typed)
  const ok = Number.isInteger(n) && n >= 1 && n <= 1000
  return (
    <span style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
      {COMMON_TIMES.map((t) => (
        <button key={t} className="btn btn-ghost" onClick={() => onPick(t)} aria-pressed={value === t}>
          {t} times
        </button>
      ))}
      <input
        className="input tnum"
        inputMode="numeric"
        value={typed}
        onChange={(e) => setTyped(e.target.value.replace(/\D/g, ""))}
        onKeyDown={(e) => e.key === "Enter" && ok && onPick(n)}
        placeholder="Other"
        aria-label="Times"
        style={{ width: 64, padding: "2px 6px", minHeight: 0 }}
      />
      <button className="btn btn-ghost" onClick={() => ok && onPick(n)} disabled={!ok}>
        Set
      </button>
    </span>
  )
}
