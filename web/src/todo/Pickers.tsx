// The field pickers the add box and the item detail share (v22): a list of options, a due date (typed the way you'd
// say it, with quick picks), a length, and a repeat.

import { useEffect, useRef, useState } from "react"
import { query } from "@/api/client"
import { Chip, Icon, Seg, useMenuClose } from "@/components/fr/controls"
import { useClock } from "@/hooks/useClock"
import { useSteps } from "@/hooks/useSteps"
import { clockTime, dayLabel, dur, monthDay, parseLength, weekday } from "@/lib/format"
import { useMenuPlace } from "@/lib/menuPlace"
import { addDays, fromMin, toMin } from "@/lib/time"
import { fitHint } from "@/lib/fitHint"
import { splitCount, timesSaid } from "@/shell/repeats"

const DOWS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

export interface PickOption<T> {
  value: T
  label: string
  swatch?: string
}

export function ListPicker<T>({ options, value, onPick }: { options: PickOption<T>[]; value: T; onPick: (v: T) => void }) {
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
      {options.map((o) => (
        <Chip key={o.label} on={o.value === value} swatch={o.swatch} onClick={() => onPick(o.value)}>
          {o.label}
        </Chip>
      ))}
    </div>
  )
}

/** The end of the day a due "today" means, and tonight's: Friday's day, or once that's over (after midnight, before your
 * day start) the day that's begun, as the add line reads it (core/quickadd.py; 23 Dec, the audit: it was 11:59pm of the
 * day before, already past). */
const endToday = (today: string, now: string): string => (`${today}T23:59` < now ? `${now.slice(0, 10)}T23:59` : `${today}T23:59`)

const dowOf = (date: string) => (new Date(toMin(date) * 60000).getUTCDay() + 6) % 7 // Monday is 0

// A day's names as typed, Monday first: read here, at once, the way the server reads them (its next one, today
// included), so "today" and Enter, typed quickly, set the day before the server could answer (28 Oct: "sometimes
// when i type today and hit enter quickly it doesn't save").
const DAY_NAMES = [/^mon(day)?$/, /^tue(s|sday)?$/, /^wed(s|nesday)?$/, /^thu(r|rs|rsday)?$/, /^fri(day)?$/, /^sat(urday)?$/, /^sun(day)?$/]

/** "in 3 days", "in 2 hours", "eod", and the plain days ("today", "tomorrow", "fri", "this fri"), each at the end of
 * the day: what's read without asking the server. Null otherwise. `today` is Friday's day, which starts at your day
 * start: before then, "today" is the day the Today button means (12 Nov: at 00:30 the two named different days), and
 * never one already past (`endToday`); a weekday gone by is next week's. */
export function readRelative(text: string, now: string, today = now.slice(0, 10)): string | null {
  const t = text.trim().toLowerCase().replace(/\s+/g, " ")
  if (/^(eod|end of (the )?day|tonight|midnight|today|tod)$/.test(t)) return endToday(today, now)
  if (/^(tomorrow|tmrw|tmr|tom|tmw)$/.test(t)) return `${addDays(today, 1)}T23:59`
  const day = DAY_NAMES.findIndex((name) => name.test(t.replace(/^this /, "")))
  if (day >= 0) {
    const due = `${addDays(today, (day - dowOf(today) + 7) % 7)}T23:59`
    return due < now ? `${addDays(due.slice(0, 10), 7)}T23:59` : due
  }
  const m = /^in\s+(\d+(?:\.\d+)?|an?|one)\s*(m|mins?|minutes?|h|hrs?|hours?|d|days?|w|wks?|weeks?)$/.exec(t)
  if (!m) return null
  const n = /^\d/.test(m[1]) ? Number(m[1]) : 1
  const unit = m[2][0]
  if (unit === "d" || unit === "w") return `${addDays(today, n * (unit === "w" ? 7 : 1))}T23:59`
  return fromMin(toMin(now) + Math.round(n * (unit === "h" ? 60 : 1)))
}

