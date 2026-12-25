// What sits in a day column (v22): blocks painted by kind in their area's color, fixed items, ghosts of a plan
// being worked out, the wind-down band, the drop preview and the now line.

import { type CSSProperties, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react"
import type { Block, Item } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { clockSetting } from "@/lib/clock"
import { clock, dur, startWhen as when } from "@/lib/format"
import { eventPaint, wash } from "@/lib/pigments"
import { type Placed, type Span, toMin } from "@/lib/time"
import { rangeText, readTimeRange } from "@/lib/timeRange"
import { useJustShoved } from "@/pops/shoved"
import { useLook } from "@/theme/LookProvider"
import { type Kind, solid } from "@/theme/skin"
import { isOff } from "./layers"
import { clamped, detailLines, TITLE_LINE, titleLines, oneLine, twoUnder } from "./lines"

/** What if, as calendar apps draw tentative changes: an item a tried change makes is dashed, one it changes is
 * outlined, and one it deletes stays where it was, faded and struck through. */
export type TriedLook = "made" | "changed" | "gone"
export const TRIED: Record<TriedLook, React.CSSProperties> = {
  made: { outline: "2px dashed var(--color-accent-300)", outlineOffset: -1 },
  changed: { outline: "2px solid color-mix(in srgb, var(--color-accent-300) 75%, transparent)", outlineOffset: -1 },
  gone: { opacity: 0.4, textDecoration: "line-through", background: "transparent", border: "1px dashed var(--color-neutral-500)" },
}

export const PX = 0.8 // per minute: 48 px an hour, as drawn

// Blocks share their day column's width (a deadline lane down the column took part of it until 13 Nov: DueRow.tsx).
/** How tall a box of so many minutes is drawn, in px: a quarter hour is 12, never taller, or it covers the next one. */
const drawnTall = (minutesTall: number) => Math.max(minutesTall * PX - 2, 10)

function box(p: Placed<unknown>): CSSProperties {
  const share = 1 / p.columns
  const height = drawnTall(p.height)
  return {
    position: "absolute",
    top: p.top * PX,
    height,
    left: `calc(100% * ${p.column * share} + 3px)`,
    width: `calc(100% * ${share} - 6px)`,
    // Under half an hour there's room for one line: the title, centered, its time beside it.
    ...(p.height < 30 ? { padding: "0 6px 0 9px", ...oneLine(height) } : { padding: "4px 7px 4px 9px", fontSize: 12, lineHeight: 1.3 }),
  }
}

const minutes = (b: { start: string; end: string }) => toMin(b.end) - toMin(b.start)

/** A fixed item as the selected "block" the popover reads. */
export function asBlock(item: Item & { start: string; end: string }): Block {
  return { key: `F${item.id}`, item_id: item.id, title: item.title, area: item.area, start: item.start, end: item.end }
}

/** Typing a box's time anew: `begin` when its time is double-clicked, `save` with what was typed. */
export interface Retime {
  begin: () => void
  save: (span: Span) => void
}

export function kindOf(b: Block): Kind {
  if (b.pinned === "locked") return "locked"
  if (b.pinned === "preferred") return "preferred"
  return b.tentative ? "tentative" : "planned"
}

interface BlockProps {
  p: Placed<Block>
  isCur: boolean
  selected: boolean
  done: boolean
  // A sitting you timed (drawn solid, when you worked), or a past block not done (a faint outline: Friday planned
  // it again). Neither moves or stretches.
  look?: "sitting" | "missed"
  movedFrom?: string
  tried?: TriedLook
  today: string
  onOpen: (e?: React.MouseEvent) => void // with the click, whose ⌘ or Shift picks it with others
  onGrab: (e: React.PointerEvent) => void
  onEdit?: () => void // a double-click on it, away from its time: the task in the to-do (todo/found.ts)
  inside?: string // the event whose time it's planned in (planner/holds.py): drawn in it, a little in from its left
  onResize: (e: React.PointerEvent, edge: "top" | "bottom") => void
  retime?: Retime
}

export function BlockBox({ p, isCur, selected, done, look, movedFrom, tried, today, onOpen, onGrab, onEdit, onResize, retime, inside }: BlockProps) {
  const b = p.item

  const { skinOf } = useLook()
  const kind = done ? "done" : look ? "planned" : kindOf(b)
  const missed = look === "missed"
  // A task that runs by itself (laundry): its first quarter hour needs you; the rest is it running, with other work on
  // top of it, so it's drawn faint and striped and isn't dragged (move it from the to-do instead).
  const running = !!b.background && !look && !done
  const s = skinOf(kind, b.area, { isCur, sel: selected, bare: missed || running }, b.preset)
  const tall = minutes(b) >= 45
  // An hour's box has one line under its title: where it moved from, said for a moment, or else its time (25 Dec: with
  // both, the last was cut through). Two hours' has both.
  const both = twoUnder(drawnTall(p.height))
  const showsTime = tall && (both || !movedFrom)
  const showsInside = tall && both && !!inside && !movedFrom
  const lines = useLines(p.height, both && (movedFrom || showsInside) ? 1 : 0, tall)
  const fixedInPlace = done || !!look || running
  const [typing, setTyping] = useState(false)
  const time = retime && { typing, span: b, start: () => (setTyping(true), retime.begin()), save: retime.save, stop: () => setTyping(false) }
  return (
    <div
      role="button"
      tabIndex={0}
      data-block-key={b.key}
      onClick={onOpen}
      onDoubleClick={onEdit}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen())}
      onPointerDown={look || running ? undefined : onGrab}
      title={
        look === "sitting"
          ? `Timed ${b.title}: ${clock(b.start)}–${clock(b.end)} (${dur(minutes(b))})`
          : missed
            ? `${b.title} was planned ${clock(b.start)}–${clock(b.end)} and not done, so Friday planned it again. Click if you did it.`
            : running
              ? `${b.title}: start it at ${clock(b.start)}; it runs by itself until ${clock(b.end)}, with other work on top`
              : `${b.title} ${clock(b.start)}–${clock(b.end)}${b.tentative ? " (could fit here)" : ""}`
      }
      style={{
        ...box(p),
        ...(inside ? { left: `calc(${box(p).left} + 10px)`, width: `calc(${box(p).width} - 10px)` } : {}),
        touchAction: "pan-y",
        userSelect: "none",
        borderRadius: 6,
        background: missed
          ? "transparent"
          : running
            ? `repeating-linear-gradient(135deg, color-mix(in srgb, ${s.stripe} 14%, transparent) 0 6px, transparent 6px 12px)`
            : s.bg,
        border: missed || running ? `1px dashed color-mix(in srgb, ${s.stripe} 55%, transparent)` : s.bd,
        color: missed ? "var(--color-neutral-500)" : s.fg,
        opacity: missed ? 0.75 : running ? 0.85 : s.op,
        boxShadow: missed ? "none" : s.shadow,
        ...(tried ? TRIED[tried] : {}), // after its own fill and fading (24 Dec: a deleted to-do's block wasn't faded)
        overflow: typing ? "visible" : "hidden",
        cursor: "pointer",
        zIndex: typing ? 5 : 1,
      }}
    >
      {!missed && <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 3, background: s.stripe }} />}
      <div style={titleRow(tall)}>
        {b.pinned === "locked" && !look && <Icon name="lock-simple" fill size={11} style={tall ? ICON_AT_LINE : undefined} />}
        {b.pinned === "preferred" && !look && <Icon name="push-pin" fill size={11} style={tall ? ICON_AT_LINE : undefined} />}
        {done && <Icon name="check" size={11} style={tall ? ICON_AT_LINE : undefined} />}
        {look === "sitting" && <Icon name="timer" size={11} style={tall ? ICON_AT_LINE : undefined} />}
        <span ref={lines.title} data-title-lines={tall ? lines.titleMost : undefined} style={tall ? { ...clamped(lines.titleMost), minWidth: 0 } : ONE_LINE_TITLE}>
          {b.title}
        </span>
        {/* what the icons before it say, for a screen reader (24 Dec, the audit: a locked block read as any other) */}
        {(done || (!look && !!b.pinned)) && <span className="sr-only">{done ? "Done" : b.pinned === "locked" ? "Locked" : "Pinned"}</span>}
        {!tall && <Inline at={b.start} color={missed ? "var(--color-neutral-500)" : s.sub} time={look ? undefined : time} />}
      </div>
      {showsTime && (
        <TimeLine color={missed ? "var(--color-neutral-500)" : s.sub} time={look ? undefined : time} lines={lines.detailMost}>
          {missed ? "Missed · planned again" : running ? `${clock(b.start)} start · runs by itself` : `${clock(b.start)}–${clock(b.end)}`}
          {look === "sitting" ? ` · ${dur(minutes(b))}` : b.estimated && !look ? ` · ~${dur(minutes(b))}` : ""}
        </TimeLine>
      )}
      {movedFrom && (
        <div style={{ fontSize: 11, color: "var(--color-accent-200)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>moved from {when(movedFrom, today)}</div>
      )}
      {showsInside && (
        <div style={{ fontSize: 11, color: s.sub, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          <Icon name="tray-arrow-down" size={10} /> in {inside}
        </div>
      )}
      {!fixedInPlace && <Edges length={minutes(b)} onResize={onResize} p={p} />}
    </div>
  )
}

/** How an event that's off (layers.isOff) is painted: gray and dashed, its title struck through (30 Oct), in the week, on
 * the whole-day bars and in the month alike (23 Dec, the audit: only the week's hours did). */
export const OFF = { bg: "transparent", bd: "1px dashed var(--color-neutral-600)", fg: "var(--color-neutral-500)", stripe: "transparent" } as const

interface FixedProps {
  p: Placed<Item & { start: string; end: string }>
  room?: number // minutes clear before something is drawn over it (lines.roomAbove): its words fit there
  onOpen: (e?: React.MouseEvent) => void
  picked?: boolean // one of several picked on the calendar
  onEdit?: () => void // a double-click on it, away from its time
  retime?: Retime
  tried?: TriedLook
  onResize?: (e: React.PointerEvent, edge: "top" | "bottom") => void // none: it can't be stretched here
  onGrab?: (e: React.PointerEvent) => void // none: it can't be moved here
  aside?: boolean // one you're skipping: a tab at the side of its time, over the work that takes it
}

export function FixedBox({ p, onOpen, onEdit, retime, tried, picked, onResize, onGrab, aside, room }: FixedProps) {
  const it = p.item
  const { skinOf, light } = useLook()
  const base = skinOf(it.event_kind === "shove" ? "shove" : "fixed", it.area)
  // Painted as Chroma painted events: the pigment as a spine and an 11% wash over the page, the title in ink. Its
  // own pigment, else the one Chroma showed it in, else its category's, else its calendar's, else Chroma's
  // Unmarked slate. One left out of planning sits back, dashed.
  const paint = eventPaint(it, light)
  const painted = it.event_kind === "shove" ? base : { ...base, bg: wash(paint, light), stripe: paint, fg: "var(--color-text)", sub: "var(--color-neutral-400)" }
  // Two kinds of skipping, told apart (31 Oct: "i don't like how the ones that i have to toggle have the same shading
  // as the ones i cancelled"). An optional event the plan gives to work (gym, climbing club) is Friday's suggestion,
  // yours to decide: still in its color, dotted, asking "Skip?" (27 Oct: drawn under the work that takes its time).
  // One you said you're not going to is off: gray, dashed, struck through (30 Oct).
  const proposed = !!it.gives_way_to
  const cancelled = isOff(it)
  const paused = it.left_out === "paused" // a break pauses it: off, as one you're not going to is (core/vacations.py)
  const skipped = proposed || cancelled
  // An event whose time is for a task holds the task's block: drawn as a frame round it, dashed (planner/holds.py).
  const holds = !!it.holds
  // "Skip?" in words that read on its paint (24 Dec, the audit: near-white, it was 2.3:1 on yellow in the light theme)
  const badge = light ? solid(paint, light) : { bg: paint, fg: "var(--color-bg)" }
  const s = proposed
    ? { ...painted, bd: `1.5px dotted ${paint}` }
    : cancelled
      ? { ...painted, ...OFF }
      : it.left_out
        ? { ...painted, bg: "transparent", bd: `1px dashed ${paint}`, fg: "var(--color-neutral-400)" }
        : holds
          ? { ...painted, bd: `1.5px dashed color-mix(in srgb, ${paint} 70%, transparent)` }
          : painted
  const tall = minutes(it) >= 45
  const lines = useLines(Math.min(p.height, room ?? p.height), 0, tall)
  const [typing, setTyping] = useState(false)
  const time = retime && { typing, span: it, start: () => (setTyping(true), retime.begin()), save: retime.save, stop: () => setTyping(false) }
  // Time you just shoved comes into view and glows, so you see it was taken back.
  const fresh = useJustShoved(it.id) && it.event_kind === "shove"
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // to the middle: at the nearest edge it was under the day names, which stay on top (23 Dec, the audit)
    if (fresh) ref.current?.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" })
  }, [fresh])
  return (
    <div
      ref={ref}
      role="button"
      tabIndex={0}
      data-block-key={`F${it.id}`}
      className={fresh ? "fr-just-shoved" : undefined}
      onClick={onOpen}
      onDoubleClick={onEdit}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen())}
      onPointerDown={typing ? undefined : onGrab}
      style={{
        ...box(p),
        ...(onGrab ? { touchAction: "pan-y" } : {}),
        borderRadius: 6,
        background: s.bg,
        border: s.bd,
        ...(tried ? TRIED[tried] : {}),
        color: s.fg,
        overflow: typing ? "visible" : "hidden",
        userSelect: "none",
        cursor: "pointer",
        // Not going: behind the work planned over it, faint, so what's there reads through it (2 Nov)
        ...(cancelled ? { opacity: 0.32, zIndex: 0 } : proposed && !aside ? { opacity: 0.9 } : {}),
        ...(aside ? { left: "auto", right: 3, width: "min(max(34%, 76px), calc(100% - 6px))", background: proposed ? s.bg : "var(--color-surface)", zIndex: 3 } : {}),
        ...(typing ? { zIndex: 5 } : {}),
        ...(picked ? { boxShadow: "0 0 0 2px var(--color-accent)", zIndex: 2 } : {}),
      }}
      title={
        it.gives_way_to
          ? `Friday would skip ${it.title}: ${it.gives_way_to} needs the time. Click to go anyway, or to skip it.`
          : paused
            ? `${it.title} is paused for your break: its time is free. Break settings choose what pauses.`
          : skipped
            ? `Not going to ${it.title}: Friday can plan work over it. Click to go after all.`
          : holds
            ? `${it.title}: time for ${(it.holds as { title: string }).title}`
            : undefined
      }
    >
      <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 3, background: cancelled ? "transparent" : s.stripe }} />
      {proposed && (
        <span aria-hidden style={{ position: "absolute", bottom: 3, right: 3, padding: "0 5px", borderRadius: 4, fontSize: 11, fontWeight: 600, lineHeight: "15px", color: badge.fg, background: badge.bg }}>
          Skip?
        </span>
      )}
      <div style={titleRow(tall)}>
        {it.series_id != null && <Icon name="repeat" size={11} style={tall ? ICON_AT_LINE : undefined} />}
        {cancelled && <Icon name={paused ? "pause" : "skip-forward"} size={11} style={tall ? ICON_AT_LINE : undefined} />}
        <span
          ref={lines.title}
          data-title-lines={tall ? lines.titleMost : undefined}
          style={{ ...(tall ? { ...clamped(lines.titleMost), minWidth: 0 } : ONE_LINE_TITLE), ...(cancelled ? { textDecoration: "line-through" } : {}) }}
          title={it.left_out ? `${it.title} — not counted as busy (${LEFT_OUT[it.left_out] ?? it.left_out})` : undefined}
        >
          {it.event_kind === "shove" ? "Your time" : it.title}
        </span>
        {!tall && <Inline at={it.start} color={s.sub} time={time} />}
      </div>
      {tall && (
        <TimeLine color={s.sub} time={time} lines={lines.detailMost}>
          {clock(it.start)}–{clock(it.end)}
          {it.gives_way_to ? ` · for ${it.gives_way_to}` : paused ? " · paused for the break" : cancelled ? " · not going" : it.location ? ` · ${it.location}` : ""}
        </TimeLine>
      )}
      {onResize && !typing && <Edges length={minutes(it)} onResize={onResize} p={p} />}
    </div>
  )
}

