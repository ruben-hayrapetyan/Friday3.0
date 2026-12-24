// The selected block (v22): what it is, when, why Friday put it there, its due and what's left, and what you can do
// with it: start, finish, pin or unpin, unlock, skip one occurrence, delete (Delete or Backspace too). The timer's
// buttons are personal's: large, on top, Start or Pause, and Done; Resume once some of it is done,
// with how much, and that day's timed sittings below. A selected event shows its calendar, color and notes, with
// Edit to open it in the drawer.

import { type Query, type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react"
import { useLocation } from "react-router"
import type { Block, Item, Schemas } from "@/api/client"
import { EstimateNudge } from "@/components/EstimateNudge"
import { TimeInput } from "@/components/fr/TimeInput"
import { Icon, Menu } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { underWay, useRunningMin } from "@/hooks/useRunning"
import { placeEvent } from "@/hooks/useDrop"
import { useOpenedFocus } from "@/hooks/useOpenedFocus"
import { useStillOpen } from "@/hooks/useStillOpen"
import { useItem, useItems, useSettings, useStatus, useWhy } from "@/hooks/queries"
import { whose } from "@/lib/aiName"
import { spanOn } from "@/lib/ampm"
import { likelyTask, openAt, ranked, wholeDay } from "@/lib/holds"
import { clock, dur, sittings, startWhen, when } from "@/lib/format"
import { replanning, useWantedPlan } from "@/lib/replan"
import { addDays, nearestAt } from "@/lib/time"
import { fridays } from "@/lib/whatsLeft"
import { progress } from "@/todo/groups"
import { eventPaint, PIGMENTS, pigment, UNMARKED } from "@/lib/pigments"
import { useAi } from "@/settings/AiConnect"
import { useLook } from "@/theme/LookProvider"
import { draftOf, useSeriesPattern } from "@/shell/EventPane"
import { repeatChoices } from "@/shell/repeats"
import { useShell } from "@/shell/ShellContext"
import { ProjectName, StepOf, useProjectOf } from "@/projects/StepOf"
import { projectOf, withoutStepProjects } from "@/lib/todo"
import { useWhatIf, whatIf } from "@/whatif/store"
import { asks, CHOOSABLE, type Choice } from "./choice"
import { Elsewhere } from "./Elsewhere"
import { kindOf } from "./Pieces"
import { useSaid } from "./said"
import { cardTime } from "./wholeDay"

const KIND: Record<string, string> = {
  planned: "Planned · Friday decides",
  preferred: "Pinned here · resists moving",
  locked: "Locked · won’t move",
  tentative: "Tentative · could fit here",
  fixed: "Fixed time",
  due: "Due",
  done: "Done",
  timed: "Timed · when you worked on it",
  missed: "Missed · Friday planned it again",
  counted: "Past · counted as done",
  gone: "Past · deleted or skipped",
}
const FIRM: Record<string, string> = { hard: "Hard deadline", soft: "Soft deadline", none: "No deadline" }

/** Whether a block is time gone by: a sitting you timed, or one the server says what became of. */
const isPast = (b: Block) => b.key.startsWith("S") || (b.key.startsWith("T") && !!b.state)
/** What became of it: timed (its own time covered it), missed, counted done, or its to-do since deleted or skipped (24
 * Dec, the audit: a piece you had timed said "Planned · Friday decides", and "Pin here" pinned the work back to it). */
const becameOf = (b: Block) => (b.state === "missed" ? "missed" : b.state === "done" ? "counted" : b.state === "gone" ? "gone" : "timed")

function BigButton({ icon, label, note, onClick, primary, tight, hint }: { icon: string; label: string; note: string; onClick: () => void; primary?: boolean; tight?: boolean; hint?: string }) {
  return (
    <button
      className={`btn ${primary ? "btn-primary" : "btn-secondary"}`}
      onClick={onClick}
      title={hint}
      style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 2, padding: tight ? "9px 8px" : "10px 12px", minHeight: 58, minWidth: 0 }}
    >
      <span style={{ display: "flex", gap: tight ? 5 : 8, alignItems: "center", fontSize: tight ? 13 : 15, whiteSpace: "nowrap" }}>
        <Icon name={icon} size={tight ? 15 : 18} fill={icon === "play"} />
        {label}
      </span>
      <span title={note} style={{ fontSize: 11.5, opacity: 0.75, fontFamily: "var(--fr-body)", maxWidth: "100%", textAlign: "left", lineHeight: 1.25, ...(tight ? {} : { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }) }}>
        {note}
      </span>
    </button>
  )
}