/** A typed due date as Friday reads it: a local time, null for "none", undefined while it can't be read. */
export function useDueReading(text: string, now: string, today?: string): { due: string | null | undefined; reading: boolean } {
  const [read, setRead] = useState<{ for: string; due: string | null | undefined }>({ for: "", due: undefined })
  const t = text.trim()
  const local = !t ? null : /^(none|no due( date)?|clear|-)$/i.test(t) ? null : readRelative(t, now, today)
  useEffect(() => {
    if (!t || local !== null || /^(none|no due( date)?|clear|-)$/i.test(t)) return
    // an answer for what was typed before is dropped: come last, it left the box "Reading…" (24 Dec, the audit)
    let gone = false
    const read = (due: string | undefined) => gone || setRead({ for: t, due })
    const timer = setTimeout(
      () =>
        query("parse", { text: `x due ${t}` }).then(
          // as Friday reads it: a bare time gone by today is already tomorrow's there, and a date you name stays that
          // date (24 Dec, the audit: "oct 22 2pm" typed at 4pm that day was the 23rd)
          ({ fields: f }: { fields: Record<string, unknown> }) => read([f.due, f.due_local].find((d) => typeof d === "string") as string | undefined),
          () => read(undefined),
        ),
      150,
    )
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [t, local, now])
  if (!t) return { due: undefined, reading: false }
  if (local !== null || /^(none|no due( date)?|clear|-)$/i.test(t)) return { due: local, reading: false }
  return read.for === t ? { due: read.due, reading: false } : { due: undefined, reading: true }
}

/** The due picker's quick picks for a due of `value`, none already past. Each keeps the due's time of day while that's
 * still to come (23 Dec, the audit: due yesterday at 2pm, Today pressed at 4pm was today at 2pm, late still). After
 * midnight, before your day start, today's end is over: the day that's begun is offered as Tomorrow, as the rest of
 * the page says it. */
export function quickDues(value: string | null, today: string, now: string, inherited = false): [string, string | null][] {
  const friday = addDays(today, (4 - dowOf(today) + 7) % 7 || 7)
  const on = (day: string) => {
    const kept = `${day}T${value?.slice(11, 16) || "23:59"}`
    return kept > now ? kept : `${day}T23:59`
  }
  return [
    ...(endToday(today, now).startsWith(today) ? [["Today", on(today)] as [string, string]] : []),
    ["Tomorrow", on(addDays(today, 1))],
    [`${weekday(friday)} ${Number(friday.slice(8, 10))}`, on(friday)],
    ["In a week", on(addDays(today, 7))],
    [inherited ? "With its project" : "No due date", null],
  ]
}

/** What's typed in a due box and not entered yet: read, still being read, or not a day (`due` undefined). */
export interface DueTyped {
  text: string
  due: string | null | undefined
  reading: boolean
}

/** A due date typed the way you'd say it ("fri 5pm", "tomorrow", "oct 30", "in 3 days", "none"), read as you type and
 * set on Enter; quick picks for the usual ones. personal's DuePicker, in place of a month grid and a time box.
 * `value` is local `YYYY-MM-DDTHH:MM` or null. */
export function DuePicker(props: {
  value: string | null
  today: string
  onPick: (v: string | null) => void
  onDone?: () => void
  stacked?: boolean
  autoFocus?: boolean
  onEnterEmpty?: () => void // Enter with nothing typed
  onSend?: (due: string | null | undefined) => void // Shift-Enter: the due typed, if it reads, and send what it's for
  placeholder?: string
  inherited?: string | null // a step's project's due, which it has while it has none of its own
  onTyped?: (typed: DueTyped | null) => void // what's typed and not entered, for a form whose own button uses it
  mixed?: boolean // for several to-dos, whose dues differ: no one due to say or light
}) {
  const { value, today, onPick, onDone, autoFocus = true, onEnterEmpty, onSend, placeholder, inherited, onTyped, mixed } = props
  const now = fromMin(useClock())
  const [text, setText] = useState("")
  const { due, reading } = useDueReading(text, now, today)
  // Enter pressed while the server is still reading what was typed: kept, and done once it has read it.
  const [waiting, setWaiting] = useState<"enter" | "send" | null>(null)
  useEffect(() => {
    if (!waiting || reading) return
    setWaiting(null)
    if (waiting === "send") onSend?.(due)
    else if (due !== undefined) set(due)
  })
  const typed = text.trim()
  useEffect(() => onTyped?.(typed ? { text: typed, due, reading } : null), [typed, due, reading, onTyped])
  const set = (v: string | null) => {
    onPick(v)
    setText("")
    onDone?.()
  }
  const readable = text.trim() !== "" && due !== undefined
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, maxWidth: 420 }}>
      <input
        className="input"
        autoFocus={autoFocus}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && e.shiftKey && onSend) {
            e.preventDefault()
            e.stopPropagation()
            if (reading) setWaiting("send")
            else onSend(readable ? due : undefined)
          } else if (e.key === "Enter") {
            e.preventDefault()
            if (!text.trim()) onEnterEmpty?.()
            else if (readable) set(due ?? null)
            else if (reading) setWaiting("enter")
          }
          // the words first; the box empty, it closes, or what it's in does (23 Dec, the audit: it swallowed the key)
          if (e.key === "Escape" && (text || onDone)) (e.stopPropagation(), text ? setText("") : onDone?.())
        }}
        placeholder={placeholder ?? "fri 5pm, tomorrow, oct 30, in 3 days…"}
        aria-label="Due"
        ref={fitHint}
        style={{ padding: "6px 10px", minHeight: 0, fontSize: 13 }}
      />
      {/* what's set, in words (17 Nov: "Now: Due …" in mono under an empty box was "VERY confusing": it read as the
          time now, not the due chosen) */}
      <span data-due-reading style={{ fontSize: 12, color: text.trim() && !readable && !reading ? "var(--fr-due)" : "var(--color-neutral-400)" }}>
        {/* a step with none of its own is due with its project (27 Nov, a user's notes: "Mon 14 Dec 23:59, with its
            project" above "No due date yet.", the same due read two ways, reported in 0.6.4 too) */}
        {!text.trim() ? (mixed ? "Each its own." : value ? dueSummary(value, today) : inherited ? `${dueSummary(inherited, today)}, with its project. A date here gives it its own.` : "No due date yet.") : reading ? "Reading…" : readable ? `→ ${dueSummary(due ?? null, today)} · Enter to set` : "Can’t read that. Try “fri 5pm” or “oct 30”."}
      </span>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
        {quickDues(value, today, now, !!inherited).map(([label, v]) => (
          <Chip key={label} on={!mixed && (v === null ? value === null : value?.slice(0, 10) === v.slice(0, 10))} onClick={() => set(v)}>
            {label}
          </Chip>
        ))}
      </div>
    </div>
  )
}