/** The title's row: one line, centered, in a short box; in a tall one, its icons at the first of the lines it wraps to. */
const titleRow = (tall: boolean): CSSProperties =>
  tall ? { display: "flex", alignItems: "flex-start", gap: 4, fontWeight: 500, overflow: "hidden" } : { display: "flex", alignItems: "center", gap: 4, fontWeight: 500, whiteSpace: "nowrap", overflow: "hidden" }
const ICON_AT_LINE: CSSProperties = { flex: "none", marginTop: 2 }

/** A tall box's lines (lines.ts): its title to as many as fit, and its time and location to what the title leaves,
 * measured as the title wraps (its width changes with the window's). `minutesTall`: the box's height in minutes. */
function useLines(minutesTall: number, rows: number, tall: boolean) {
  const title = useRef<HTMLSpanElement>(null)
  const px = drawnTall(minutesTall)
  const most = titleLines(px, rows)
  const [used, setUsed] = useState(1)
  useLayoutEffect(() => {
    const el = title.current
    if (!tall || !el) return
    const measure = () => {
      const line = Number.parseFloat(getComputedStyle(el).lineHeight) || TITLE_LINE
      setUsed(Math.max(1, Math.min(most, Math.round(el.getBoundingClientRect().height / line))))
    }
    measure()
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure)
    watch?.observe(el)
    return () => watch?.disconnect()
  }, [tall, most])
  return { title, titleMost: most, detailMost: detailLines(px, used, rows) }
}