export function BlockPopover() {
  const { selected: b, select, today, setEvent } = useShell()
  const { pathname } = useLocation()
  useEffect(() => {
    if (pathname !== "/") select(null) // another page: the block isn't there to point at ("See on plan" selects on the way in)
  }, [pathname, select])
  const { color, light } = useLook()
  const card = useRef<HTMLElement>(null)
  useOpenedFocus(card, b?.key ?? null, "button")
  const { data: detail, dataUpdatedAt: read } = useItem(b?.item_id ?? null)
  // a step with no due of its own is due when its project is, with its project's deadline (the planner's view of it)
  const project = useProjectOf(detail?.item)?.project
  const isBlock = !!b && b.key.startsWith("T")
  const why = useWhy(isBlock ? b.key : null).data
  const start = useCommand("start", { label: () => `Started ${b?.title}` })
  const done = useCommand("done", { label: () => `${b?.title}: done` })
  const reopen = useCommand("reopen", { label: () => `${b?.title}: open again` })
  const settle = useCommand("settle", { label: (o) => o.result.message })
  const stop = useCommand("stop", { label: (o) => o.result.message ?? "Paused" })
  const tentative = useCommand("edit", { label: (o) => (o.result.item.certainty === "tentative" ? "Might not happen: planned loosely" : "Planned as usual") })
  const status = useStatus().data
  const timing = status?.timer
  const pin = useCommand("pin", { label: () => `Pinned ${b?.title} here` })
  const unpin = useCommand("unpin", { label: () => `${b?.title}: Friday decides again` })
  const skip = useCommand("skip", { label: () => "Skipped this one" })
  const drop = useCommand("drop", { label: () => `Deleted ${b?.title}` })
  const giveBack = useCommand("unshove", { label: () => "That time is for work again" })
  const deleteSeries = useCommand("series_delete", { label: (o) => o.result.message ?? "Deleted" })
  const endHere = useCommand("series_end", { label: (o) => `Repeats ${o.result.description.replace(/^Every/, "every")}` })
  const repeat = useCommand("repeat", { label: (o) => `${b?.title} repeats ${o.result.description.replace(/^Every/, "every")}` })
  const pattern = useSeriesPattern(detail?.item.series_id)
  const [asking, setAsking] = useState(false)
  // From this one on, for a calendar's own repeat Friday can change there: on the calendar too, or only here (6 Dec,
  // the user's choice "Ask each time": classes deleted here stayed on their Google calendar)
  const [where, setWhere] = useState(false)
  const repeats = detail?.item.series_id != null
  const asksWhere = !!detail?.item.calendar_repeat && !!detail?.item.saves_to_calendar
  useEffect(() => (setAsking(false), setWhere(false)), [b?.key])
  useEffect(() => {
    if (!b) return
    const press = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && e.target.closest("input, textarea, select")) return
      // Not before we know if it repeats; time gone by isn't deleted (no Delete button shows for it either); and only on
      // the plan, where Backspace means nothing else.
      const past = isPast(b)
      if ((e.key !== "Delete" && e.key !== "Backspace") || !detail || past || pathname !== "/") return
      e.preventDefault()
      if (repeats) setAsking(true)
      else (drop({ id: b.item_id }), select(null))
    }
    window.addEventListener("keydown", press)
    return () => window.removeEventListener("keydown", press)
  }, [b, detail, repeats, drop, select, pathname])
  // A press anywhere else closes it, and goes on to what was pressed: another block opens in its place, and a second
  // click on this one's time can open the time for typing (Pieces' TimeField).
  const key = b?.key
  useEffect(() => {
    if (!key) return
    const press = (e: PointerEvent) => {
      const target = e.target instanceof Element ? e.target : null
      if (target && (card.current?.contains(target) || target.closest(`[data-block-key="${CSS.escape(key)}"]`))) return
      // ⌘-click on another block picks this one with it (the grid reads what's selected): let go of it after that
      // (12 Nov: let go of here first, the first ⌘-click picked only the block clicked)
      if (target?.closest("[data-block-key]") && (e.metaKey || e.ctrlKey || e.shiftKey)) return
      select(null)
    }
    window.addEventListener("pointerdown", press, true)
    return () => window.removeEventListener("pointerdown", press, true)
  }, [key, select])
  if (!b) return null
  const timedNow = timing?.item_id === b.item_id || !!status?.alongside?.some((t) => t.item_id === b.item_id)
  // Something else is being timed: Start would switch, so it says so, and Alongside keeps it going (2 Nov)
  const other = timing && !timedNow ? (timing.title ?? "what you're timing") : null
  const item = detail?.item
  const close = () => select(null)
  const past = isPast(b) // what happened: nothing to move, pin or delete
  const kind = b.key.startsWith("F") ? "fixed" : b.key.startsWith("D") ? "due" : past ? becameOf(b) : kindOf(b)
  const flexible = kind !== "fixed" && kind !== "due"
  const event = kind === "fixed" ? item : undefined
  // nothing more to plan: open it again, or delete it (24 Dec, the audit: it was offered a pin, which Friday refused)
  const finished = flexible && !past && item?.status === "done"
  const planned = flexible && !past && !finished
  const dot = event ? eventPaint(event, light) : color(b.area ?? item?.area)
  const date = b.start.slice(0, 10)
  const whenText = kind === "due" ? `Due ${when(b.start, today)}` : cardTime(b)
  // What you do in the card leaves it open, showing what changed (12 Nov: "the sidebar shouldn't close ... don't have
  // that be a thing for any sidebar"); what takes the block away, or opens it elsewhere, closes it
  const run = (f: () => void) => () => f()
  const runAndClose = (f: () => void) => () => (f(), close())
  const worked = item?.done_min ?? 0
  const timed = sittings(detail?.progress ?? [], date)
  const startNote = timing?.item_id ? "Pauses what's running" : worked ? `${dur(worked)} done${item?.remaining_min ? ` · ${dur(item.remaining_min)} left` : ""}` : "Times this sitting"
  return (
    <>
      {/* named, but not a dialog: the arrows go on moving its block (hooks/useKeys.ts busy) */}
      <aside ref={card} role="group" aria-label={b.title} className="fr-float fr-block-card fr-scroll-column" style={{ position: "absolute", right: 24, top: 72, width: 340, maxWidth: "calc(100% - 48px)", maxHeight: "calc(100% - 96px)", overflowY: "auto", zIndex: 10, padding: 16, display: "flex", flexDirection: "column", gap: 14 }}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
              <span style={{ width: 6, height: 6, borderRadius: "50%", background: dot, boxShadow: `0 0 calc(8px * var(--g-accent)) ${dot}` }} />
              {event ? [event.calendar ?? "Event", event.area].filter(Boolean).join(", ") : [item?.area, item?.preset].filter(Boolean).join(", ") || "No tag"}
            </div>
            <div className="fr-h" style={{ fontSize: 28, lineHeight: 1.05, overflowWrap: "anywhere" }}>
              {b.title}
            </div>
            <div className="tnum" style={{ color: "var(--color-neutral-300)" }}>
              {whenText}
            </div>
            {!event && <StepOf item={item} />}
          </div>
          <button className="btn btn-icon btn-ghost" onClick={close} aria-label="Close" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
            <Icon name="x" />
          </button>
        </div>
        {/* each with a key of its own: with the same one, a second event opened by the keyboard kept the first's choices on
            top, which changed the first, and one that asks no more stayed drawn (24 Dec, the audit) */}
        {event && event.event_kind !== "shove" && asks(event) && <EventChoice key={`choice${event.id}`} event={event} read={read} />}
        {flexible && item?.status === "done" && (
          // Finished: nothing to start; it says so, and can be opened again.
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ display: "flex", gap: 6, alignItems: "center", color: "var(--color-accent-300)" }}>
              <Icon name="check-circle" size={16} fill />
              Done{worked ? ` · ${dur(worked)} in all` : ""}
            </span>
            <button className="btn btn-ghost" onClick={run(() => reopen({ id: b.item_id }))} style={{ marginLeft: "auto", fontSize: 12 }}>
              Open again
            </button>
          </div>
        )}
        {kind === "missed" && item?.status !== "done" && (
          // Not done in its time, so planned again; if you did it after all, one click counts it.
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <BigButton icon="check" label="I did it" note="Counts it; comes off the new plan" onClick={run(() => settle({ block_key: b.key, status: "done", until: b.end }))} primary />
            <BigButton icon="play" label={worked ? "Resume" : "Start"} note="Times it now" onClick={run(() => start({ id: b.item_id }))} />
          </div>
        )}
        {kind === "counted" && item?.status !== "done" && (
          <button className="fr-link" onClick={run(() => settle({ block_key: b.key, status: "not_done", until: b.end }))} style={{ alignSelf: "flex-start", fontSize: 12 }}>
            Didn’t do it? Plan it again
          </button>
        )}
        {flexible && item?.status !== "done" && kind !== "missed" && kind !== "counted" && kind !== "gone" && (
          // Large and first: what you came to the block for (personal's popover).
          <div style={{ display: "grid", gridTemplateColumns: other ? "1fr 1.3fr 1fr" : "1fr 1fr", gap: 8 }}>
            {timedNow ? (
              <BigButton icon="pause" label="Pause" note="Keeps the time for next time" onClick={run(() => stop({ id: b.item_id }))} />
            ) : (
              <BigButton icon="play" label={other ? "Switch" : worked ? "Resume" : "Start"} note={other ? "Stops what's on" : startNote} hint={other ? `Times this instead: ${other} stops` : undefined} tight={!!other} onClick={run(() => start({ id: b.item_id }))} primary />
            )}
            {other && (
              // Two things at once (2 Nov): this one too, and what you're timing goes on.
              <BigButton icon="plus" label="Alongside" note="Both at once" hint={`Times this too: ${other} keeps going`} tight onClick={run(() => start({ id: b.item_id, alongside: true }))} />
            )}
            <BigButton icon="check" label="Done" note="Ticks it off" tight={!!other} onClick={run(() => (timedNow ? stop({ id: b.item_id, done: true }) : done({ id: b.item_id })))} />
          </div>
        )}
        {!finished && <div style={{ fontSize: 12, color: "var(--color-accent-300)" }}>{KIND[kind]}</div>}
        {why && (
          <div style={{ padding: 12, borderRadius: "var(--radius-md)", background: "color-mix(in srgb, var(--color-accent) 10%, var(--color-bg))", display: "flex", flexDirection: "column", gap: 4 }}>
            <div style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12, color: "var(--color-accent-300)" }}>
              <Icon name="sparkle" />
              Why this time
            </div>
            <div style={{ textWrap: "pretty" }}>{why.sentence}</div>
          </div>
        )}
        {event && <EventFacts key={`facts${event.id}`} event={event} read={read} paint={dot} />}
        {event && event.event_kind !== "shove" && event.left_out && !CHOOSABLE.has(event.left_out) && <HeldFor key={`held${event.id}`} event={event} read={read} />}
        {item && !event && (
          <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "6px 16px", fontSize: 12 }}>
            <span style={{ color: "var(--color-neutral-500)" }}>Due</span>
            <span>{item.due ? when(item.due, today) : project?.due ? `${when(project.due, today)}, with its project` : "—"}</span>
            <span style={{ color: "var(--color-neutral-500)" }}>Deadline</span>
            <span>{FIRM[!item.due && project?.due ? project.firmness : item.firmness] ?? "—"}</span>
            <span style={{ color: "var(--color-neutral-500)" }}>{item.amount === "fixed" && item.duration_min != null ? "Expected" : "Remaining"}</span>
            {item.amount === "fixed" && item.duration_min != null ? (
              <Expected itemId={item.id} />
            ) : (
              <span>{item.remaining_min != null ? `${dur(item.remaining_min)} left${item.duration_min ? ` of ${dur(item.duration_min)}` : ""}` : "—"}</span>
            )}
            <DoneSoFar item={item} paint={dot} />
            {timed && (
              <>
                <span style={{ color: "var(--color-neutral-500)" }}>Timed</span>
                <span className="tnum">{timed}</span>
              </>
            )}
          </div>
        )}
        {/* a sitting's own times; by its key, so another one opened from it doesn't start with this one's (24 Dec, the audit) */}
        {b.key.startsWith("S") && b.item_id != null && <SittingTimes key={b.key} itemId={b.item_id} start={b.start} end={b.end} onDone={close} />}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {event && event.event_kind !== "shove" && (
            <button className="btn btn-secondary" onClick={runAndClose(() => setEvent(draftOf(event)))} title="Open it in the drawer: title, day, times, color, notes">
              <Icon name="pencil-simple" />
              Edit
            </button>
          )}
          {planned && item && (
            <button
              className="btn btn-ghost"
              onClick={run(() => tentative({ id: b.item_id, certainty: item.certainty === "tentative" ? "planned" : "tentative" }))}
              title="Tentative work is planned loosely: Friday doesn't count on it happening"
            >
              <Icon name="cloud" />
              {item.certainty === "tentative" ? "It will happen" : "Might not happen"}
            </button>
          )}
          {planned && kind !== "locked" && (
            <button
              className="btn btn-secondary"
              onClick={run(() => (kind === "preferred" ? unpin({ id: b.item_id }) : pin({ id: b.item_id, start: b.start, end: b.end, kind: "preferred", from_start: b.start, from_end: b.end })))}
            >
              <Icon name="push-pin" />
              {kind === "preferred" ? "Unpin" : "Pin here"}
            </button>
          )}
          {planned && kind === "locked" && (
            <button className="btn btn-secondary" onClick={run(() => pin({ id: b.item_id, start: b.start, end: b.end, kind: "preferred", from_start: b.start, from_end: b.end }))}>
              <Icon name="lock-simple-open" />
              Unlock
            </button>
          )}
          {item?.series_id != null && !event && !finished && !asking && kind !== "gone" && (
            <button className="btn btn-ghost" onClick={runAndClose(() => skip({ id: b.item_id }))}>
              <Icon name="skip-forward" />
              Skip this one
            </button>
          )}
          {asking && where ? (
            <span style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }} role="group" aria-label="Delete it from your calendar too?">
              <span style={{ fontSize: 12, color: "var(--color-neutral-300)" }}>Delete it from {detail?.item.calendar ?? "your calendar"} too?</span>
              <button className="btn btn-ghost" onClick={runAndClose(() => deleteSeries({ id: item?.series_id as number, from_id: b.item_id }))} title="It stays on your calendar; Friday stops showing it">
                Only in Friday
              </button>
              <button className="btn btn-ghost" onClick={runAndClose(() => deleteSeries({ id: item?.series_id as number, from_id: b.item_id, from_calendar: true }))} title={`Deleted from ${detail?.item.calendar ?? "your calendar"} too, from this one on`} style={{ color: "var(--fr-due)" }}>
                On your calendar too
              </button>
            </span>
          ) : asking ? (
            <span style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center" }}>
              <button className="btn btn-ghost" onClick={runAndClose(() => skip({ id: b.item_id }))}>
                Just this one
              </button>
              <button className="btn btn-ghost" onClick={asksWhere ? () => setWhere(true) : runAndClose(() => deleteSeries({ id: item?.series_id as number, from_id: b.item_id }))} style={{ color: "var(--fr-due)" }}>
                From this one on
              </button>
            </span>
          ) : past ? null : event?.event_kind === "shove" ? (
            // Time you shoved, given back to the plan (3 Nov: `unshove` had no button; ⌘Z only took back the last)
            <button className="btn btn-secondary" onClick={runAndClose(() => giveBack({ id: event.id }))} title="Friday may plan work here again" style={{ marginLeft: "auto" }}>
              <Icon name="arrow-counter-clockwise" />
              Give it back
            </button>
          ) : (
            <button className="btn btn-ghost" onClick={repeats ? () => setAsking(true) : runAndClose(() => drop({ id: b.item_id }))} title="Delete (⌫)" style={{ marginLeft: "auto", color: "var(--fr-due)" }}>
              <Icon name="trash" />
              Delete
            </button>
          )}
        </div>
        {planned && <Elsewhere block={b} onMoved={close} />}
        {item?.series_id != null ? (
          <div style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
            <Icon name="repeat" size={13} />
            {/* how it repeats, and what a change here does: one from a calendar changes this time only, as its editor
                says (27 Nov, a user's notes: "Skipping leaves the others as they are" under a birthday, with nothing to
                skip; a yearly birthday read "every Tuesday", fixed in the rule the server keeps: commands/series.py). Skipping is
                said where Skip this one is offered: a repeating task's block */}
            {pattern ? `Repeats ${pattern.replace(/^Every/, "every").replace(/^Yearly/, "yearly").replace(/^Monthly/, "monthly")}` : "Repeats"}
            {item.calendar ? ` in ${item.calendar}: changes here are to this time only.` : event ? "." : ". Skipping leaves the others as they are."}
            {/* a repeating event's stop date, from one of its times (4 Dec, the user's choice) */}
            {event && (
              <button className="fr-link" onClick={runAndClose(() => endHere({ id: item.series_id as number, last_id: b.item_id }))} title="No more of it after this time; the ones before stay" style={{ marginLeft: "auto", fontSize: 12, whiteSpace: "nowrap" }}>
                Make this the last one
              </button>
            )}
          </div>
        ) : (
          // One click to make it repeat, the choices named with its own day, as a calendar app's event card has
          // them (27 Oct); one from your calendar repeats there.
          event &&
          event.event_kind !== "shove" &&
          !event.calendar && (
            <div style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
              <Icon name="repeat" size={13} />
              <Menu options={repeatChoices(b.start)} value="" onPick={(every) => every && (repeat({ id: b.item_id, every }), close())} label="Repeats" />
            </div>
          )
        )}
        {(event || (flexible && !past)) && <span className="fr-kicker">Double-click its time on the calendar to type a new one</span>}
      </aside>
    </>
  )
}

