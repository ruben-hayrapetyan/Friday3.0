// Other ways (personal's options): on demand, two more ways to plan the same work, each a card with
// how it differs, its hours and sittings, anything late, and the next seven days at a glance. Preview lays one over
// the calendar, dashed; Pick makes it your plan, and Friday learns from the pick. Each takes about half a minute to
// plan, so each card shows as it comes, with its progress, and the window can close meanwhile (./finding.ts).

import { useEffect, useState } from "react"
import { useLocation, useNavigate } from "react-router"
import { useQueryClient } from "@tanstack/react-query"
import type { Schemas } from "@/api/client"
import { setGhosts } from "@/api/events"
import { Icon } from "@/components/fr/controls"
import { useToast } from "@/components/Toasts"
import { useDialogKeys } from "@/dialogs/Dialogs"
import { useCommand } from "@/hooks/useCommand"
import { addDays, toMin } from "@/lib/time"
import { clock, weekday } from "@/lib/format"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { finding, heading, type Slot, slots, stale, useFinding } from "./finding"

type Way = Schemas["OtherWay"]

export function OtherWaysDialog({ onClose }: { onClose: () => void }) {
  const f = useFinding()
  const now = useTicking(f?.state === "planning")
  const { today, setWay, setDialog, place, setPlace } = useShell()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const toast = useToast()
  const pick = usePick(onClose)
  const box = useDialogKeys(onClose)
  const plan = () =>
    void finding.start((done) =>
      toast({ message: done.ways.length ? `${done.ways.length === 1 ? "Another way" : "Two other ways"} to plan your week ${done.ways.length === 1 ? "is" : "are"} ready` : "No other way would change much", action: done.ways.length ? { label: "See them", run: () => setDialog("ways") } : undefined }),
    )
  useEffect(() => {
    finding.open(true)
    return () => void finding.open(false)
  }, [])
  const none = f === null // forgotten too: a pick Friday took with this open again
  useEffect(() => {
    // Ways found in the last few minutes are shown again (Back to the options), not planned again.
    if (stale(finding.get(), Date.now())) plan()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [none])
  const from = stripFrom(f?.ways ?? [], today)
  const said = heading(f, now)
  const planning = !f || f.state === "planning"
  return (
    <div className="fr-scrim" style={{ alignItems: "flex-start", padding: "56px 24px 24px" }}>
      <div onClick={onClose} style={{ position: "absolute", inset: 0 }} />
      <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Other ways" className="fr-float fr-dialog" style={{ width: "min(900px, 100%)", outline: "none" }}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
            <span className="fr-h" style={{ fontSize: 26, lineHeight: 1.05 }}>
              Other ways
            </span>
            <span role="status" style={{ color: f?.state === "failed" ? "var(--fr-due)" : "var(--color-neutral-400)" }}>
              {said.line}
            </span>
            {said.note && <span style={{ color: "var(--color-neutral-400)", fontSize: 13 }}>{said.note}</span>}
          </div>
          {planning ? (
            <button className="btn btn-secondary" onClick={() => finding.stop()} title="Stop planning; the ways found so far stay">
              Stop
            </button>
          ) : (
            <button className="btn btn-secondary" onClick={plan} title="Plan two other ways afresh">
              <Icon name="arrow-clockwise" />
              Plan again
            </button>
          )}
          <button className="btn btn-icon btn-ghost" onClick={onClose} aria-label="Close" style={{ width: 28, height: 28 }}>
            <Icon name="x" />
          </button>
        </div>
        {/* side by side while each has room for its buttons, else one under another (24 Dec, the audit: on a phone they lay
            over each other) */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(260px, 100%), 1fr))", gap: 12 }}>
          {(f ? slots(f, now) : [{ line: "Planning way 1… 0s", share: null }, { line: "Next", share: null }]).map((slot, i) =>
            slot.way ? (
              <WayCard
                key={slot.way.seed}
                way={slot.way}
                n={i + 1}
                from={from}
                onPreview={() => {
                  setWay(slot.way!) // the grid draws it for as long as it's set (Grid.tsx)
                  if (place.view === "month") setPlace({ view: 7, first: null }) // the month draws no preview
                  if (pathname !== "/") navigate("/") // and only the Plan does (24 Dec, the audit: from another page nothing showed)
                  onClose()
                }}
                onPick={() => pick(slot.way!)}
              />
            ) : f && f.state !== "planning" && !f.ways.length ? null : (
              <Planning key={`slot${i}`} n={i + 1} slot={slot} />
            ),
          )}
        </div>
      </div>
    </div>
  )
}

/** A way still being planned: what it's doing, and a bar against how long the last way took (moving stripes when
 * Friday can't say yet). Its place is the card's, so the card that comes takes it without the dialog jumping. */