/** A box's top and bottom edges, each dragged to change its time from that end (27 Oct: a block had only its bottom
 * edge, which sat just above the next block's top, so dragging that block's top stretched the one before it instead).
 * Short ones only at the bottom: two edges would cover all of a quarter hour, leaving nothing to grab to move it. */
function Edges({ length, onResize, p }: { length: number; onResize: (e: React.PointerEvent, edge: "top" | "bottom") => void; p: Placed<unknown> }) {
  const edge = (which: "top" | "bottom", title: string) => (
    <div
      title={title}
      onPointerDown={(e) => {
        e.stopPropagation()
        onResize(e, which)
      }}
      style={{ position: "absolute", left: 0, right: 0, [which]: 0, height: 5, cursor: "ns-resize" }}
    />
  )
  return (
    <>
      {/* a piece of something over midnight has the edge only where it really starts or ends (15 Nov) */}
      {length >= 30 && !p.before && edge("top", "Drag to change when it starts")}
      {!p.after && edge("bottom", "Drag to change when it ends")}
    </>
  )
}

/** A box's time, while it can be typed anew: whether it is being typed, and what to do. */
interface Timing {
  typing: boolean
  span: Span
  start: () => void
  save: (span: Span) => void
  stop: () => void
}

/** A short piece's title, on its one line: it gives way before the time beside it (20 Nov, 320px: the time had been
 * cut, then shrank to an ellipsis while the title kept the room). */
