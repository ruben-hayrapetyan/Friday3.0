// A break day's list (18 Nov: "open like a different version of todo"; 20 Dec: inside the calendar, breaks/BreakLane):
// what to get done that day to stay on track, by name, no times ("make it about tasks"). Tick one off, or time it
// ("i really liked the timer"): what you time shows on the calendar where you worked. What's left moves on.

import { type QueryClient, useQuery } from "@tanstack/react-query"
import { errorWords, query, type Schemas } from "@/api/client"
import { Check, H, Icon } from "@/components/fr/controls"
import { useStatus } from "@/hooks/queries"
import { useElapsed } from "@/hooks/useClock"
import { useCommand } from "@/hooks/useCommand"
import { dur, hms } from "@/lib/format"
import { useShell } from "@/shell/ShellContext"
import { useLook } from "@/theme/LookProvider"
import { dayWords, things } from "./words"
import { otherTimed, startWords } from "@/now/startWords"

type DayOut = Schemas["VacationDayOut"]
type Thing = Schemas["VacationThing"]

export const dayKey = (date: string) => ["vacation_day", date] as const

export const useBreakDay = (date: string | null) =>
  useQuery({ queryKey: dayKey(date ?? ""), queryFn: () => query("vacation_day", { date: date ?? "" }), enabled: !!date })

/** A tick shows at once (UI-PRINCIPLES: 1/10 s): on the day's list and on its line on the calendar. */
export function tickedNow(client: QueryClient, input: { date: string; item_id: number; ticked?: boolean }): void {
  const ticked = input.ticked ?? true
  let moved = 0
  client.setQueryData<DayOut>(dayKey(input.date), (day) => {
    if (!day) return day
    const items = day.items.map((t) => (t.item_id === input.item_id && t.ticked !== ticked ? ((moved = ticked ? 1 : -1), { ...t, ticked }) : t))
    return { ...day, items, vacation: day.vacation && { ...day.vacation, ticked: (day.vacation.ticked ?? 0) + moved } }
  })
  client.setQueriesData<Schemas["CalendarOut"]>({ queryKey: ["calendar"] }, (cal) =>
    cal && { ...cal, days: cal.days.map((d) => (d.date === input.date && d.vacation ? { ...d, vacation: { ...d.vacation, ticked: Math.max(0, (d.vacation.ticked ?? 0) + (moved || (ticked ? 1 : -1))) } } : d)) },
  )
}

/** A break day's list: what it is, how far along, each thing to tick or time: the day view's lane inside the
 * calendar (breaks/BreakLane.tsx), always open (20 Dec: it was a drawer beside the calendar); on a phone a sheet
 * (BreakSheet.tsx), which closes. */
export function BreakDayList({ date, on, onClose }: { date: string; on?: Schemas["VacationDay"]; onClose?: () => void }) {
  const { setBreakEdit, today } = useShell()
  const read = useBreakDay(date)
  const day = read.data
  const v = day ? day.vacation : on // the calendar's word for it till its list is read (25 Dec: "A break day")
  const items = day?.items ?? []
  const done = items.filter((t) => t.ticked).length
  return (
    <>
      <div style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 32 }}>
        <span className="fr-kicker" style={{ color: "var(--fr-break)", flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>
          {v ? `${v.name} · day ${v.day_n} of ${v.days}` : day ? "Not on a break" : "A break day"}
        </span>
        {v && (
          <button className="btn btn-ghost" onClick={() => (onClose?.(), setBreakEdit({ id: v.id }))} style={{ fontSize: 12.5, color: "var(--color-neutral-300)" }}>
            Break settings
          </button>
        )}
        {onClose && (
          <button className="btn btn-icon btn-ghost" onClick={onClose} aria-label="Close" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
            <Icon name="x" />
          </button>
        )}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <H size={24}>{date === today ? `Today, ${dayWords(date)}` : dayWords(date)}</H>
        <span style={{ fontSize: 12.5, color: "var(--color-neutral-400)" }}>
          {!v || !day ? "" : v.mode === "off" ? "Off: nothing to do" : items.length ? `${done} of ${things(items.length)} done · whenever suits, no set times` : date === today ? "Nothing to do today" : "Nothing to do this day"}
          {/* while it's read, or can't be, it says so (23 Dec, the audit: it said "Not on a break") */}
          {!day && !read.isError && "Reading the day’s list…"}
        </span>
        {!day && read.isError && (
          <span role="alert" style={{ fontSize: 12.5, color: "var(--fr-due)" }}>
            The day’s list couldn’t be read. {errorWords(read.error)}{" "}
            <button className="fr-link" onClick={() => read.refetch()}>
              Try again
            </button>
          </span>
        )}
        {v && items.length > 0 && (
          <span className="fr-break-bar" aria-hidden style={{ flex: "none", marginTop: 4 }}>
            <span style={{ width: `${Math.round((done / items.length) * 100)}%` }} />
          </span>
        )}
      </div>
      <div className="fr-scroll-column" style={{ overflowY: "auto", minHeight: 0, flex: 1, display: "flex", flexDirection: "column", gap: 2, paddingBottom: 24 }}>
        {v && items.length > 0 && (
          <span className="fr-kicker" style={{ display: "flex", justifyContent: "space-between", margin: "6px 4px 4px" }}>
            <span>To stay on track</span>
            <span className="tnum">{items.length - done} left</span>
          </span>
        )}
        {items.map((t) => (
          <Row key={t.item_id} date={date} thing={t} />
        ))}
        {v && v.mode !== "off" && (
          <span style={{ fontSize: 12, color: "var(--color-neutral-500)", padding: "12px 4px", textWrap: "pretty" }}>
            {date === today ? "Not done today? It moves to tomorrow, and the rest of the break evens out." : date < today ? "What wasn't ticked off moved on to the days after." : "Any time that day."}
          </span>
        )}
      </div>
    </>
  )
}