/** How long it's expected to take and what's left, its own timer counting whether it's the one on top or alongside
 * another, second by second as the Now bar does (23 Dec, the audit: the card said "1h left" for as long as it stayed
 * open, and more than the Now bar beside it). */
function Expected({ itemId }: { itemId: number }) {
  return <EstimateNudge itemId={itemId} runningMin={useRunningMin(itemId)} />
}

/** The time put in, the sitting under way counted as the line above it counts it; nothing when there's none. */
function DoneSoFar({ item, paint }: { item: Item; paint: string }) {
  const now = underWay(item, useRunningMin(item.status === "done" ? null : item.id))
  const worked = now.done_min
  if (!worked) return null
  return (
    <>
      <span style={{ color: "var(--color-neutral-500)" }}>Done so far</span>
      <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <span>{dur(worked)}</span>
        {now.duration_min ? (
          <span style={{ height: 4, borderRadius: 2, background: "color-mix(in srgb, var(--color-text) 10%, transparent)", overflow: "hidden" }}>
            <span style={{ display: "block", height: "100%", width: `${fridays(item) ? progress(now).pct : Math.min(100, (worked / now.duration_min) * 100)}%`, background: paint }} />
          </span>
        ) : null}
      </span>
    </>
  )
}

/** A sitting's times as typed, on the dates that leave them where it was: the start on the date that puts it inside
 * the sitting, else the nearest to the old start, and the end after it (23 Dec, the audit: a sitting from 11:30pm to
 * 1am, its start put right to 12:10am, was moved to the night before, a day early). */
