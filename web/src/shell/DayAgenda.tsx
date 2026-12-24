// The sidebar's agenda (personal's): the chosen day's events, planned work and deadlines in one
// timeline by the clock, with today's red line between what's done and what's to come. Before the line, the work as
// it went: what you timed, when you did it, and what was missed struck through (Friday planned it again).

import { useLocation, useNavigate } from "react-router"
import { type Drawn, drawnOf, useDrawn } from "@/plan/drawn"
import { allOfDay, isOnDay, timeOnDay } from "@/plan/wholeDay"
import { useShownPlan } from "@/plan/shown"
import type { Block, Item, Schemas } from "@/api/client"
import { useClock } from "@/hooks/useClock"
import { useCalendar } from "@/hooks/queries"
import { clock, weekday } from "@/lib/format"
import { eventPaint } from "@/lib/pigments"
import { addDays, fromMin, toMin } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { draftOf } from "./eventDraft"
import { useShell } from "./ShellContext"

interface Entry {
  key: string
  start: string
  end: string | null
  title: string
  sort: "event" | "work" | "due" | "allday"
  time: string // as said beside it
  area: string | null | undefined
  block: Block
  event?: Item // a calendar event, opened in the drawer
  missed?: boolean // planned, not done: struck through
  meal?: boolean // one you ate, opened where it's changed
}

export function DayAgenda() {
  const { agendaDay, select, setEvent } = useShell()
  const { color, light } = useLook()
  const now = useClock()
  // Today is the calendar's date, turning at midnight (15 Nov), as the calendar's columns are
  const today = fromMin(now).slice(0, 10)
  const day = agendaDay ?? today
  const calendar = useCalendar(addDays(day, -1), 2).data // the day before too: its night is on this one
  const plan = useShownPlan(`${day}T00:00`, `${addDays(day, 1)}T00:00`, { quiet: true }).data
  const entries = agendaOf(day, plan, calendar, useDrawn(plan, breaksOf(calendar)))
  const nowAt = day === today ? nowAfter(entries, now) : -1
  // An event opens beside the plan, so from another page Friday goes there first (23 Dec, the audit: nothing happened)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const open = (e: Entry) => {
    if (e.meal) return void navigate("/insights?tab=meals")
    if (!e.event) return select(e.block)
    if (pathname !== "/") navigate("/")
    setEvent(draftOf(e.event))
  }
  const title = day === today ? "Today" : `${weekday(day)} ${Number(day.slice(8, 10))}`
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 2, padding: "0 4px" }}>
      <span className="fr-eyebrow" style={{ padding: "0 4px 4px" }}>
        {title}
      </span>
      {!plan || !calendar ? null : entries.length === 0 ? (
        <span style={{ padding: "2px 4px", fontSize: 12, color: "var(--color-neutral-500)" }}>Nothing on this day.</span>
      ) : (
        entries.map((e, i) => (
          <div key={e.key} style={{ display: "contents" }}>
            {i === nowAt && <NowRule />}
            <button
              className="fr-plain fr-hover"
              data-pick
              onClick={() => open(e)}
              title={e.title}
              style={{ display: "grid", gridTemplateColumns: "42px 3px minmax(0,1fr)", gap: 7, alignItems: "center", padding: "3px 4px", borderRadius: "var(--radius-sm)" }}
            >
              <span className="tnum" style={{ fontSize: 11, color: "var(--color-neutral-500)", textAlign: "right" }}>
                {e.time}
              </span>
              <span style={{ alignSelf: "stretch", borderRadius: 2, background: e.sort === "due" ? "var(--fr-now)" : e.sort === "work" ? (e.area || e.block.preset ? color(e.area, e.block.preset) : "var(--color-accent)") : e.event ? eventPaint(e.event, light) : "var(--color-neutral-500)" }} />
              <span style={{ fontSize: 12.5, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", color: e.sort === "due" ? "var(--fr-due)" : e.missed ? "var(--color-neutral-500)" : undefined, textDecoration: e.missed ? "line-through" : undefined }}>
                {e.key.startsWith("S") ? `◷ ${e.title}` : e.title}
              </span>
            </button>
          </div>
        ))
      )}
      {nowAt === entries.length && entries.length > 0 && <NowRule />}
    </div>
  )
}