const ONE_LINE_TITLE = { overflow: "hidden", textOverflow: "ellipsis", flexShrink: 100 } as const

/** A short piece's time, on its one line after the title. In a narrow column it gives way after the title, with an
 * ellipsis: it couldn't shrink, and the box cut it mid-letter ("9:30an", 20 Nov, 320px, 3 days). */
function Inline({ at, color, time }: { at: string; color: string; time?: Timing }) {
  if (time?.typing) return <TimeField time={time} />
  return (
    <span className="tnum" onDoubleClick={retype(time)} title={time && "Double-click to change the time"} style={{ flex: "0 1 auto", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontWeight: 400, color }}>
      {clock(at)}
    </span>
  )
}

/** A taller piece's time (and location), under the title: wrapping to the `lines` its box has left. */
function TimeLine({ color, time, lines, children }: { color: string; time?: Timing; lines: number; children: ReactNode }) {
  if (time?.typing) return <TimeField time={time} />
  return (
    <div className="tnum" data-lines={lines} style={{ fontSize: 11, color, ...clamped(lines) }}>
      <span onDoubleClick={retype(time)} title={time && "Double-click to change the time"}>
        {children}
      </span>
    </div>
  )
}

/** A double-click on a time opens it for typing, and not the event behind it. */
function retype(time?: Timing) {
  return time && ((e: React.MouseEvent) => (e.stopPropagation(), time.start()))
}