function Planning({ n, slot }: { n: number; slot: Slot }) {
  return (
    <div className="fr-well" data-testid="way-planning" style={{ display: "flex", flexDirection: "column", gap: 10, padding: 14, borderRadius: "var(--radius-lg)", minHeight: 214 }}>
      <span className="fr-eyebrow">Way {n}</span>
      <span className="tnum" style={{ color: "var(--color-neutral-400)" }}>
        {slot.line}
      </span>
      {slot.line !== "Next" && slot.line !== "Not planned" && (
        <div role="progressbar" aria-label={`Way ${n}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={slot.share === null ? undefined : Math.round(slot.share * 100)} style={{ height: 6, borderRadius: 3, overflow: "hidden", background: "color-mix(in srgb, var(--color-text) 8%, transparent)" }}>
          <div className={slot.share === null ? "fr-progress" : undefined} style={{ height: "100%", width: slot.share === null ? "40%" : `${Math.round(slot.share * 100)}%`, background: "var(--color-accent-300)", borderRadius: 3, transition: "width 0.25s linear" }} />
        </div>
      )}
    </div>
  )
}

/** Now, every quarter second while `on`: the seconds counting and the bar filling. */
function useTicking(on: boolean): number {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    if (!on) return
    const timer = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(timer)
  }, [on])
  return on ? now : Date.now()
}

function usePick(after: () => void) {
  const { setWay } = useShell()
  const client = useQueryClient()
  const run = useCommand("other_way_pick", { label: (o) => o.result.message })
  return async (w: Way) => {
    // shown the moment it's picked, until the plan it makes arrives (18 Dec, the audit for "every action instant": it
    // showed only once Friday answered); refused, it goes, and the toast says why
    setGhosts(client, w.blocks)
    setWay(null)
    after()
    const out = await run({ weights: w.weights, seed: w.seed, rule_totals: w.rule_totals })
    if (out) finding.clear()
    else setGhosts(client, [])
  }
}

function WayCard({ way, n, from, onPreview, onPick }: { way: Way; n: number; from: number; onPreview: () => void; onPick: () => void }) {
  const late = Object.entries(way.late)
  return (
    <div className="fr-well" style={{ display: "flex", flexDirection: "column", gap: 10, padding: 14, borderRadius: "var(--radius-lg)" }}>
      <span className="fr-eyebrow">Way {n}</span>
      <span style={{ textWrap: "pretty", minHeight: 38 }}>{way.summary}</span>
      <div className="tnum" style={{ display: "flex", gap: 6, flexWrap: "wrap", fontSize: 12 }}>
        <span className="fr-tag">{way.hours} h</span>
        <span className="fr-tag">{way.sessions} sitting{way.sessions === 1 ? "" : "s"}</span>
        {late.length ? <span className="fr-tag due">{late.length} late</span> : <span className="fr-tag">nothing late</span>}
      </div>
      <WeekStrip blocks={way.blocks} from={from} />
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        <button className="btn btn-secondary" onClick={onPreview}>
          <Icon name="eye" />
          Preview
        </button>
        <button className="btn btn-primary" onClick={onPick}>
          <Icon name="check" />
          Pick this
        </button>
      </div>
    </div>
  )
}

const week = (today: string) => Array.from({ length: 7 }, (_, i) => addDays(today, i))

/** The minute of the day the cards' little weeks start at: 8am, or the hour of the earliest work any of the ways has
 * in them, the same on every card so they compare (23 Dec, the audit: work at 6am was drawn at 8, over what was there). */
export function stripFrom(ways: Pick<Way, "blocks">[], today: string): number {
  const days = new Set(week(today))
  const starts = ways.flatMap((w) => w.blocks).filter((b) => days.has(b.start.slice(0, 10)))
  return Math.min(8 * 60, ...starts.map((b) => Math.floor((toMin(b.start) - toMin(b.start.slice(0, 10))) / 60) * 60))
}

/** The next seven days, `from` to midnight: each block a bar in its tag's color, one past midnight cut at the foot. */
function WeekStrip({ blocks, from }: { blocks: Schemas["BlockOut"][]; from: number }) {
  const { today } = useShell()
  const { color } = useLook()
  const span = 24 * 60 - from
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0,1fr))", gap: 3 }} aria-label="The next seven days">
      {week(today).map((d) => (
        <div key={d} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          <span className="fr-eyebrow" style={{ fontSize: 11.5, letterSpacing: "0.06em", textAlign: "center" }}>
            {weekday(d).slice(0, 2)}
          </span>
          <div style={{ position: "relative", height: 70, borderRadius: 3, background: "color-mix(in srgb, var(--color-text) 5%, transparent)" }}>
            {blocks
              .filter((b) => b.start.startsWith(d))
              .map((b) => {
                const top = toMin(b.start) - toMin(d) - from
                const len = Math.min(toMin(b.end) - toMin(b.start), span - top)
                return (
                  <span
                    key={b.key}
                    title={`${b.title} ${clock(b.start)}–${clock(b.end)}`}
                    style={{ position: "absolute", left: 2, right: 2, top: `${(top / span) * 100}%`, height: `${Math.max(2, (len / span) * 100)}%`, borderRadius: 2, background: color(b.area, b.preset) }}
                  />
                )
              })}
          </div>
        </div>
      ))}
    </div>
  )
}

/** While a way is laid over the calendar: what it is, Pick this, or back to the options. */
export function WayBanner() {
  const { way, setWay, setDialog } = useShell()
  const pick = usePick(() => undefined)
  if (!way) return null
  const back = () => setWay(null)
  return (
    // centered by its margins, so it may be as wide as the window: from the middle on it had half of it, and cut the end
    // off how the way differs, which is what it costs (24 Dec, the audit)
    <div className="fr-float" role="status" style={{ position: "absolute", top: 66, left: 0, right: 0, marginInline: "auto", width: "fit-content", maxWidth: "calc(100% - 24px)", zIndex: 8, display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center", padding: "8px 12px" }}>
      <span className="fr-eyebrow">Previewing</span>
      <span style={{ maxWidth: 420, minWidth: 0 }}>{way.summary}</span>
      <button className="btn btn-primary" onClick={() => pick(way)} style={{ whiteSpace: "nowrap" }}>
        Pick this
      </button>
      <button className="btn btn-secondary" onClick={() => (back(), setDialog("ways"))} style={{ whiteSpace: "nowrap" }}>
        Back to the options
      </button>
      <button className="btn btn-icon btn-ghost" onClick={back} aria-label="Stop previewing" style={{ width: 26, height: 26 }}>
        <Icon name="x" />
      </button>
    </div>
  )
}