export function dueSummary(value: string | null, today: string): string {
  if (!value) return "No due date. Friday fits it in where it costs least."
  const date = value.slice(0, 10)
  const days = Math.round((toMin(date) - toMin(today)) / 1440)
  // a past due says how long ago (17 Nov: an overdue assignment read "(in -1 days)")
  const away = days === 0 ? "today" : days === 1 ? "tomorrow" : days === -1 ? "yesterday" : days < 0 ? `${-days} days ago` : `in ${days} days`
  return `Due ${dayLabel(date)}, ${clockTime(value)} (${away})`
}

/** A length box at least as wide as its hint, so the hint is never cut off (17 Nov: "e.g. 12h, 2.5 ho…" in an
 * ongoing project's hours). The box is mono, so a character is 1ch; the rest is its padding and border. */
export function boxWidth(width: number, placeholder: string): string {
  return `max(${width}px, calc(${placeholder.length + 3}ch + 18px))` // two to spare: a fallback mono runs wider
}

/** A length typed as people say it ("45", "1h30", "an hour and a half", "2–3 hours"; personal's reader),
 * with a live reading under it; it settles on Enter or leaving the box, and Escape puts back what was there. Under
 * `least` minutes or over `most` it says so and keeps what you typed (23 Dec, the audit: "10m" read back, then Enter
 * emptied the box with nothing saved or said; 24 Dec: 80 hours a week read back, and was saved as 60). */