/** The time as text to type over: "10–11:30", "2pm-3pm", or a start alone that keeps the length. Return saves;
 * Escape or clicking away leaves it as it was. Red while it can't be read. */
function TimeField({ time }: { time: Timing }) {
  const [opened] = useState(() => rangeText(time.span))
  const [text, setText] = useState(opened)
  const typed = readTimeRange(text, time.span)
  const field = useRef<HTMLInputElement>(null)
  useLayoutEffect(() => {
    field.current?.focus()
    field.current?.select()
  }, [])
  const stop = (e: React.SyntheticEvent) => e.stopPropagation() // the box's own click, drag and Return
  return (
    <input
      ref={field}
      className="tnum"
      value={text}
      onChange={(e) => setText(e.target.value)}
      onPointerDown={stop}
      onClick={stop}
      onDoubleClick={stop}
      onBlur={time.stop}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.key === "Escape") time.stop()
        if (e.key !== "Enter" || !typed) return
        time.stop()
        if (text.trim() === opened) return // left as it opened: nothing to change (23 Dec, the audit)
        if (typed.start !== time.span.start || typed.end !== time.span.end) time.save(typed)
      }}
      aria-label="Time"
      aria-invalid={!typed}
      title={`Type a time, like ${clockSetting() === "24h" ? "10–11:30 or 15:00" : "10–11:30 or 3pm"}; Return saves, Escape doesn't`}
      style={{
        display: "block",
        flex: "none",
        width: 150,
        maxWidth: "100%",
        height: 18,
        margin: "1px 0",
        padding: "0 5px",
        border: "none",
        borderRadius: 4,
        outline: `1.5px solid ${typed ? "var(--color-accent)" : "var(--fr-now)"}`,
        background: "var(--color-surface)",
        color: "var(--color-text)",
        font: "inherit",
        fontSize: 11,
        fontWeight: 400,
        lineHeight: "18px",
        userSelect: "text",
      }}
    />
  )
}