function NowRule() {
  return <div role="separator" aria-label="Now" style={{ height: 2, margin: "2px 4px", borderRadius: 1, background: "var(--fr-now)" }} />
}

/** Where the now line goes: above the first thing not over yet, or below them all. */
export function nowAfter(entries: Entry[], now: number): number {
  const next = entries.findIndex((e) => e.time !== "all day" && toMin(e.end ?? e.start) > now)
  return next < 0 ? entries.length : next
}

/** Whether an event is on the day's list, or fills it in the mini month: not one you said you're not going to, which the
 * calendar draws faint behind, to change your mind there; here it read as on your day (20 Nov, you: "the sidebar of
 * 'today' shows deleted events even when they don't show up in the main calendar"). */
export function isListed(f: Item, day: string, onBreak: boolean): f is Item & { start: string; end: string } {
  if (!f.start || !f.end || f.event_kind === "shove" || f.left_out === "skipped" || (onBreak && f.left_out === "paused")) return false
  return isOnDay({ start: f.start, end: f.end }, day)
}

// A break day has a list, not times (breaks/): its paused events and planned work aren't the day's; what you timed is.
// Work is its planning day's (plan/drawn.ts): at 12:15am it's still the day before's.
const breaksOf = (calendar: Schemas["CalendarOut"] | undefined) => new Set((calendar?.days ?? []).filter((d) => d.vacation).map((d) => d.date))

/** The day's events, work and deadlines, by the clock; all-day events first, then what began a day before. `drawn`: the
 * work as the calendar draws it, a meal you ate when you ate it (24 Dec, the audit: here it stood where it was planned). */
export function agendaOf(day: string, plan: Schemas["PlanOut"] | undefined, calendar: Schemas["CalendarOut"] | undefined, drawn: Drawn = drawnOf(plan ?? { blocks: [], sessions: [] }, [], breaksOf(calendar))): Entry[] {
  const out: Entry[] = []
  const onBreak = breaksOf(calendar).has(day)
  for (const f of plan?.fixed ?? []) {
    if (!isListed(f, day, onBreak)) continue
    const times = { start: f.start, end: f.end }
    out.push({ key: `F${f.id}`, ...times, time: timeOnDay(times, day), title: f.title, sort: allOfDay(times, day) ? "allday" : "event", area: f.area, block: fixedBlock(f as Item & { start: string; end: string }), event: f })
  }
  const work = (b: Block, meal = false) => {
    if (isOnDay(b, day)) out.push({ key: b.key, start: b.start, end: b.end, time: timeOnDay(b, day), title: b.title, sort: "work", area: b.area, block: b, missed: b.state === "missed", meal })
  }
  for (const b of [...drawn.blocks, ...drawn.sessions]) work(b)
  for (const m of drawn.meals) work(m.block, true)
  for (const d of calendar?.dues ?? []) {
    if (d.due.startsWith(day)) {
      out.push({ key: `D${d.item_id}`, start: d.due, end: null, time: d.due.endsWith("T23:59") ? "due" : clock(d.due), title: d.title, sort: "due", area: null, block: { key: `D${d.item_id}`, item_id: d.item_id, title: d.title, start: d.due, end: d.due } })
    }
  }
  const rank = (e: Entry) => (e.sort === "allday" ? "" : e.start)
  return out.sort((a, b) => rank(a).localeCompare(rank(b)) || a.title.localeCompare(b.title))
}

function fixedBlock(f: Item & { start: string; end: string }): Block {
  return { key: `F${f.id}`, item_id: f.id, title: f.title, area: f.area, start: f.start, end: f.end }
}