export function sittingSpan(start: string, end: string, from: string, to: string): { start: string; end: string } {
  const dates = Array.from({ length: 4 }, (_, i) => addDays(start, i - 1)).filter((d) => d <= end.slice(0, 10))
  const inside = dates.map((d) => `${d}T${from}`).find((at) => start <= at && at < end)
  return spanOn((inside ?? nearestAt(start, from)).slice(0, 10), from, to)
}

/** A timed sitting's times, to put right (28 Oct: "what if i forgot to turn the timer off"): when you really started
 * and stopped, or take it away. The time counted as done, and what Friday learns of how long it takes, follow. */
function SittingTimes({ itemId, start, end, onDone }: { itemId: number; start: string; end: string; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [from, setFrom] = useState(start.slice(11, 16))
  const [to, setTo] = useState(end.slice(11, 16))
  const edit = useCommand("sitting_edit", { label: () => "Sitting changed" })
  const remove = useCommand("sitting_delete", { label: (o) => o.result.message ?? "Sitting removed" })
  const stillOpen = useStillOpen()
  const span = { id: itemId, start, end }
  const then = async (saved: Promise<unknown>) => void ((await saved) && stillOpen() && onDone())
  if (!open)
    return (
      <div style={{ display: "flex", gap: 12, fontSize: 12 }}>
        <button className="fr-link" onClick={() => setOpen(true)}>
          Change when you worked
        </button>
        <button className="fr-link" onClick={() => then(remove(span))} style={{ color: "var(--fr-due)" }}>
          Remove this sitting
        </button>
      </div>
    )
  const typed = sittingSpan(start, end, from, to)
  const save = () => then(edit({ ...span, new_start: typed.start, new_end: typed.end }))
  return (
    // Return in a time saves; on a button it's that button's own press (23 Dec, the audit: on Cancel it saved)
    <div role="group" aria-label="When you worked" onKeyDown={(e) => e.key === "Enter" && !(e.target instanceof HTMLButtonElement) && save()} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>When you really worked on it (a timer left running counts only this):</span>
      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
        <TimeInput value={from} onChange={(t) => t && setFrom(t)} label="Started" expect={{ near: from }} style={{ width: 96, padding: "4px 8px", minHeight: 0, fontSize: 13 }} />
        <span style={{ color: "var(--color-neutral-500)" }}>–</span>
        <TimeInput value={to} onChange={(t) => t && setTo(t)} label="Stopped" expect={{ after: from }} style={{ width: 96, padding: "4px 8px", minHeight: 0, fontSize: 13 }} />
        <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
          {dur(Math.max(0, (Date.parse(`${typed.end}:00Z`) - Date.parse(`${typed.start}:00Z`)) / 60000))}
        </span>
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn btn-primary fr-press" onClick={save} style={{ fontSize: 12 }}>
          <Icon name="check" />
          Save
        </button>
        <button className="btn btn-ghost" onClick={() => setOpen(false)} style={{ fontSize: 12 }}>
          Cancel
        </button>
      </div>
    </div>
  )
}

/** One of an event's two choices (12 Nov: the buttons were "very poorly formatted": a label running off the edge,
 * the two of different heights, the chosen one only outlined): a radio card like "How new to-dos arrive", the same
 * height as its neighbor, its words from the top left, the chosen one filled with its dot. */
function ChoiceCard({ label, note, on, onClick }: { label: string; note: string; on: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={on}
      onClick={onClick}
      className="fr-plain"
      style={{
        display: "grid",
        gridTemplateColumns: "14px minmax(0, 1fr)",
        alignContent: "start",
        columnGap: 8,
        rowGap: 3,
        minWidth: 0,
        padding: "10px 11px",
        textAlign: "left",
        borderRadius: "var(--radius-md)",
        background: on ? "color-mix(in srgb, var(--color-accent) 14%, var(--color-surface))" : "var(--color-surface)",
        boxShadow: on ? "inset 0 0 0 1.5px var(--color-accent)" : "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 10%, transparent)",
      }}
    >
      <span aria-hidden="true" style={{ width: 14, height: 14, marginTop: 2, borderRadius: "50%", boxSizing: "border-box", border: on ? "4px solid var(--color-accent)" : "1.5px solid color-mix(in srgb, var(--color-text) 35%, transparent)" }} />
      <span style={{ fontWeight: 500, fontSize: 13.5, lineHeight: 1.3, whiteSpace: "nowrap" }}>{label}</span>
      <span className="fr-kicker" style={{ gridColumn: 2, lineHeight: 1.35, textWrap: "pretty" }}>
        {note}
      </span>
    </button>
  )
}

/** What the plan did with the task an event holds, as the plan has it (23 Nov, a test user's screenshot: "Planned
 * here first" while the plan had it the next afternoon and called it late): its time here, or where it is instead. */
export function heldSaid(held: { title?: string; due_before?: boolean; loose?: boolean; here?: [string, string]; elsewhere?: string | null; waits?: string }, open: boolean, today: string): string {
  // due before the event starts, said first, whatever the plan did (24 Nov, the user's LING 1100: wording theirs)
  const placed = placement(held, open, today)
  return held.due_before && held.title ? `This event starts after ${held.title} is due. ${placed}` : placed
}

function placement(held: { loose?: boolean; here?: [string, string]; elsewhere?: string | null; waits?: string }, open: boolean, today: string): string {
  if (held.loose) return "Planned here when it can: you let it move when holding it made work late. Yes again holds it."
  const rest = open ? "any work can have the rest." : "other work keeps off the rest."
  if (held.here) return `Planned here, ${clock(held.here[0])}–${clock(held.here[1])}; ${rest}`
  // what it waits for, when that isn't done by the event (1 Dec, a tester's LING 1100: Final Presentations waits for
  // Rubric, which took the class's time, and the panel didn't say why)
  const why = held.waits ? `Not planned here: it waits for ${held.waits}, not done by then.` : null
  if (held.elsewhere) return `${why ?? "Not planned here:"} Friday has it ${startWhen(held.elsewhere, today)}.`
  if (held.elsewhere === null) return why ? `${why} It isn't planned anywhere yet.` : "Not planned here, and not planned anywhere yet."
  // Before the plan has answered (a pick just made) the rule, not a result: "Planned here first" claimed a placement
  // nothing had made yet (24 Nov, the agreement check)
  return open ? "Friday tries it here first; any work can have the rest." : "Friday tries it here first; other work keeps off it."
}

/** The task an event's time is for (planner/holds.py), or nothing, as for any event: planned there, other work keeping
 * off it. When a task's title is clearly in the event's, Friday asks about that one; any other is a search away.
 * `only` "work": under Work through it, where a to-do is optional (it's there first, any work has the rest); "likely":
 * only the question whether it's for the task its name suggests. */
function HeldFor({ event, read, only, open = event.left_out === "skipped" || event.left_out === "through" }: { event: Item; read: number; only?: "work" | "likely"; open?: boolean }) {
  const saveHold = useCommand("event_hold", { label: (o) => o.result.message })
  const todos = (useItems().data ?? []).filter((i) => i.when !== "fixed" && i.status === "todo")
  const tasks = withoutStepProjects(todos) // a project made of steps is planned by them: its steps are offered, by its name too (24 Dec)
  const [choosing, setChoosing] = useState(false)
  const [text, setText] = useState("")
  // what you just picked shows at once, before the event comes back with it; refused, what it was holds again
  const picked = useSaid<{ id: number; title: string } | null>(read)
  const status = useStatus().data
  const planning = replanning(status, useWantedPlan())
  const hold = ({ id, task_id }: { id: number; task_id?: number }) => {
    const task = task_id == null ? null : tasks.find((t) => t.id === task_id)
    const saved = saveHold(task_id == null ? { id } : { id, task_id })
    if (task_id == null || task) picked.say(task ? { id: task.id, title: task.title } : null, saved)
  }
  type Held = { id: number; title: string; due_before?: boolean; loose?: boolean; here?: [string, string]; elsewhere?: string | null; waits?: string }
  const its = event.holds as Held | null | undefined
  // Picked just now, where the event says the plan has it is still the plan from before, until the one it makes lands
  const held: Held | null | undefined = picked.shown !== undefined ? picked.shown : planning && its && picked.last?.id === its.id ? { id: its.id, title: its.title, due_before: its.due_before } : its
  const { today } = useShell()
  const likely = held ? null : likelyTask(event.title, openAt(tasks, event.start))
  const found = ranked(event.title, tasks.filter((t) => `${t.title} ${projectOf(t, todos)?.title ?? ""}`.toLowerCase().includes(text.trim().toLowerCase()))).slice(0, 6)
  const box = { display: "flex", flexDirection: "column", gap: 8, padding: 12, borderRadius: "var(--radius-md)", background: "var(--color-bg)" } as const
  // `open`: worked through, so any work may have what the to-do doesn't use
  if (wholeDay(event) && !held) return null // a whole day isn't a task's time
  if (only === "likely" && (held || !likely)) return null
  if (choosing)
    return (
      <div style={box}>
        <span className="fr-kicker">{open ? "Which to-do first? Friday plans it here; any work can have the rest." : "Whose time is this? Friday plans that task here and keeps other work off it."}</span>
        <input className="input" autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder="Find a task" aria-label="Find a task" style={{ fontSize: 13 }} />
        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {found.map((t) => (
            <button key={t.id} className="fr-plain fr-hover" onClick={() => (hold({ id: event.id, task_id: t.id }), setChoosing(false))} style={{ display: "flex", justifyContent: "space-between", gap: 8, padding: "6px 8px", borderRadius: "var(--radius-sm)", textAlign: "left" }}>
              <span style={{ flex: "0 1 auto", minWidth: "30%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{t.title}</span>
              <ProjectName item={t} style={{ flex: "0 1 auto", fontSize: 12, color: "var(--color-neutral-400)" }} />
              {t.remaining_min ? <span className="tnum fr-kicker" style={{ marginLeft: "auto", flex: "none" }}>{dur(t.remaining_min)} left</span> : null}
            </button>
          ))}
          {!found.length && <span className="fr-kicker">No task by that name.</span>}
        </div>
        <button className="btn btn-ghost" onClick={() => setChoosing(false)} style={{ alignSelf: "flex-start", fontSize: 12 }}>
          Cancel
        </button>
      </div>
    )
  if (held)
    return (
      <div style={{ ...box, flexDirection: "row", alignItems: "center", flexWrap: "wrap" }}>
        <Icon name="tray-arrow-down" size={16} style={{ color: "var(--color-accent-300)" }} />
        <span style={{ flex: "1 1 160px", display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
          <span>Time for {held.title}</span>
          <span className="fr-kicker">
            {heldSaid(held, open, today)}
          </span>
        </span>
        {held.loose && (
          <button className="btn btn-ghost" onClick={() => hold({ id: event.id, task_id: held.id })} style={{ fontSize: 12 }}>
            Hold it
          </button>
        )}
        <button className="btn btn-ghost" onClick={() => setChoosing(true)} style={{ fontSize: 12 }}>
          Change
        </button>
        <button className="btn btn-ghost" onClick={() => hold({ id: event.id })} style={{ fontSize: 12 }} title={open ? "No to-do first: any work Friday picks" : "An event like any other again: work keeps off it"}>
          {open ? "Any work" : "Free it"}
        </button>
      </div>
    )
  return likely ? (
    <div style={{ ...box, flexDirection: "row", alignItems: "center", flexWrap: "wrap" }}>
      <Icon name="tray-arrow-down" size={16} style={{ color: "var(--color-accent-300)" }} />
      <span style={{ flex: "1 1 160px", minWidth: 0 }}>Is this time for {likely.title}?</span>
      <button className="btn btn-primary" onClick={() => hold({ id: event.id, task_id: likely.id })} style={{ fontSize: 12 }}>
        Yes
      </button>
      <button className="btn btn-ghost" onClick={() => setChoosing(true)} style={{ fontSize: 12 }}>
        Another task
      </button>
    </div>
  ) : only === "work" ? (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", fontSize: 12, color: "var(--color-neutral-300)" }}>
      <Icon name="briefcase" size={13} />
      <span style={{ flex: 1 }}>Any work Friday picks.</span>
      <button className="btn btn-ghost" onClick={() => setChoosing(true)} style={{ fontSize: 12 }} title="Optional: a to-do gets this time first">
        Pick a to-do
      </button>
    </div>
  ) : (
    <button className="btn btn-ghost" onClick={() => setChoosing(true)} style={{ alignSelf: "flex-start", fontSize: 12 }} title="Time set aside on your calendar for a task: Friday plans the task here">
      <Icon name="tray-arrow-down" />
      Use this time for a task
    </button>
  )
}

function EventFacts({ event, read, paint }: { event: Item; read: number; paint: string }) {
  const { light } = useLook()
  const [colors, setColors] = useState(false)
  const chosen = useSaid<string | null>(read) // shown at once, before the event has it
  // on the calendar at once too, with the card (23 Dec, the audit: it kept the old color until the plan was read again)
  const recolor = useCommand("edit", { label: () => `${event.title}: color saved`, optimistic: (c, i) => placeEvent(c, { id: event.id, start: event.start, end: event.end, color: i.color }) })
  const paintIt = (color: string | null) => chosen.say(color, recolor({ id: event.id, color }))
  const color = chosen.shown === undefined ? event.color : chosen.shown
  // Time you shoved is yours: no category, calendar, color or notes of its own (17 Nov, a client's notes: "shoved
  // time blocks - purpose of color is …? it is not editable"), so it says what it is instead
  if (event.event_kind === "shove") {
    return <span style={{ fontSize: 12, color: "var(--color-neutral-300)" }}>Time you took back from the plan: Friday plans no work here. Give it back to let work in again.</span>
  }
  const own = [color, event.chroma_color, event.category_color, event.calendar_color].find((c) => PIGMENTS.some((p) => p.id === c))
  const name = own ? PIGMENTS.find((p) => p.id === own)?.name : "Unmarked"
  // Where an automatic color came from, as the drawer says it.
  const from = color ? null : event.chroma_color ? "as in Chroma" : event.category_color ? (event.category ?? "its category") : event.calendar_color ? (event.calendar ?? "its calendar") : null
  return (
    <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "6px 16px", fontSize: 12 }}>
      {event.location && (
        <>
          <span style={{ color: "var(--color-neutral-500)" }}>Where</span>
          <span style={{ display: "flex", gap: 6, alignItems: "center", overflowWrap: "anywhere" }}>
            <Icon name="map-pin" size={12} style={{ flex: "none" }} />
            {event.location}
          </span>
        </>
      )}
      <CategoryRow event={event} />
      <span style={{ color: "var(--color-neutral-500)" }}>Calendar</span>
      <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
        {event.calendar ?? "Friday"}
        {event.calendar && <Icon name={event.saves_to_calendar ? "cloud-check" : "lock-simple"} size={12} />}
      </span>
      <span style={{ color: "var(--color-neutral-500)" }}>Color</span>
      {/* how it's painted on the calendar, changed here (17 Nov, a client: "it is not editable") */}
      <span style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
        <button className="fr-plain fr-hover-text" onClick={() => setColors(!colors)} aria-expanded={colors} aria-label={`Color: ${name}${from ? `, ${from}` : ""}`} title="Its color on your calendar: click to change it" style={{ display: "flex", gap: 6, alignItems: "center", alignSelf: "flex-start" }}>
          <span style={{ width: 10, height: 10, borderRadius: 3, background: chosen.shown !== undefined ? (pigment(chosen.shown, light) ?? paint) : paint, flex: "none" }} />
          {name}
          {from && <span style={{ color: "var(--color-neutral-500)" }}>{from}</span>}
          <Icon name="caret-down" size={10} style={{ opacity: 0.6 }} />
        </button>
        {colors && (
          <span role="radiogroup" aria-label="Color" style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            <button className="fr-plain" role="radio" aria-checked={!color} aria-label="Automatic" title="Automatic: as its category or calendar says" onClick={() => paintIt(null)} style={{ ...SWATCH, background: UNMARKED, boxShadow: ringed(!color), display: "grid", placeItems: "center", fontSize: 11, fontWeight: 700, color: "#fff" }}>
              A
            </button>
            {PIGMENTS.map((p) => (
              <button key={p.id} className="fr-plain" role="radio" aria-checked={color === p.id} aria-label={p.name} title={p.name} onClick={() => paintIt(p.id)} style={{ ...SWATCH, background: pigment(p.id, light) ?? undefined, boxShadow: ringed(color === p.id) }} />
            ))}
          </span>
        )}
      </span>
      <span style={{ color: "var(--color-neutral-500)" }}>Notes</span>
      <span style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: 120, overflowY: "auto", color: event.notes ? undefined : "var(--color-neutral-500)" }}>{event.notes || "—"}</span>
    </div>
  )
}

const SWATCH: React.CSSProperties = { width: 18, height: 18, borderRadius: 5, flex: "none" }
const ringed = (on: boolean) => (on ? "0 0 0 2px var(--color-bg), 0 0 0 3.5px var(--color-text)" : "inset 0 0 0 1px color-mix(in srgb, var(--color-text) 15%, transparent)")

const AUTO = "__auto"
const NONE = "__none"
// "claude" is how the server records an AI's pick, whichever AI it was: said by the AI you have (3 Nov)
const SAID: Record<string, string> = { you: "your choice", always: "your words" }

/** The event's category, who said, and yours to change: kept for every event with its title, and the events like it
 * follow (31 Oct: categories by word lists were "a very fragile way to do this"). An unsure guess is offered, not
 * painted. */
function CategoryRow({ event }: { event: Item }) {
  const settings = useSettings().data as { categories?: { categories?: { name: string }[] } } | undefined
  const choose = useCommand("event_category", { label: (o) => o.result.message ?? "Saved" })
  const ai = useAi().name
  const names = [...new Set((settings?.categories?.categories ?? []).map((c) => c.name))]
  if (!names.length) return null
  const by = event.category_by ?? ""
  const why = by === "similar" ? (event.category_like ? `like ${event.category_like}` : "like events you know") : by === "claude" ? `${whose(ai)} guess` : SAID[by]
  const options = [
    ...names.map((n) => ({ value: n, label: n })),
    { value: NONE, label: "None" },
    ...(by === "you" ? [{ value: AUTO, label: "Let Friday decide" }] : []),
  ]
  const pick = (value: string) => choose({ id: event.id, category: value === AUTO ? null : value === NONE ? "" : value })
  return (
    <>
      <span style={{ color: "var(--color-neutral-500)", alignSelf: "center" }}>Category</span>
      <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", minWidth: 0 }}>
        <Menu options={options} value={event.category ?? NONE} onPick={pick} label={`Category of ${event.title}`} />
        {why && <span style={{ color: "var(--color-neutral-500)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 }}>{why}</span>}
        {!event.category && event.category_hint && (
          <button className="fr-link" onClick={() => pick(event.category_hint as string)} title="Friday's guess from events like it: not sure enough to color it" style={{ fontSize: 12 }}>
            {event.category_hint}?
          </button>
        )}
      </span>
    </>
  )
}

type Plan = Schemas["PlanOut"]
type Flags = Pick<Item, "optional" | "going" | "gives_way_to">

/** What the plan says of an optional event (gym, climbing club), and when it was read: the newest plan the page has with
 * it, read again as that is (23 Dec, the audit: the first one kept, an older week's, said what was so before). */
function useOptional(id: number): { flags: Flags; read: number } | null {
  const client = useQueryClient()
  const key = useSyncExternalStore(
    useCallback((changed: () => void) => client.getQueryCache().subscribe(changed), [client]),
    () => {
      const at = newestPlan(client, id)
      return at ? `${at.queryHash} ${at.state.dataUpdatedAt}` : ""
    },
  )
  if (!key) return null
  const plan = newestPlan(client, id)
  const flags = plan?.state.data?.fixed?.find((f) => f.id === id)
  return plan && flags?.optional ? { flags, read: plan.state.dataUpdatedAt } : null
}

const newestPlan = (client: QueryClient, id: number) =>
  client
    .getQueryCache()
    .findAll({ queryKey: ["plan"] })
    .filter((q) => (q.state.data as Plan | undefined)?.fixed?.some((f) => f.id === id))
    .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)[0] as Query<Plan> | undefined

/** A whole-day event's answer, and the way back (24 Dec, the user's answer: one you skipped said nothing of it). */
function WholeDayChoice({ skipping, onPick }: { skipping: boolean; onPick: (choice: Choice) => void }) {
  return (
    <div role="group" aria-label="Whether you're going" style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
      <span role="status" style={{ flex: 1 }}>
        {skipping ? "You're skipping it." : "You're going."}
      </span>
      <button className="btn btn-secondary" onClick={() => onPick(skipping ? "going" : "skip")}>
        {skipping ? "I'm going" : "Skip it"}
      </button>
    </div>
  )
}

/** What you'll do in an event's time, as two big choices (11 Nov: "make the UI for choosing an event or whether to
 * work through it nicer"): go, and work keeps off it; or work through it, its time Friday's for any work (it stays on
 * your calendar). Working through it, a to-do can have the time first, if you like: none is needed. An optional event
 * (gym) is Friday's to give to work until you choose; one Friday would skip for a to-do says which. */
function EventChoice({ event, read }: { event: Item; read: number }) {
  const plan = useOptional(event.id)
  const flags = plan?.flags
  const choose = useCommand("event_choice", { label: (o) => o.result.message })
  const keep = useCommand("event_keep", { label: (o) => o.result.message })
  // what you just chose, until the event and the plan's word on it are read again: undone, they say so (23 Dec, the
  // audit: after ⌘Z the card kept the choice you undid, and pressing it again did nothing)
  const chosen = useSaid<Choice | null>(plan ? Math.min(read, plan.read) : read)
  // while trying What if, what's tried for it: taken out there, the card is as it really is (24 Dec)
  useWhatIf()
  const trying = whatIf.stages("event_choice")
  const tried = trying ? whatIf.triedChoice(event.id) : undefined
  const said = tried !== undefined ? tried : chosen.shown
  const optional = !!flags?.optional
  const going = optional ? !!flags?.going : true
  const proposed = !going ? (flags?.gives_way_to ?? event.gives_way_to ?? null) : null
  // marked free in its calendar: worked through until you choose
  const was: Choice | null = event.left_out === "skipped" ? "skip" : event.left_out === "through" || event.left_out === "free" || event.holds ? "through" : optional && !going ? null : "going"
  const really = chosen.shown !== undefined ? chosen.shown : was
  const now = said !== undefined ? said : was
  const pick = (choice: Choice | null) => {
    if (choice === now) return
    if (trying && choice === really && whatIf.untryChoice(event.id)) return // back to what it is: nothing to try
    const save = () => (choice === null ? keep({ id: event.id, going: false }) : choose({ id: event.id, choice }))
    if (trying) return void save()
    // The card stays open on its new choice (12 Nov); refused, it goes back to what it was (the audit, 12 Nov). An
    // optional event (gym) is kept, or Friday's to give again, by the same change, so one undo takes it all back.
    chosen.say(choice, save())
  }
  if (wholeDay(event) && !optional && !event.holds) return <WholeDayChoice skipping={now === "skip"} onPick={pick} />
  const line = { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", fontSize: 12, color: "var(--color-neutral-300)" } as const
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {/* 12 Nov: "the work through it button should not be the same as the skip button": three, one under another */}
      <div role="radiogroup" aria-label="What you'll do in its time" style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 6 }}>
        <ChoiceCard label="I'm going" note={proposed ? "Go anyway: work keeps off it" : "Work keeps off its time"} on={now === "going"} onClick={() => pick("going")} />
        <ChoiceCard label="Work through it" note="You're there, and Friday plans work in its time" on={now === "through"} onClick={() => pick("through")} />
        <ChoiceCard label="Skip it" note="You're not going: crossed out, its time free" on={now === "skip"} onClick={() => pick("skip")} />
      </div>
      {now === null && (
        <div style={line}>
          <Icon name="question" size={13} />
          <span style={{ flex: 1 }}>{proposed ? `Friday would skip it: ${proposed} needs the time.` : "Optional: Friday uses its time only if work needs it."}</span>
        </div>
      )}
      {now === "going" && optional && (!said || tried === "going") && (
        <div style={line}>
          <Icon name="check-circle" size={13} />
          <span style={{ flex: 1 }}>You're going: work keeps off it.</span>
          <button className="btn btn-ghost" onClick={() => pick(null)} style={{ fontSize: 12 }}>
            Let Friday decide
          </button>
        </div>
      )}
      {now === "going" && !said && <HeldFor event={event} read={read} only="likely" />}
      {/* open: its time is work's (worked through), so a to-do has it first and any work the rest; an event you
          said is a to-do's time keeps the rest of it free of other work, and Free it lets it go */}
      {now === "through" && <HeldFor event={event} read={read} only="work" open={said === "through" || event.left_out === "through" || event.left_out === "free"} />}
    </div>
  )
}
