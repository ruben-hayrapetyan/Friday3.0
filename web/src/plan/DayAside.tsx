// The day view's side panel (v22): the day in numbers, what the calendar beside it draws, in order, and what's due in
// the next three days.

import { useNavigate } from "react-router"
import type { Block, Item, Schemas } from "@/api/client"
import { useCalendar } from "@/hooks/queries"
import { useClock } from "@/hooks/useClock"
import { clock, dayLabel, dur, when } from "@/lib/format"
import { addDays, toMin } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { dockRoom } from "@/now/dockRoom"
import { useDrawn } from "./drawn"
import { layers } from "./layers"
import { asBlock } from "./Pieces"
import { allOfDay, isOnDay, timeOnDay } from "./wholeDay"

interface Row {
  key: string
  time: string // "2pm", "all day", "until 2pm"
  start: string // on this day, to sort by
  end: string
  title: string
  area?: string | null
  note: string
  fixed: boolean
  allDay: boolean // no hours of its own here: not a block of the day, nor what ends it
  length: number | null // minutes; none for a day it only passes through
  open: () => void
}

const became = (b: Block) => (b.state === "missed" ? "Missed" : b.state === "done" ? "Done" : b.pinned === "locked" ? "Locked" : b.pinned ? "Pinned" : b.tentative ? "Could fit here" : "Planned")