function Row({ date, thing }: { date: string; thing: Thing }) {
  const { color } = useLook()
  const tick = useCommand("vacation_tick", { optimistic: tickedNow, label: (o) => o.result.message })
  const status = useStatus().data
  const running = [status?.timer, ...(status?.alongside ?? [])].find((t) => t?.item_id === thing.item_id)
  const elapsed = useElapsed(running)
  const start = useCommand("start", { label: () => `Timing ${thing.title}` })
  const stop = useCommand("stop", { label: () => `${thing.title}: timer stopped` })
  const worked = thing.timed_min + (running ? Math.floor(elapsed / 60) : 0)
  // one start everywhere (now/startWords, 24 Nov): while something else is timed, Switch says it stops that, and
  // Alongside goes beside it
  const starting = startWords(otherTimed(status, thing.item_id), false)
  return (
    <div className="fr-hover" style={{ display: "grid", gridTemplateColumns: "16px 3px minmax(0,1fr)", gap: 9, alignItems: "center", padding: "7px 4px", borderRadius: "var(--radius-md)" }}>
      <Check small done={thing.ticked} onToggle={() => tick({ date, item_id: thing.item_id, ticked: !thing.ticked })} />
      <span style={{ alignSelf: "stretch", borderRadius: 2, background: color(thing.area, thing.preset) }} />
      {/* its buttons beside its name, or under it when the name would have less than 120px (24 Dec, the audit: with a timer
          going, two buttons left it 15px beside the hours in a 720px window) */}
      <span style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "6px 9px", minWidth: 0 }}>
        <span style={{ display: "flex", flexDirection: "column", flex: "1 1 120px", minWidth: 0 }}>
          <span style={{ fontWeight: 500, overflowWrap: "anywhere", ...(thing.ticked ? { textDecoration: "line-through", color: "var(--color-neutral-500)" } : {}) }}>{thing.title}</span>
          <span className="tnum" style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>
            {[thing.area, worked && !running ? `worked ${dur(worked)}` : ""].filter(Boolean).join(" · ") || (thing.ticked ? "done" : "")}
          </span>
        </span>
        {!thing.ticked && !thing.done ? (
          <span style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
            <button
              className="btn btn-secondary tnum"
              aria-label={running ? `Stop timing ${thing.title}` : `${starting.alongside ? "Switch to" : "Time"} ${thing.title}`}
              title={running ? "Stop the timer" : starting.alongside ? starting.hint : "Time it: it shows on the calendar where you worked"}
              onClick={() => (running ? stop({ id: thing.item_id }) : start({ id: thing.item_id, alongside: false }))}
              style={{ height: 26, padding: "0 10px", fontSize: 12, gap: 5, ...(running ? { color: "var(--fr-due)", boxShadow: "inset 0 0 0 1px var(--fr-now)" } : {}) }}
            >
              <Icon name={running ? "stop" : "play"} fill size={11} />
              {running ? hms(elapsed) : starting.label}
            </button>
            {!running && starting.alongside && (
              <button
                className="btn btn-secondary"
                aria-label={`Time ${thing.title} alongside`}
                title={`Times this too: ${otherTimed(status, thing.item_id)} keeps going`}
                onClick={() => start({ id: thing.item_id, alongside: true })}
                style={{ height: 26, padding: "0 10px", fontSize: 12, gap: 5 }}
              >
                <Icon name="plus" size={11} />
                Alongside
              </button>
            )}
          </span>
        ) : null}
      </span>
    </div>
  )
}