export function LengthInput({ value, onPick, width = 110, label = "Length", placeholder = "e.g. an hour and a half", fill = false, least = 0, most = Infinity }: { value: number | null; onPick: (v: number | null) => void; width?: number; label?: string; placeholder?: string; fill?: boolean; least?: number; most?: number }) {
  const [text, setText] = useState<string | null>(null)
  const typed = text === null ? null : parseLength(text)
  const refused = typed === null ? null : typed < least ? `At least ${dur(least)}` : typed > most ? `At most ${dur(most)}` : null
  // Enter and Escape in a list put the focus back on its button, which leaves the box before it's gone: nothing more to
  // settle then (23 Dec, the audit: "100h" and Escape saved 100 hours; and 2h with Enter was sent twice)
  const over = useRef(false)
  const settle = () => {
    const takes = text !== null && typed !== null && !refused && !over.current
    over.current = true
    setText(null)
    if (takes) onPick(typed)
  }
  return (
    <span style={{ display: "inline-flex", flexDirection: "column", gap: 2, flex: "none", maxWidth: "100%", width: fill ? "100%" : undefined }}>
      <input
        className="input tnum"
        value={text ?? (value == null ? "" : dur(value))}
        placeholder={placeholder}
        aria-label={label}
        aria-invalid={text !== null && text.trim() !== "" && (typed === null || !!refused)}
        onChange={(e) => ((over.current = false), setText(e.target.value))}
        onBlur={settle}
        // a plain Enter that settles it goes no further: in a length field it had gone on to the field's own button,
        // which the focus had just come back to, and opened the list again (16 Nov). Shift-Enter still goes on: in the
        // add line it adds the to-do.
        onKeyDown={(e) => {
          // the first Escape puts back what was there, and is no dialog's (24 Dec, the audit: New exam closed, and all
          // you had filled in was gone); a list it's in still closes with it (useMenuClose)
          if (e.key === "Escape") (text === null || e.preventDefault(), (over.current = true), setText(null))
          if (e.key === "Enter") (e.shiftKey || e.preventDefault(), refused || settle())
        }}
        style={{ width: fill ? "100%" : boxWidth(width, placeholder), padding: "4px 8px", minHeight: 0 }}
      />
      {text !== null && text.trim() !== "" && (
        <span className="tnum" style={{ fontSize: 11, color: typed === null || refused ? "var(--fr-due)" : "var(--color-neutral-500)" }}>
          {typed === null ? "Can't read that as a length" : (refused ?? `→ ${dur(typed)}`)}
        </span>
      )}
    </span>
  )
}

/** One press of − or + on a length: a quarter hour under 2 hours, half an hour under 5, an hour above, landing on
 * the step (5h 15m and + is 6h). Never under 15 minutes. */
export function stepLength(min: number, up: boolean): number {
  const step = (up ? min < 120 : min <= 120) ? 15 : (up ? min < 300 : min <= 300) ? 30 : 60
  return Math.max(15, up ? Math.floor(min / step) * step + step : Math.ceil(min / step) * step - step)
}

/** − and + on a length. Presses add up at once and are saved together when you stop (27 Oct: each press read the
 * length before the last one had saved, so six presses made 5h into 5h 15m). */
export function LengthStepper({ value, onSave }: { value: number | null; onSave: (min: number) => unknown }) {
  const { shown, set, changing } = useSteps(value, onSave, SAVE_AFTER_MS)
  const press = (up: boolean) => shown && set(stepLength(shown, up))
  return (
    <>
      <button className="btn btn-icon btn-secondary" disabled={!shown || shown <= 15} onClick={() => press(false)} aria-label={shown ? `Less: ${dur(stepLength(shown, false))}` : "Less time"} title={shown ? dur(stepLength(shown, false)) : undefined} style={{ width: 26, height: 26 }}>
        <Icon name="minus" />
      </button>
      <span className="tnum" style={{ width: 64, flex: "none", whiteSpace: "nowrap", textAlign: "center", color: changing ? "var(--color-accent-300)" : undefined }}>
        {shown ? dur(shown) : "—"}
      </span>
      <button className="btn btn-icon btn-secondary" disabled={!shown} onClick={() => press(true)} aria-label={shown ? `More: ${dur(stepLength(shown, true))}` : "More time"} title={shown ? dur(stepLength(shown, true)) : undefined} style={{ width: 26, height: 26 }}>
        <Icon name="plus" />
      </button>
    </>
  )
}

const SAVE_AFTER_MS = 600

/** A length in minutes; null leaves it to Friday. Under 15 minutes still takes one 15-minute slot. `decided`: the
 * length shown is the one Friday decided. For several tasks (`group`), null is lengths that differ, and there's no
 * leaving it to Friday. */