export const LEFT_OUT: Record<string, string> = {
  calendar: "its calendar isn't counted",
  reminder: "a reminder that something is due",
  free: "marked free",
  filtered: "the filter's office hours",
  skipped: "you're not going",
  through: "you're working through it",
  paused: "a break pauses it",
}

export function GhostBox({ p }: { p: Placed<Block> }) {
  const { skinOf } = useLook()
  const s = skinOf("ghost", p.item.area, undefined, p.item.preset)
  return (
    <div
      style={{
        ...box(p),
        pointerEvents: "none",
        borderRadius: 6,
        background: s.bg,
        border: s.bd,
        color: s.fg,
        opacity: s.op,
        fontWeight: 500,
        overflow: "hidden",
        textOverflow: "ellipsis",
        whiteSpace: "nowrap",
      }}
    >
      {p.item.title}
    </div>
  )
}

/** A new or moved event, drafted in the drawer: dashed until it is saved. Its words as box() sizes them for its height,
 * as a ghost's are (24 Dec, the audit: a quarter hour's title was cut to a sliver), a short one's on their one line. */
export function DraftBox({ p, title }: { p: Placed<unknown>; title: string }) {
  return (
    <div
      style={{
        ...box(p),
        pointerEvents: "none",
        zIndex: 3,
        borderRadius: 6,
        fontWeight: 500,
        color: "var(--color-text)",
        background: "color-mix(in srgb, var(--color-accent) 8%, var(--color-surface))",
        border: "1.5px dashed var(--color-accent)",
        overflow: "hidden",
        ...(p.height < 30 ? { textOverflow: "ellipsis", whiteSpace: "nowrap" } : {}),
      }}
    >
      {title || "New event"}
    </div>
  )
}

/** Where a dragged block or a selection would land. */
export function DropPreview({ p, label, locked }: { p: Placed<unknown>; label: string; locked: boolean }) {
  return (
    <div
      style={{
        ...box(p),
        pointerEvents: "none",
        zIndex: 3,
        padding: "3px 8px",
        borderRadius: 6,
        fontSize: 11,
        color: "var(--color-accent-200)",
        background: "color-mix(in srgb, var(--color-accent) 12%, transparent)",
        border: `1px ${locked ? "solid" : "dashed"} var(--color-accent)`,
      }}
    >
      {label}
    </div>
  )
}

/** The evening's wind-down (the sleep margin) and the core of the night. */
export function SleepBand({ p, core }: { p: Placed<unknown>; core: boolean }) {
  return (
    <div
      data-night={core ? "core" : "margin"}
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        top: p.top * PX,
        height: p.height * PX,
        pointerEvents: "none",
        background: core
          ? "color-mix(in srgb, var(--color-bg) 55%, transparent)"
          : "color-mix(in srgb, var(--color-accent) 7%, transparent)",
        display: "flex",
        alignItems: "flex-end",
        padding: "3px 8px",
        fontSize: 11,
        color: "var(--color-accent-500)",
      }}
    >
      {!core && p.height >= 20 && "only if due"}
    </div>
  )
}

export function NowLine({ top, today }: { top: number; today: boolean }) {
  if (!today) {
    return <div style={{ position: "absolute", left: 0, right: 0, top, height: 1, background: "color-mix(in srgb, var(--fr-now) 22%, transparent)", pointerEvents: "none" }} />
  }
  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        top,
        height: 2,
        background: "var(--fr-now)",
        boxShadow: "0 0 calc(10px * var(--g-now)) calc(1px * var(--g-now)) var(--fr-now)",
        zIndex: 2,
        pointerEvents: "none",
      }}
    >
      <div style={{ position: "absolute", left: -4, top: -3, width: 8, height: 8, borderRadius: "50%", background: "var(--fr-now)" }} />
    </div>
  )
}
