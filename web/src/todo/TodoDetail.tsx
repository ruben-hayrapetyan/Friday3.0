// One to-do's detail (v22 To-do aside): tag, kind, due, how hard the deadline is, the estimate, the sessions planned
// for it and why, and Start, Done, See on plan, Delete.

import { type ReactNode, useCallback, useState } from "react"
import { useNavigate } from "react-router"
import { type Block, errorWords } from "@/api/client"
import { useDayList } from "@/breaks/usePlannedWhen"
import { Icon, Seg, Switch } from "@/components/fr/controls"
import { useClock } from "@/hooks/useClock"
import { useCommand } from "@/hooks/useCommand"
import { underWay, useRunningMin } from "@/hooks/useRunning"
import { useAreas, useItem, useNow, useSettings, useStatus, useWhy } from "@/hooks/queries"
import { clock, dur, weekday, when } from "@/lib/format"
import { fromMin, toMin } from "@/lib/time"
import { useLook } from "@/theme/LookProvider"
import { useShell } from "@/shell/ShellContext"
import { StepOf, useProjectOf } from "@/projects/StepOf"
import { TimesApart, useSeriesRow } from "@/settings/Repeating"
import { usePresets } from "./AddBox"
import { useHowFar } from "./HowFar"
import { progress } from "./groups"
import { fadingSaid, whyLate } from "./fading"
import { LengthTrack } from "./LengthTrack"
import { howFar as farAlong, lengthRange, lengthWords } from "./lengthWords"
import { LogWork } from "./LogWork"
import { DuePicker, LengthPicker, LengthStepper, ListPicker } from "./Pickers"
import { dockRoom } from "@/now/dockRoom"
import { otherTimed, startWords } from "@/now/startWords"

const TRAVEL = [0, 10, 15, 30] // minutes each way

const FIRMNESS = [
  { value: "hard", label: "Hard" },
  { value: "soft", label: "Soft" },
  { value: "none", label: "None" },
]

/** The task's name, big: click it to rename it, Enter or clicking away saves, Escape leaves it as it was (22 Nov: "edit
 * the name of a task in the to-do sidebar when I click the big title"). */
function BigTitle({ title, onRename }: { title: string; onRename: (title: string) => void }) {
  const [naming, setNaming] = useState(false)
  const [text, setText] = useState(title)
  const big = { fontSize: 30, lineHeight: 1 } as const
  const rename = () => {
    const name = text.trim()
    if (name && name !== title) onRename(name)
    setNaming(false)
  }
  if (naming)
    return (
      <input
        autoFocus
        className="fr-h"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={rename}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.preventDefault(), rename())
          if (e.key === "Escape") (e.preventDefault(), e.stopPropagation(), setText(title), setNaming(false))
        }}
        aria-label="Title"
        style={{ ...big, lineHeight: 1.15, width: "100%", minWidth: 0, color: "var(--color-text)", background: "transparent", border: 0, outline: 0, boxShadow: "inset 0 -2px 0 var(--color-accent)", padding: 0 }}
      />
    )
  return (
    <button className="fr-plain fr-h fr-hover-text" onClick={() => (setText(title), setNaming(true))} title="Click to rename" style={{ ...big, textAlign: "left", overflowWrap: "anywhere", padding: 0 }}>
      {title}
    </button>
  )
}