export function DayAside({ date, calendar, plan }: { date: string; calendar: Schemas["CalendarOut"]; plan: Schemas["PlanOut"] }) {
  const { today, select } = useShell()
  const now = useClock() // not the calendar's, read when something last changed (24 Dec, the audit: what ended stayed lit)
  const { color } = useLook()
  const navigate = useNavigate()
  const day = calendar.days.find((d) => d.date === date)
  const hours = plan.day_hours[date] ?? 0
  // What the calendar beside it draws (plan/drawn.ts), by what became of it (23 Dec, the audit: a deleted to-do's block
  // and a missed one were both "Planned" here, and what you timed was left out).
  const drawn = useDrawn(plan, { has: (d) => calendar.days.some((x) => x.date === d && !!x.vacation) })
  const work = (b: Block, note: string, open = () => select(b)): Row => ({ key: b.key, time: clock(b.start), start: b.start, end: b.end, title: b.title, area: b.area, note, fixed: false, allDay: false, length: toMin(b.end) - toMin(b.start), open })
  // Not one you said you're not going to, or a break paused: it isn't on your day (as the sidebar's list, 20 Nov).
  const { going, proposed } = layers(plan.fixed.filter((f): f is Item & { start: string; end: string } => !!f.end && isOnDay(f, date)))
  const event = (f: Item & { start: string; end: string }): Row => {
    const allDay = allOfDay(f, date)
    const began = f.start.startsWith(date)
    return { key: `F${f.id}`, time: timeOnDay(f, date), start: began ? f.start : `${date}T00:00`, end: f.end, title: f.title, area: f.area, note: "Fixed time", fixed: true, allDay, length: began && !allDay ? toMin(f.end) - toMin(f.start) : null, open: () => select(asBlock(f)) }
  }
  const rows = [
    ...[...drawn.blocks.map((b) => work(b, became(b))), ...drawn.sessions.map((b) => work(b, "Timed")), ...drawn.meals.map((m) => work(m.block, m.eating ? "Eating now" : "Done", () => navigate("/insights?tab=meals")))].filter((r) => r.start.startsWith(date)),
    ...[...going, ...proposed].map(event),
  ].sort((a, b) => Number(b.allDay) - Number(a.allDay) || a.start.localeCompare(b.start))
  const timed = rows.filter((r) => !r.allDay)
  const free = day ? Math.max(0, day.cap_hours - hours) : 0
  const stats = [
    { k: "focused", v: `${hours.toFixed(1)} h` },
    { k: "blocks", v: String(timed.length) },
    { k: "room left", v: `${free.toFixed(1)} h` },
  ]
  // The three days' deadlines, read here: the calendar beside it holds this day's alone (23 Dec, the audit: "Nothing."
  // of a quiz due tomorrow), and asking it for more days would stretch the hours it shows to theirs.
  const coming = useCalendar(date, 3)
  const soon = (coming.data?.dues ?? []).filter((d) => d.due >= date && d.due < addDays(date, 3)).sort((a, b) => a.due.localeCompare(b.due))
  // The latest to end, which a long event round a short to-do is; one that goes on into another day doesn't end this one.
  const ends = timed.filter((r) => !isOnDay(r, addDays(date, 1))).map((r) => r.end)
  const last = ends.length ? ends.reduce((a, b) => (b > a ? b : a)) : null
  return (
    <aside
      className="fr-scroll-column"
      style={{
        position: "absolute",
        right: 12,
        top: 60,
        bottom: 0,
        width: 340,
        zIndex: 5,
        display: "flex",
        flexDirection: "column",
        gap: 16,
        padding: `18px 18px ${dockRoom(120)}`,
        overflowY: "auto",
        borderRadius: "var(--radius-lg) var(--radius-lg) 0 0",
        background: "var(--color-surface)",
        boxShadow: "0 0 0 1px color-mix(in srgb, var(--color-text) 6%, transparent)",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <span className="fr-h" style={{ fontSize: 22 }}>
          {dayLabel(date, { long: true })}
        </span>
        <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
          {day ? `${hours.toFixed(1)} of ${day.cap_hours} h planned` : ""}
          {last ? `, last block ends ${clock(last)}` : ""}
        </span>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0,1fr))", gap: 8 }}>
        {stats.map((x) => (
          <div key={x.k} style={{ display: "flex", flexDirection: "column", gap: 2, padding: 10, borderRadius: "var(--radius-md)", background: "var(--color-bg)" }}>
            <span className="fr-h tnum" style={{ fontSize: 20 }}>
              {x.v}
            </span>
            <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>{x.k}</span>
          </div>
        ))}
      </div>
      <div style={{ display: "flex", flexDirection: "column" }}>
        <span className="fr-kicker" style={{ paddingBottom: 6 }}>
          In order
        </span>
        {rows.map((r) => {
          const past = toMin(r.end) <= now
          return (
            <button
              key={r.key}
              className="fr-plain fr-row fr-hover-soft"
              onClick={r.open}
              style={{ display: "grid", gridTemplateColumns: "44px 3px minmax(0,1fr)", gap: 10, alignItems: "center", padding: "8px 4px", opacity: past ? 0.55 : 1 }}
            >
              <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
                {r.time}
              </span>
              <span style={{ alignSelf: "stretch", borderRadius: 2, background: r.fixed ? "var(--color-neutral-600)" : color(r.area) }} />
              <span style={{ display: "flex", flexDirection: "column", gap: 1, minWidth: 0 }}>
                <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", fontWeight: r.fixed ? 400 : 500 }}>{r.title}</span>
                <span style={{ fontSize: 11, color: "var(--color-neutral-500)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                  {r.length === null ? r.note : `${dur(r.length)}, ${r.note}`}
                </span>
              </span>
            </button>
          )
        })}
        {!rows.length && <span style={{ color: "var(--color-neutral-500)", padding: "8px 4px" }}>Nothing planned.</span>}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span className="fr-kicker">Due in the next 3 days</span>
        {soon.map((d) => (
          <div key={`${d.item_id}${d.due}`} style={{ display: "flex", justifyContent: "space-between", gap: 10, fontSize: 13 }}>
            <span>{d.title}</span>
            <span className="tnum" style={{ color: d.due.startsWith(date) ? "var(--fr-due)" : "var(--color-neutral-300)" }}>
              {when(d.due, today)}
            </span>
          </div>
        ))}
        {!soon.length && !coming.isPending && <span style={{ color: "var(--color-neutral-500)" }}>{coming.isError ? "Couldn’t read what’s due." : "Nothing."}</span>}
      </div>
    </aside>
  )
}