export function LengthPicker({ value, onPick, group, decided = value === null }: { value: number | null; onPick: (v: number | null) => void; group?: boolean; decided?: boolean }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12, fontSize: 12, color: "var(--color-neutral-400)" }}>
        <LengthInput value={value} onPick={onPick} />
        <span className="fr-h tnum" style={{ fontSize: 22, color: "var(--color-text)" }}>
          {value === null ? (group ? "Each its own" : "Friday decides") : dur(value)}
        </span>
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
        {[5, 15, 30, 60, 120, 180].map((v) => (
          <Chip key={v} on={value === v && !decided} onClick={() => onPick(v)}>
            {dur(v)}
          </Chip>
        ))}
        {!group && (
          <Chip on={decided} onClick={() => onPick(null)}>
            Friday decides
          </Chip>
        )}
      </div>
      {value !== null && value < 15 && <span style={{ fontSize: 12, color: "var(--color-neutral-500)" }}>Planned in a 15-minute slot, the smallest Friday places.</span>}
    </div>
  )
}

export interface Repeat {
  every: string | null // the add command's shorthand or `rrule:…`; null is once
  perWindow: number | null // "3 times a week": Friday picks the days
}

const RRULE_DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
const NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

/** How often it comes back: a few quick picks, chosen days, or a number of times a week. */
export function RepeatPicker({ value, onPick }: { value: Repeat; onPick: (v: Repeat) => void }) {
  const [mode, setMode] = useState<"days" | "times">(value.perWindow ? "times" : "days")
  const [ends, setEnds] = useState<string>(repeatEnd(value.every))
  const days = repeatDays(value.every)
  const times = value.perWindow ?? 3
  const setDays = (next: number[]) => onPick({ every: onDaysToo(value.every, next, ends), perWindow: null })
  const quick: [string, Repeat][] = [
    ["Once", { every: null, perWindow: null }],
    ["Every day", { every: "day", perWindow: null }],
    ["Weekdays", { every: "weekdays", perWindow: null }],
    ["Every week", { every: "week", perWindow: null }],
    ["Every other week", { every: "rrule:FREQ=WEEKLY;INTERVAL=2", perWindow: null }],
    ["Every month", { every: "rrule:FREQ=MONTHLY", perWindow: null }],
    ["3× a week", { every: "week", perWindow: 3 }],
  ]
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {quick.map(([label, r]) => (
          <Chip key={label} on={r.every === stripEnd(value.every) && r.perWindow === value.perWindow} onClick={() => onPick({ ...r, every: withEnd(r.every, ends) })}>
            {label}
          </Chip>
        ))}
      </div>
      <Seg
        options={[
          { value: "days", label: "On days" },
          { value: "times", label: "Times a week" },
        ]}
        value={mode}
        onPick={setMode}
        onBg
      />
      {mode === "days" ? (
        <div style={{ display: "flex", gap: 4 }}>
          {DOWS.map((d, i) => {
            const on = days.includes(i)
            return (
              <button
                key={d}
                aria-label={DAYS[i]}
                aria-pressed={on}
                onClick={() => setDays(on ? days.filter((x) => x !== i) : [...days, i].sort())}
                style={{ width: 32, height: 32, border: 0, borderRadius: "50%", background: on ? "var(--color-accent)" : "transparent", color: on ? "var(--fr-ink)" : "var(--color-text)", boxShadow: on ? "none" : "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 10%, transparent)", font: "inherit", fontSize: 12, cursor: "pointer" }}
              >
                {d.slice(0, 1)}
              </button>
            )
          })}
        </div>
      ) : (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <button className="btn btn-icon btn-secondary" onClick={() => onPick({ every: withEnd("week", ends), perWindow: Math.max(1, times - 1) })} aria-label="Fewer" style={{ width: 26, height: 26 }}>
            <Icon name="minus" />
          </button>
          <span style={{ width: 104, flex: "none", whiteSpace: "nowrap", textAlign: "center" }}>{timesSaid(times)} a week</span>
          <button className="btn btn-icon btn-secondary" onClick={() => onPick({ every: withEnd("week", ends), perWindow: Math.min(7, times + 1) })} aria-label="More" style={{ width: 26, height: 26 }}>
            <Icon name="plus" />
          </button>
          <span style={{ fontSize: 12, color: "var(--color-neutral-500)" }}>Friday picks the days</span>
        </div>
      )}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>Ends</span>
        {[null, 5, 10, 20].map((n) => (
          <Chip
            key={String(n)}
            on={ends === (n ? `;COUNT=${n}` : "")}
            onClick={() => {
              const end = n ? `;COUNT=${n}` : ""
              setEnds(end)
              onPick({ every: withEnd(stripEnd(value.every), end), perWindow: value.perWindow })
            }}
          >
            {n ? `After ${n} times` : "Never"}
          </Chip>
        ))}
      </div>
      <span style={{ fontSize: 13 }}>{repeatSummary(value)}</span>
    </div>
  )
}

