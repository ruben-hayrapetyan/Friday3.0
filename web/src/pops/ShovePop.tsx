// Shove (v22): take time back. Quick picks, "for N hours", from one time to another on any day this week, or a slice
// of tomorrow. When clearing it would make work late, the must-dos are listed and you choose. The choice you press
// sinks and turns while Friday works; then the panel says what was cleared, and the time glows on the calendar. In What
// if it asks the same, of the week being tried, and what you choose is what's tried (24 Dec, the user's answer).

import { useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react"
import { useLocation, useNavigate } from "react-router"
import { errorWords, queryBody, type Schemas } from "@/api/client"
import { Icon, Menu } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { runCommand, undoAll } from "@/hooks/useCommand"
import { undoes } from "@/hooks/useKeys"
import { useClock } from "@/hooks/useClock"
import { useOpenedFocus } from "@/hooks/useOpenedFocus"
import { useStillOpen } from "@/hooks/useStillOpen"
import { clockTime, weekday } from "@/lib/format"
import { dayStartMin, minutesOf } from "@/lib/dayStart"
import { addDays, fromMin, toMin } from "@/lib/time"
import { type ShoveAsk, useShell } from "@/shell/ShellContext"
import { markShoved } from "./shoved"
import { TimeInput } from "@/components/fr/TimeInput"
import { useWhatIf, whatIf } from "@/whatif/store"

type Decision = "ask" | "shove_anyway" | "keep_must_dos"

interface Done {
  message: string
  day: string | null
  created: number[]
  commandId: number | null
}

const CLOSE_AFTER_MS = 4000

/** A stretch from one time to another on a planning day, as the command takes it, or what's wrong with it. The day runs
 * to its next start (4am): a start before that is on the calendar's next date, tonight's; an end by then runs into that
 * night (23 Dec, the audit: at 11:10pm the panel opened on "The end comes after the start", and after midnight on "That
 * day has ended"). The command counts "+Nd" from the calendar's date, which after midnight is a day on (8 Nov, the
 * audit: at 1am "Tomorrow" cleared the day after). */
export function stretchOf(day: string, from: string, until: string, now: number): { range: string } | { wrong: string } {
  if (!from || !until) return { wrong: "Give both times" }
  const [start, end] = [minutesOf(from), minutesOf(until)]
  const late = start < dayStartMin() // tonight, past midnight
  const intoNight = end < start && end <= dayStartMin() && !late
  if (end <= start && !intoNight) return { wrong: "The end comes after the start" }
  const on = late ? addDays(day, 1) : day
  const calendarToday = fromMin(now).slice(0, 10)
  const ahead = Math.round((Date.parse(on) - Date.parse(calendarToday)) / 86_400_000)
  if (toMin(`${on}T${until}`) + (intoNight ? 1440 : 0) <= now || ahead < 0) return { wrong: "That time has passed" }
  return { range: `${from}-${until} +${ahead}d` }
}

/** A stretch of the day on your clock: "8am–12pm", "08:00–12:00". */
const stretch = (from: string, to: string) => `${clockTime(from)}–${clockTime(to)}`

export function ShovePop() {
  const { today, setPop, shoveAsk, setShoveAsk } = useShell()
  const client = useQueryClient()
  const toast = useToast()
  const now = useClock()
  const [hours, setHours] = useState(1)
  const [mustDo, setMustDo] = useState(shoveAsk) // the question it was closed before being asked, "Choose" in its toast
  const stillOpen = useStillOpen()
  const box = useRef<HTMLDivElement>(null)
  useOpenedFocus(box, "shove", "panel")
  const [busy, setBusy] = useState<string | null>(null) // the choice being shoved
  const [done, setDone] = useState<Done | null>(null)
  // asked now, here or in the panel opened again meanwhile (24 Dec, the audit: Choose did nothing in that one, and the
  // question came up the next time Shove was opened): not again the next time
  useEffect(() => {
    if (!shoveAsk) return
    setMustDo(shoveAsk)
    setDone(null)
    setShoveAsk(null)
  }, [shoveAsk, setShoveAsk])
  const close = useCallback(() => setPop(null), [setPop]) // steady, so the clock's ticks don't restart its timer
  const nowClock = fromMin(now).slice(11, 16)
  // Any stretch of any day this week: from the next quarter hour for an hour, unless you say otherwise.
  const [from, setFrom] = useState(() => fromMin(Math.ceil(now / 15) * 15).slice(11, 16))
  const [until, setUntil] = useState(() => fromMin(Math.ceil(now / 15) * 15 + 60).slice(11, 16))
  const [on, setOn] = useState(0) // days from today
  const days = Array.from({ length: 7 }, (_, n) => {
    const d = addDays(today, n)
    return { value: String(n), label: n === 0 ? "Today" : n === 1 ? "Tomorrow" : `${weekday(d)} ${Number(d.slice(8, 10))}` }
  })
  const chosen = stretchOf(addDays(today, on), from, until, now)
  const wrong = "wrong" in chosen ? chosen.wrong : null
  useWhatIf()
  const trying = whatIf.stages("shove")
  // asked while trying and What if left since, or the other way round: it was about another week
  const question = mustDo && !!mustDo.trying === trying ? mustDo : null
  /** Closed before Friday had answered: a toast asks to choose, and Choose opens the question. */
  const askLater = (message: string, ask: ShoveAsk) => toast({ message, action: { label: "Choose", run: () => (setShoveAsk(ask), setPop("shove")) } })
  // In What if it's one more change being tried, drawn on the calendar and listed in its panel (24 Dec, the audit: this
  // one said "Nothing cleared", and pressed again it was tried twice), once what it would make late is answered.
  const tryIt = async (key: string, range: string, decision: Decision) => {
    if (decision !== "shove_anyway") {
      setBusy(key)
      const out = await queryBody("whatif_shove", { changes: whatIf.get().changes, range, decision: decision === "ask" ? "ask" : "keep_must_dos" }).catch((error) => void toast({ message: errorWords(error), tone: "error" }))
      setBusy(null)
      if (!out || !whatIf.stages("shove")) return // What if left meanwhile: nothing is tried, nor made
      const list = out.must_do ?? []
      if (decision === "ask" && list.length) {
        const ask = { range, list, trying: true }
        return stillOpen() ? setMustDo(ask) : askLater(`Clearing that would make these later: ${list.map((m) => `${m.title} (+${m.extra_late_hours} h)`).join(", ")}`, ask)
      }
      if (out.nothing) {
        setMustDo(null)
        return stillOpen() ? setDone({ message: out.nothing, day: null, created: [], commandId: null }) : toast({ message: out.nothing })
      }
    }
    await runCommand(client, toast, "shove", { range, decision }, { quiet: true }) // staged
    if (stillOpen()) setPop(null)
  }
  const shove = async (key: string, range: string, decision: Decision = "ask") => {
    if (busy) return
    if (whatIf.stages("shove")) return tryIt(key, range, decision)
    setBusy(key)
    const out = await runCommand(client, toast, "shove", { range, decision }, { label: (o) => o.result.message ?? "Shoved", quiet: true })
    setBusy(null)
    if (!out) return
    const list = out.result.must_do ?? []
    const created = out.result.created ?? []
    const message = out.result.message ?? "Shoved"
    // Asked, it's still yours to choose; must-dos kept, there's nothing left to ask, whatever was cleared (23 Dec, the
    // audit: kept must-dos that filled the time were asked about again, as if the button had done nothing).
    const ask = decision === "ask" && !created.length && list.length ? { range, list } : null
    markShoved(created)
    // Closed before Friday had answered: a toast says it (23 Dec, the audit: neither what was cleared nor what it needed
    // to know was ever seen).
    if (!stillOpen()) {
      if (ask) return askLater(message, ask)
      const undo = { label: "Undo", run: () => void undoAll(client, toast, [out.command_id as number]) }
      return toast({ message, action: created.length && out.command_id !== null ? undo : undefined })
    }
    setMustDo(ask)
    if (!ask) setDone({ message, day: out.result.day ?? null, created, commandId: out.command_id })
  }
  const tomorrow = addDays(today, 1)
  const day = weekday(tomorrow).toLowerCase()
  const quick = [
    { label: "Next hour", sub: `${clockTime(nowClock)}–${clockTime(fromMin(now + 60))}`, range: "1h" },
    { label: "Rest of today", sub: `from ${clockTime(nowClock)}`, range: "rest" },
    ...(nowClock < "19:00" ? [{ label: "Tonight", sub: stretch("19:00", "23:00"), range: "19:00-23:00" }] : []),
  ]
  const tmr = [
    { label: "Morning", sub: stretch("08:00", "12:00"), range: `08:00-12:00 ${day}` },
    { label: "Afternoon", sub: stretch("12:00", "17:00"), range: `12:00-17:00 ${day}` },
    { label: "Evening", sub: stretch("17:00", "22:00"), range: `17:00-22:00 ${day}` },
    { label: "All day", sub: "The whole day", range: `day ${day}` },
  ]
  const working = (key: string, idle: ReactNode) => (busy === key ? <Working /> : idle)
  return (
    <div ref={box} tabIndex={-1} role="group" aria-label="Shove" className="fr-float fr-scroll-column" style={{ outline: "none", position: "absolute", right: 12, top: 56, width: "min(340px, calc(100vw - 24px))", maxHeight: "calc(100% - 72px)", overflowY: "auto", zIndex: 10, padding: 12, display: "flex", flexDirection: "column", gap: 2 }}>
      {done ? (
        done.created.length ? <Shoved done={done} onClose={close} /> : <NothingCleared message={done.message} onBack={() => setDone(null)} />
      ) : (
        <>
          <div style={{ fontWeight: 500, padding: "2px 6px" }}>Shove: take time back</div>
          <div style={{ fontSize: 12, color: "var(--color-neutral-400)", padding: "0 6px 6px" }}>Friday moves work out of it, or tells you what would go late.</div>
          {question ? (
            <MustDos list={question.list} busy={busy} onDecide={(d) => shove(d, question.range, d)} onCancel={() => setMustDo(null)} />
          ) : (
            <>
              <div style={{ fontSize: 11, color: "var(--color-neutral-500)", padding: "2px 6px" }}>Quick</div>
              {quick.map((o) => (
                <button key={o.label} className="fr-plain fr-hover-accent fr-press" disabled={!!busy} onClick={() => shove(o.label, o.range)} style={{ display: "flex", justifyContent: "space-between", padding: "8px 6px", borderRadius: "var(--radius-md)", ...pressed(busy === o.label) }}>
                  <span>{o.label}</span>
                  <span className="tnum" style={{ color: "var(--color-neutral-500)" }}>
                    {working(o.label, o.sub)}
                  </span>
                </button>
              ))}
              <div className="fr-row" style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 6, padding: "10px 6px 4px" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span style={{ width: 64, fontSize: 12, color: "var(--color-neutral-400)" }}>For</span>
                  <button className="btn btn-icon btn-secondary" onClick={() => setHours(Math.max(0.5, hours - 0.5))} aria-label="Less" style={{ width: 26, height: 26 }}>
                    <Icon name="minus" />
                  </button>
                  <span className="tnum" style={{ width: 48, flex: "none", whiteSpace: "nowrap", textAlign: "center" }}>
                    {hours} h
                  </span>
                  <button className="btn btn-icon btn-secondary" onClick={() => setHours(Math.min(12, hours + 0.5))} aria-label="More" style={{ width: 26, height: 26 }}>
                    <Icon name="plus" />
                  </button>
                  <div style={{ flex: 1 }} />
                  <button className="btn btn-secondary fr-press" disabled={!!busy} onClick={() => shove("for", `${Math.round(hours * 60)}m`)} style={{ padding: "4px 10px", ...pressed(busy === "for") }}>
                    {working("for", "Shove")}
                  </button>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>From</span>
                    <TimeInput step={900} value={from} onChange={setFrom} label="From" style={{ flex: 1, minWidth: 0, padding: "4px 6px", minHeight: 0 }} />
                    <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>to</span>
                    <TimeInput step={900} value={until} onChange={setUntil} label="To" expect={{ after: from }} style={{ flex: 1, minWidth: 0, padding: "4px 6px", minHeight: 0 }} />
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <Menu options={days} value={String(on)} onPick={(v) => setOn(Number(v))} label="Which day" />
                    <div style={{ flex: 1 }} />
                    <button className="btn btn-secondary fr-press" disabled={!!wrong || !!busy} title={wrong ?? undefined} onClick={() => "range" in chosen && shove("range", chosen.range)} style={{ padding: "4px 10px", ...pressed(busy === "range") }}>
                      {working("range", "Shove")}
                    </button>
                  </div>
                  {wrong && <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>{wrong}</span>}
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
                    Tomorrow, {weekday(tomorrow)} {Number(tomorrow.slice(8, 10))}
                  </span>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0,1fr))", gap: 4 }}>
                    {tmr.map((o) => (
                      <button key={o.label} className="fr-plain fr-hover-accent fr-well fr-press" disabled={!!busy} title={o.sub} onClick={() => shove(o.label, o.range)} style={{ padding: "6px 4px", fontSize: 12, textAlign: "center", display: "flex", justifyContent: "center", ...pressed(busy === o.label) }}>
                        {working(o.label, o.label)}
                      </button>
                    ))}
                  </div>
                </div>
                <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>Fixed events stay. Nothing goes late without asking you first.</span>
              </div>
            </>
          )}
        </>
      )}
    </div>
  )
}