export function TodoDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { today, select, place, setPlace } = useShell()
  const navigate = useNavigate()
  // "See on plan": the calendar shows that block's day, and the block is selected there.
  const seeOnPlan = (b: Block) => (setPlace({ view: place.view === "month" ? 1 : place.view, first: b.start.slice(0, 10) }), navigate("/"), select(b))
  const { color } = useLook()
  const read = useItem(id)
  const detail = read.data
  const minute = useClock()
  const now = useNow().data
  const status = useStatus().data
  const other = otherTimed(status, id)
  const presets = usePresets()
  const areas = (useAreas().data ?? []).filter((a) => !a.archived).map((a) => a.name)
  const [pick, setPick] = useState<"area" | "preset" | "due" | "length" | null>(null)
  // The sessions still ahead; one that's over says what became of it, when Friday knows, and isn't counted, shown on
  // the plan or asked about (23 Dec, the audit: one over hours ago was "Planned · Friday decides")
  const ahead = (detail?.blocks ?? []).filter((b) => toMin(b.end) > minute)
  const sessions = (detail?.blocks ?? []).filter((b) => ahead.includes(b) || (b.state && b.state !== "gone"))
  const dayList = useDayList()
  const firstKey = ahead[0]?.key ?? null
  const why = useWhy(firstKey).data
  const edit = useCommand("edit", { label: () => "Saved" })
  // what one time of a repeat can have of its own: changed for this one, and the row under it asks how far it goes
  const { change, row: howFar } = useHowFar(detail?.item, today)
  const saveLength = useCallback((min: number) => change({ duration_min: min }), [change])
  const done = useCommand("done", { label: () => "Done" })
  const reopen = useCommand("reopen", { label: () => "Open again" })
  const start = useCommand("start", { label: () => "Started" })
  const stop = useCommand("stop", { label: (o) => o.result.message ?? "Paused" })
  // How much is done, set by hand: a click along the bar, or Start over (27 Oct: no way to reset it).
  const setProgress = useCommand("progress", { label: () => "Progress set" })
  const drop = useCommand("drop", { label: () => "Deleted" })
  const deleteSeries = useCommand("series_delete", { label: (o) => o.result.message ?? "Deleted" })
  const [asking, setAsking] = useState(false)
  const [logging, setLogging] = useState(false)
  const late = useSettings().data as { fading_late?: { half_life_days?: number; kinds?: string[] }; pointless_late?: { kinds?: string[] } } | undefined
  const halfLife = late?.fading_late?.half_life_days ?? 3
  const running = useRunningMin(id)
  const series = useSeriesRow(detail?.item.series_id) // a repeating task: its times apart are set here too (8 Nov)
  const project = useProjectOf(detail?.item)?.project
  const projectDue = !detail?.item.due && project?.due ? project : undefined
  // still being read, or it can't be: said, with Close (23 Dec, the audit: an empty panel, and in a narrow window, where
  // the list is hidden behind it, an empty page)
  if (!detail)
    return (
      <Aside>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
          <span role={read.isError ? "alert" : undefined} style={{ flex: 1, minWidth: 0, fontSize: 13, color: "var(--color-neutral-400)", textWrap: "pretty" }}>
            {read.isError ? errorWords(read.error) : "Reading…"}
          </span>
          <Close onClose={onClose} />
        </div>
      </Aside>
    )
  const item = detail.item
  const isDone = item.status === "done"
  const shown = isDone ? item : underWay(item, running) // with the sitting under way; what's set by hand starts from the saved
  const p = progress(shown)
  if (item.status === "dropped")
    // deleted while it was open, here or on the phone: what else there was to press, Friday refuses (24 Dec, the audit)
    return (
      <Aside>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
            <span className="fr-h" style={{ fontSize: 30, lineHeight: 1, overflowWrap: "anywhere" }}>
              {item.title}
            </span>
            <span style={{ fontSize: 13, color: "var(--color-neutral-400)" }}>This was deleted.</span>
          </div>
          <Close onClose={onClose} />
        </div>
        <button className="btn btn-secondary" onClick={() => reopen({ id })} style={{ alignSelf: "flex-start" }}>
          <Icon name="arrow-counter-clockwise" />
          Open again
        </button>
      </Aside>
    )
  // being timed, alone or beside another, as the plan's card decides it: Pause; else always a start (23 Dec, the audit:
  // none while the plan had it on now, and "Start now" for one timed alongside, which stopped the other)
  const timedNow = status?.timer?.item_id === id || !!status?.alongside?.some((t) => t.item_id === id)
  const starting = startWords(other, !!item.done_min, "Start now")
  const toggle = (k: typeof pick) => setPick(pick === k ? null : k)
  const length = shown.duration_min // with the sitting under way, as the mark, the words and what's left have it
  const whose = lengthWords(shown, detail.guess)
  const track = lengthRange(shown, detail.guess)
  const far = farAlong(shown)
  // The same each way here; an item given different times before and after shows neither chip.
  const travel = (item.buffer_before_min ?? 0) === (item.buffer_after_min ?? 0) ? item.buffer_before_min ?? 0 : null
  const button = (k: typeof pick, content: React.ReactNode) => (
    <button
      onClick={() => toggle(k)}
      className="fr-plain fr-well tnum"
      style={{ justifySelf: "start", display: "inline-flex", gap: 6, alignItems: "center", padding: "4px 10px", borderRadius: "var(--radius-sm)", fontSize: 12 }}
    >
      {content}
      <Icon name="caret-down" size={10} style={{ opacity: 0.6 }} />
    </button>
  )
  const panel = (content: React.ReactNode) => (
    <div className="fr-well" style={{ gridColumn: "1 / -1", padding: 12 }}>
      {content}
    </div>
  )
  return (
    <Aside>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
          <span style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)" }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: color(item.area, item.preset) }} />
            {item.area ?? "No tag"}
          </span>
          <BigTitle title={item.title} onRename={(title) => change({ title })} />
          {howFar("title")}
          <StepOf item={item} />
        </div>
        <Close onClose={onClose} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {/* two lines where they don't fit on one, never a piece broken in two (25 Dec) */}
        <div className="tnum" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "2px 8px", fontSize: 12 }}>
          <span style={{ whiteSpace: "nowrap", color: "var(--color-neutral-300)" }}>{far?.done ?? p.text}</span>
          <span style={{ display: "flex", gap: 8, whiteSpace: "nowrap", color: "var(--color-neutral-500)" }}>
            {far ? far.timed : shown.remaining_min != null ? `${dur(shown.remaining_min)} left${shown.done_min ? ` · ${dur(shown.done_min)} done` : ""}` : ""}
            {!isDone && (
              <button className="fr-link" onClick={() => setLogging(!logging)} title="Time you worked on it without the timer" style={{ fontSize: 12 }}>
                Log time
              </button>
            )}
            {!!item.done_min && !isDone && (
              <button className="fr-link" onClick={() => setProgress({ id: item.id, share: 0 })} title="Count nothing as done yet: Friday plans all of it again" style={{ fontSize: 12 }}>
                Start over
              </button>
            )}
          </span>
        </div>
        <div
          role="slider"
          aria-label="How much is done"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={p.pct}
          title={isDone ? undefined : "Click to say how much is done"}
          tabIndex={isDone || item.remaining_min == null ? undefined : 0}
          // ← and → a twentieth at a time, Home and End none and all (the audit, 31 Oct: no keyboard way)
          onKeyDown={(e) => {
            if (isDone || item.remaining_min == null) return
            const now = progress(item).pct / 100
            const share = e.key === "ArrowRight" || e.key === "ArrowUp" ? now + 0.05 : e.key === "ArrowLeft" || e.key === "ArrowDown" ? now - 0.05 : e.key === "Home" ? 0 : e.key === "End" ? 1 : null
            if (share === null) return
            e.preventDefault()
            setProgress({ id: item.id, share: Math.min(1, Math.max(0, Math.round(share * 20) / 20)) })
          }}
          onClick={(e) => {
            if (isDone || item.remaining_min == null) return
            const box = e.currentTarget.getBoundingClientRect()
            const share = Math.min(1, Math.max(0, Math.round(((e.clientX - box.left) / box.width) * 20) / 20))
            setProgress({ id: item.id, share })
          }}
          style={{ height: 10, padding: "2px 0", cursor: isDone ? undefined : "pointer" }}
        >
          <div style={{ height: 6, borderRadius: 3, background: "color-mix(in srgb, var(--color-text) 8%, transparent)", overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${p.pct}%`, background: color(item.area, item.preset) }} />
          </div>
        </div>
        {far && (
          <span className="tnum" data-left style={{ fontSize: 12, color: "var(--color-neutral-300)", textWrap: "pretty" }}>
            {far.left}
          </span>
        )}
        {logging && <LogWork itemId={item.id} title={item.title} today={today} now={fromMin(minute)} onDone={() => setLogging(false)} />}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "96px minmax(0,1fr)", gap: "12px 14px", alignItems: "center" }}>
        <span className="fr-kicker">Tag</span>
        {button("area", (
          <>
            <span className="fr-swatch" style={{ background: color(item.area, item.preset) }} />
            {item.area ?? "No tag"}
          </>
        ))}
        {pick === "area" &&
          panel(<ListPicker options={[{ value: null as string | null, label: "No tag" }, ...areas.map((a) => ({ value: a as string | null, label: a, swatch: color(a) }))]} value={item.area} onPick={(v) => (change({ area: v }), setPick(null))} />)}
        {howFar("area")}
        <span className="fr-kicker">Kind</span>
        {button("preset", (
          <>
            <Icon name="shapes" size={12} />
            {item.preset ?? "To-do"}
          </>
        ))}
        {pick === "preset" && panel(<ListPicker options={presets.map((p) => ({ value: p as string | null, label: p }))} value={item.preset} onPick={(v) => (change({ preset: v }), setPick(null))} />)}
        {howFar("preset")}
        <span className="fr-kicker">Due</span>
        {button("due", (
          <>
            <Icon name="flag" size={12} />
            {item.due ? when(item.due, today) : projectDue ? `${when(projectDue.due as string, today)}, with its project` : "No due date"}
          </>
        ))}
        {pick === "due" &&
          panel(
            // it stays open after a pick; Escape from its box, empty, closes it
            <div onKeyDown={(e) => e.key === "Escape" && (e.stopPropagation(), setPick(null))}>
              <DuePicker value={item.due} inherited={projectDue?.due ?? null} today={today} onPick={(v) => change({ due: v })} stacked />
            </div>,
          )}
        {howFar("due")}
        <span className="fr-kicker">Deadline</span>
        {projectDue ? (
          // a step with no due of its own is planned to its project's due and deadline, until it has one
          <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <Seg options={FIRMNESS} value={item.firmness} onPick={(v) => change({ firmness: v as "hard" | "soft" | "none" })} />
            <span className="fr-kicker">Its project's for now: {FIRMNESS.find((f) => f.value === projectDue.firmness)?.label.toLowerCase()}, until it has a due of its own.</span>
          </span>
        ) : (
          <Seg options={FIRMNESS} value={item.firmness} onPick={(v) => change({ firmness: v as "hard" | "soft" | "none" })} />
        )}
        {howFar("firmness")}
        <span className="fr-kicker" title="Whether it's still worth doing once it's due">After it's due</span>
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <Seg
            options={[
              { value: "pointless", label: "⏳ Pointless" },
              { value: "late", label: "Still worth doing" },
            ]}
            value={item.pointless_late ? "pointless" : "late"}
            onPick={(v) => change({ expires: v === "pointless" })}
            size="small"
          />
          <span className="fr-kicker">
            {item.expires != null ? item.series_id == null ? "Your choice for this one. " : "Your choice. " : item.pointless_late && late ? `${whyLate(item.preset, late.pointless_late)}. ` : ""}
            {item.pointless_late ? (item.preset === "Exam prep" ? "Never planned once it's due, or once its exam starts if that's later." : "Never planned after it's due.") : item.fading_late ? fadingSaid(item.preset, halfLife, whyLate(item.preset, late?.fading_late)) : "Planned late if it can't be on time."}
          </span>
        </span>
        {howFar("expires")}
        <span className="fr-kicker" title="Laundry, a long simulation, a download: you start it, then it runs while you do other work">
          Runs by itself
        </span>
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <Switch on={!!item.background} onToggle={() => change({ background: !item.background })} label="Runs by itself" />
          <span className="fr-kicker">
            {item.background ? "Friday holds 15 minutes to start it, then plans other work on top while it runs." : "Off: you work on it the whole time."}
          </span>
        </span>
        {howFar("background")}
        <span className="fr-kicker">Estimate</span>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <LengthStepper key={id} value={length} onSave={saveLength} />
          <button onClick={() => toggle("length")} className="btn btn-ghost" style={{ padding: "2px 8px", fontSize: 12 }}>
            Set
          </button>
        </div>
        {length && whose.length > 0 && (
          <span className="fr-kicker" data-length-by={item.length_by} style={{ gridColumn: "2", lineHeight: 1.45 }}>
            {track && <LengthTrack {...track} />}
            <b style={{ fontWeight: 600, color: "var(--color-neutral-300)" }}>{whose[0]}</b>
            {whose.slice(1).map((sentence) => ` ${sentence}`)}
          </span>
        )}
        {/* null is "Friday decides": the length it says, from what you timed (22 Dec: the button did nothing) */}
        {pick === "length" && panel(<LengthPicker value={length} decided={item.length_by === "friday"} onPick={(v) => change({ duration_min: v })} />)}
        {howFar("duration_min")}
        {(item.cushion ?? 1) > 1 && length && (
          <span className="fr-kicker" style={{ gridColumn: "2" }} title="Settings → Advanced → estimate.cushion turns this off">
            Friday plans {dur(Math.ceil((length * (item.cushion ?? 1)) / 15) * 15)}: you run about {(item.cushion ?? 1).toFixed(1)}× on{" "}
            {item.area ?? item.preset ?? "work like this"}.
          </span>
        )}
        <span className="fr-kicker" title="Kept clear of other work before and after it">
          Getting there
        </span>
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <Seg
            options={TRAVEL.map((m) => ({ value: m, label: m ? `${m} min` : "None" }))}
            value={travel}
            onPick={(m) => edit({ id, buffer_before_min: m || null, buffer_after_min: m || null, ...(item.series_id != null ? { from_date: today } : {}) })}
            size="small"
          />
          <span className="fr-kicker">
            {travel === null
              ? `${item.buffer_before_min ?? 0} min kept free before, ${item.buffer_after_min ?? 0} after`
              : travel
                ? `${travel} min kept free before and after, to get there and back`
                : "Work can sit right up against it"}
            {item.series_id != null && travel !== null ? `, every ${item.title} from today.` : "."}
          </span>
        </span>
        {series && !series.fixed && !series.external && (
          <>
            <span className="fr-kicker" title="Counted from when you did the last one; closer only when it would be late otherwise">
              Repeats
            </span>
            {/* said as a sentence, as in Settings → Repeating (15 Nov): "Every week, at least 5 days after the last time" */}
            <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                {series.pattern},{" "}
                <TimesApart row={series} />
              </span>
              <span className="fr-kicker">{series.min_gap_days ? `Counted from when you did the last one; closer only if it would be late otherwise.` : `${item.title} can come any time in its window.`}</span>
            </span>
          </>
        )}
      </div>
      {/* done, there's none to come: only what became of those it had (24 Dec, the audit: "Nothing planned yet.") */}
      {(!isDone || sessions.length > 0) && (
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
          <span className="fr-h" style={{ fontSize: 16 }}>
            Planned sessions
          </span>
          <span className="fr-kicker">{ahead.length || ""}</span>
        </div>
        {sessions.map((b) => (
          <button
            key={b.key}
            onClick={() => seeOnPlan(b)}
            className="fr-plain"
            style={{
              display: "grid",
              gridTemplateColumns: "72px minmax(0,1fr) auto",
              gap: 10,
              alignItems: "center",
              padding: "8px 10px",
              borderRadius: "var(--radius-md)",
              background: "var(--color-bg)",
              boxShadow: now?.current?.key === b.key ? "inset 0 0 0 1px var(--color-accent)" : undefined,
            }}
          >
            <span className="tnum">
              {weekday(b.start.slice(0, 10))} {Number(b.start.slice(8, 10))}
            </span>
            <span style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
              {/* a break day has its list and no times, as its row says (23 Dec, the audit) */}
              <span className="tnum">{dayList(b.start, today) ?? `${clock(b.start)}–${clock(b.end)}`}</span>
              <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>{sessionWords(b, item.id)}</span>
            </span>
            <span className="tnum" style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
              {dur(toMin(b.end) - toMin(b.start))}
            </span>
          </button>
        ))}
        {!ahead.length && !isDone && <span className="fr-kicker">{nothingPlanned(detail.note, item)}</span>}
        {/* exam prep your rule cut with every exam's, in the plan's words (30 Nov: planner/even_cut.py) */}
        {detail.cut && <span className="fr-kicker" data-cut style={{ textWrap: "pretty" }}>{detail.cut}.</span>}
      </div>
      )}
      {why && (
        <div style={{ padding: 12, borderRadius: "var(--radius-md)", background: "color-mix(in srgb, var(--color-accent) 8%, var(--color-bg))", display: "flex", flexDirection: "column", gap: 4 }}>
          <span style={{ fontSize: 12, color: "var(--color-accent-300)" }}>Why these times</span>
          <span style={{ textWrap: "pretty" }}>{why.sentence}</span>
        </div>
      )}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {!isDone && item.when !== "fixed" && timedNow && (
          <button className="btn btn-primary" onClick={() => stop({ id })} title="Keeps the time for next time">
            <Icon name="pause" />
            Pause
          </button>
        )}
        {!isDone && item.when !== "fixed" && !timedNow && (
          // one start everywhere (now/startWords): while something else is timed, a Switch that says it stops that,
          // with Alongside beside it (24 Nov: "Start now" here stopped it with no word)
          <button className="btn btn-primary" onClick={() => start({ id })} title={starting.hint}>
            <Icon name={starting.alongside ? "arrows-left-right" : "play"} />
            {starting.label}
          </button>
        )}
        {!isDone && item.when !== "fixed" && starting.alongside && (
          <button className="btn btn-secondary" onClick={() => start({ id, alongside: true })} title={`Times this too: ${other} keeps going`}>
            <Icon name="plus" />
            Alongside
          </button>
        )}
        <button className="btn btn-secondary" onClick={() => (isDone ? reopen({ id }) : done({ id }))}>
          <Icon name="check" />
          {isDone ? "Open again" : "Mark done"}
        </button>
        {ahead[0] && (
          <button className="btn btn-ghost" onClick={() => seeOnPlan(ahead[0])}>
            <Icon name="calendar-dots" />
            See on plan
          </button>
        )}
        {asking && item.series_id != null ? (
          <span style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
            <button className="btn btn-ghost" onClick={() => (drop({ id }), onClose())}>
              Just this one
            </button>
            <button className="btn btn-ghost" onClick={() => (deleteSeries({ id: item.series_id as number, from_id: id }), onClose())} style={{ color: "var(--fr-due)" }}>
              From this one on
            </button>
            <button className="fr-link" onClick={() => setAsking(false)} style={{ fontSize: 12 }}>
              Cancel
            </button>
          </span>
        ) : (
          <button className="btn btn-ghost" onClick={() => (item.series_id != null ? setAsking(true) : (drop({ id }), onClose()))} style={{ marginLeft: "auto", color: "var(--fr-due)" }}>
            <Icon name="trash" />
            Delete
          </button>
        )}
      </div>
    </Aside>
  )
}

/** The panel beside the list, whatever it has to say. */
function Aside({ children }: { children: ReactNode }) {
  return (
    <aside data-panel="todo-detail" className="fr-scroll-column" style={{ overflowY: "auto", minHeight: 0, padding: `20px 22px ${dockRoom(140)}`, boxShadow: "inset 1px 0 0 color-mix(in srgb, var(--color-text) 7%, transparent)", display: "flex", flexDirection: "column", gap: 18 }}>
      {children}
    </aside>
  )
}

function Close({ onClose }: { onClose: () => void }) {
  return (
    <button className="btn btn-icon btn-ghost" onClick={onClose} aria-label="Close" style={{ width: 28, height: 28, color: "var(--color-neutral-400)" }}>
      <Icon name="x" />
    </button>
  )
}

// One that's over, as the plan's card says it (plan/BlockPopover KIND).
const OVER: Record<string, string> = { missed: "Missed", timed: "Timed · when you worked on it", done: "Past · counted as done" }

/** What a planned session is: a project's are its steps', named (23 Nov, the agreement check: a project whose steps
 * had time said "Nothing planned"); one that's over, what became of it. */
export function sessionWords(b: { item_id: number; title?: string | null; pinned?: string | null; tentative?: boolean | null; state?: string | null }, own: number): string {
  if (b.state && OVER[b.state]) return b.item_id !== own && b.title ? `${b.title} · ${OVER[b.state][0].toLowerCase()}${OVER[b.state].slice(1)}` : OVER[b.state]
  const how = b.pinned === "locked" ? "Locked · won’t move" : b.pinned ? "Pinned here · resists moving" : b.tentative ? "Tentative · could fit here" : "Planned · Friday decides"
  return b.item_id !== own && b.title ? `${b.title} · ${how.split(" · ")[1]}` : how
}

/** Why nothing is planned: the plan's own words when it has them ("No room before its due", "Waits for …"), else
 * what's missing; never "once it has a due date or an estimate" of work that has both. */
export function nothingPlanned(note: string | null | undefined, item: { due?: string | null; duration_min?: number | null; remaining_min?: number | null }): string {
  if (note) return `Nothing planned: ${note[0].toLowerCase()}${note.slice(1)}.`
  if (!item.due && !item.duration_min) return "Nothing planned. Friday will find time once it has a due date or an estimate."
  return "Nothing planned yet."
}