/** A repeat's end as its rule says it: ";COUNT=5", ";UNTIL=20261230T235959", or "" for never. */
export const repeatEnd = (every: string | null): string => /;(COUNT|UNTIL)=[^;]+/.exec(every ?? "")?.[0] ?? ""

/** `every` with that end. */
function withEnd(every: string | null, end: string): string | null {
  const rule = every && end ? toRrule(every) : null
  return rule ? `rrule:${rule}${end}` : every
}

/** A repeat without its end, in the add line's own words where it has them ("day", "weekdays", "mon,wed"). */
function stripEnd(every: string | null): string | null {
  if (!every?.startsWith("rrule:")) return every
  const rule = every.slice(6).replace(/;(COUNT|UNTIL)=[^;]+/, "")
  const days = /^FREQ=WEEKLY;BYDAY=([A-Z,]+)$/.exec(rule)
  if (rule === "FREQ=DAILY") return "day"
  if (rule === "FREQ=WEEKLY") return "week"
  if (days) return days[1] === "MO,TU,WE,TH,FR" ? "weekdays" : days[1].split(",").map((d) => NAMES[RRULE_DAYS.indexOf(d)]).join(",")
  return `rrule:${rule}`
}

/** How many weeks apart a repeat's weeks are: 1 for every week, and for any that isn't by the week. */
const weeksApart = (every: string | null): number => Number(/^rrule:FREQ=WEEKLY;INTERVAL=(\d+)/.exec(every ?? "")?.[1] ?? 1)

/** The repeat on `days` (Monday 0) instead, as many weeks apart as it was and with `end`; none with no days. */
export function onDaysToo(every: string | null, days: number[], end: string): string | null {
  if (!days.length) return null
  const apart = weeksApart(every)
  if (apart === 1) return withEnd(days.map((d) => NAMES[d]).join(","), end)
  return `rrule:FREQ=WEEKLY;INTERVAL=${apart};BYDAY=${days.map((d) => RRULE_DAYS[d]).join(",")}${end}`
}

function toRrule(every: string): string | null {
  if (every === "day") return "FREQ=DAILY"
  if (every === "week") return "FREQ=WEEKLY"
  if (every === "weekdays") return "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"
  const names = every.split(",")
  if (names.every((n) => NAMES.includes(n))) return `FREQ=WEEKLY;BYDAY=${names.map((n) => RRULE_DAYS[NAMES.indexOf(n)]).join(",")}`
  return every.startsWith("rrule:") ? every.slice(6) : null
}

/** The days of the week a repeat falls on, Monday 0. */
export function repeatDays(every: string | null): number[] {
  const plain = stripEnd(every)
  if (plain === "weekdays") return [0, 1, 2, 3, 4]
  if (plain === "day") return [0, 1, 2, 3, 4, 5, 6]
  const apart = /^rrule:FREQ=WEEKLY;INTERVAL=\d+;BYDAY=([A-Z,]+)$/.exec(plain ?? "")
  return (apart ? apart[1].split(",").map((d) => RRULE_DAYS.indexOf(d)) : (plain ?? "").split(",").map((n) => NAMES.indexOf(n))).filter((i) => i >= 0)
}

/** A repeat in words. One every few weeks says its day and one with a last day says that (23 Dec, the audit: "read ch 4
 * every other tue" and "gym every fri until dec 30" were only "Repeats", with "Never" lit under Ends). */