/** The choice being shoved stays lit, as a button held down; the others wait. */
function pressed(on: boolean) {
  return on ? { background: "color-mix(in srgb, var(--color-accent) 22%, transparent)", color: "var(--color-accent-200)", opacity: 1 } : {}
}

function Working() {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "var(--color-accent-200)" }}>
      <span className="fr-spinner" />
      Shoving…
    </span>
  )
}

/** Nothing to clear, its must-dos kept: why, and back to choose another time. */
function NothingCleared({ message, onBack }: { message: string; onBack: () => void }) {
  return (
    <div role="status" style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6, padding: "14px 6px 6px", textAlign: "center" }}>
      <span style={{ fontWeight: 500, fontSize: 15 }}>Nothing cleared</span>
      <span style={{ fontSize: 13, color: "var(--color-neutral-300)", textWrap: "pretty" }}>{message}</span>
      <button className="btn btn-secondary fr-press" onClick={onBack} style={{ padding: "4px 10px", marginTop: 6 }}>
        Back
      </button>
    </div>
  )
}

/** What was cleared, with a check: it goes on its own after a few seconds, unless the pointer is resting on it. */
function Shoved({ done, onClose }: { done: Done; onClose: () => void }) {
  const { place, setPlace } = useShell()
  const client = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [resting, setResting] = useState(false)
  useEffect(() => {
    if (resting) return
    const timer = setTimeout(onClose, CLOSE_AFTER_MS)
    return () => clearTimeout(timer)
  }, [resting, onClose])
  const show = () => {
    if (done.day) setPlace({ view: place.view === "month" ? 1 : place.view, first: done.day })
    if (pathname !== "/") navigate("/")
    markShoved(done.created) // glow again, now that it's in view
    onClose()
  }
  const undo = async () => {
    if (done.commandId !== null) await undoAll(client, toast, [done.commandId])
    onClose()
  }
  return (
    <div role="status" onPointerEnter={() => setResting(true)} onPointerLeave={() => setResting(false)} style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6, padding: "14px 6px 6px", textAlign: "center" }}>
      <span className="fr-shoved-check" style={{ width: 40, height: 40, borderRadius: "50%", display: "grid", placeItems: "center", background: "color-mix(in srgb, var(--color-accent) 20%, transparent)", color: "var(--color-accent-200)" }}>
        <Icon name="check" size={22} />
      </span>
      <span style={{ fontWeight: 500, fontSize: 15 }}>Shoved</span>
      <span style={{ fontSize: 13, color: "var(--color-neutral-300)", textWrap: "pretty" }}>{done.message}</span>
      <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>It’s yours now, striped on the calendar. {undoes(client)}.</span>
      <div style={{ display: "flex", gap: 6, marginTop: 6 }}>
        <button className="btn btn-secondary fr-press" onClick={show} style={{ padding: "4px 10px" }}>
          Show me
        </button>
        <button className="btn btn-ghost fr-press" onClick={undo} style={{ padding: "4px 10px" }}>
          Undo
        </button>
      </div>
    </div>
  )
}

function MustDos({ list, busy, onDecide, onCancel }: { list: Schemas["MustDo"][]; busy: string | null; onDecide: (d: Decision) => void; onCancel: () => void }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: "4px 6px" }}>
      <span>This time holds work that would then be late:</span>
      {list.map((m) => (
        <div key={m.item_id} className="fr-row" style={{ display: "flex", justifyContent: "space-between", gap: 10, padding: "8px 0" }}>
          <span style={{ fontWeight: 500 }}>{m.title}</span>
          <span className="tnum" style={{ fontSize: 12, color: "var(--fr-warn)" }}>
            +{m.extra_late_hours} h late
          </span>
        </div>
      ))}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <button className="btn btn-primary fr-press" disabled={!!busy} onClick={() => onDecide("keep_must_dos")}>
          {busy === "keep_must_dos" ? <Working /> : "Keep must-dos"}
        </button>
        <button className="btn btn-secondary fr-press" disabled={!!busy} onClick={() => onDecide("shove_anyway")}>
          {busy === "shove_anyway" ? <Working /> : "Shove anyway"}
        </button>
        <button className="btn btn-ghost" disabled={!!busy} onClick={onCancel}>
          Back
        </button>
      </div>
    </div>
  )
}