export function repeatSummary(r: Repeat): string {
  if (!r.every) return "Once."
  const { count, until } = splitCount(r.every)
  const end = count ? `, ${timesSaid(count)}` : until ? `, until ${monthDay(until)}` : ""
  if (r.perWindow) return `${timesSaid(r.perWindow)} a week${end}. Friday picks the days.`
  const plain = stripEnd(r.every)
  if (plain === "day") return `Every day${end}.`
  if (plain === "week") return `Every week${end}.`
  if (plain === "weekdays") return `Every weekday${end}.`
  const days = repeatDays(r.every).map((d) => DOWS[d])
  const apart = weeksApart(r.every)
  if (days.length && apart === 1) return `Every ${days.join(", ")}${end}.`
  if (days.length) return `${apart === 2 ? (days.length === 1 ? "Every other" : "Every other week on") : `Every ${apart} weeks on`} ${days.join(", ")}${end}.`
  return `${everyN(plain ?? "") ?? "Repeats"}${end}.`
}

/** "Every other week", "Every 4 weeks", "Every month", "Every 3 days" for a rule with no days named. */
export function everyN(every: string): string | null {
  const m = /^rrule:FREQ=(DAILY|WEEKLY|MONTHLY|YEARLY)(?:;INTERVAL=(\d+))?$/.exec(every)
  if (!m) return null
  const unit = { DAILY: "day", WEEKLY: "week", MONTHLY: "month", YEARLY: "year" }[m[1] as "DAILY"]
  const n = Number(m[2] ?? 1)
  return n === 1 ? `Every ${unit}` : n === 2 ? `Every other ${unit}` : `Every ${n} ${unit}s`
}

export function repeatLabel(r: Repeat): string {
  if (!r.every) return "Once"
  if (r.perWindow) return `${r.perWindow}× a week`
  return repeatSummary(r).replace(/\.$/, "").replace(". Friday picks the days", "")
}

export const COMMON_LENGTHS = [60, 120, 240, 360, 600, 1200]

/** A length as a value that opens a picker, as Friday's other dropdowns do: common amounts, and a box to type any
 * amount ("100h", "an hour and a half"). One click picks; typing and Enter picks what it read. (16 Nov: lengths were
 * − and + only, then a bare box between them, "super unintuitive": "what if i need 100 hours, i just want to type it".)
 * `none` names the empty choice where there is one ("None": no prep); `most`, the longest it takes. */
export function LengthField(props: { value: number | null; onPick: (minutes: number | null) => void; label: string; amounts?: number[]; none?: string; unit?: string; most?: number }) {
  const { value, onPick, label, amounts = COMMON_LENGTHS, none, unit = "", most } = props
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const escape = useMenuClose(open, setOpen, box, button)
  useMenuPlace(open, button, list) // over the page beside its button: nothing clips it
  const shown = value ? `${dur(value)}${unit}` : (none ?? "Not set")
  const pick = (m: number | null) => (onPick(m), setOpen(false), button.current?.focus())
  return (
    <div ref={box} className="fr-menu" onKeyDown={escape}>
      <button ref={button} className="fr-menu-button tnum" aria-haspopup="dialog" aria-expanded={open} aria-label={`${label}: ${shown}`} onClick={() => setOpen(!open)}>
        <span>{shown}</span>
        <Icon name="caret-down" size={12} />
      </button>
      {open && (
        <div ref={list} className="fr-float" role="dialog" aria-label={label} style={{ position: "absolute", zIndex: 40, top: "calc(100% + 4px)", right: 0, width: "min(280px, calc(100vw - 24px))", padding: 10, display: "flex", flexDirection: "column", gap: 10, borderRadius: "var(--radius-md)" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {none && (
              <Chip on={!value} onClick={() => pick(null)}>
                {none}
              </Chip>
            )}
            {amounts.map((m) => (
              <Chip key={m} on={value === m} onClick={() => pick(m)}>
                {dur(m)}
              </Chip>
            ))}
          </div>
          {/* the box under its words, as wide as the popup: beside them it ran past the popup's edge in the Mac's mono
              (28 Nov, the user's screenshot), and whatever the face it fits */}
          <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: "var(--color-neutral-300)" }}>
            <span>Or type</span>
            <LengthInput value={null} least={15} most={most} onPick={(m) => m && pick(m)} fill label={`${label}, typed`} placeholder="e.g. 100h, 1.5 hours" />
          </label>
        </div>
      )}
    </div>
  )
}
