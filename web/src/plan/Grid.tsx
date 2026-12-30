// The week and day grid (v22 Plan): day headers with the date, pace, a red count of the day's dues and overload, and
// whole-day events as bars under them (3 Nov); hour lines; the meals you ate, as done blocks (4 Nov); blocks, fixed items, ghosts and the wind-down; what you
// timed, when you did it, over the right of the column; drag to move, resize or select time. Settings → Appearance
// chooses the hours shown and whether a day's dues are the count or a lane down its column.

import { useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "react-router"
import { useEffect, useLayoutEffect, useRef, useState } from "react"
import type { Block, Item, Schemas } from "@/api/client"
import { type Drag, justDragged, minuteAt, selectionFrom, useDragging } from "@/components/calendar/useDrag"
import { useToast } from "@/components/Toasts"
import { nowMin, useClock, useElapsed } from "@/hooks/useClock"
import { retimeBlock, retimeEvent } from "@/hooks/useDrop"
import { useGhosts, useItems, useNow, useStatus } from "@/hooks/queries"
import { movedSince } from "@/lib/drag"
import { clock, hms, startWhen as when, weekday } from "@/lib/format"
import { type Axis, addDays, fitAxis, fromMin, hourMarks, layout, nowSpan, type Placed, type Span, toMin } from "@/lib/time"
import { useShell } from "@/shell/ShellContext"
import { useLook } from "@/theme/LookProvider"
import { draftAt, draftOf } from "@/shell/EventPane"
import { DueCount, dueBlock } from "./DueCount"
import { DueRow } from "./DueRow"
import { foundHref } from "@/todo/found"
import { useGlide } from "./glide"
import { useWhatIf, whatIf } from "@/whatif/store"
import { BlockBox, DraftBox, DropPreview, FixedBox, GhostBox, NowLine, PX, SleepBand } from "./Pieces"
import { type Over, roomAbove } from "./lines"
import { inARow, type Pick, pickOfBlock, pickOfEvent, picks, shifted, usePicks } from "./picks"
import { givesTimeToWork, holderOf, layers, sideBySide } from "./layers"
import { WholeDays } from "./WholeDays"
import { BreakRow } from "@/breaks/BreakRow"
import { useSwipe } from "@/phone/swipe"
import { drew, Reading, SoonInHours } from "./Loading"
import { useDrawn } from "./drawn"
import { useTried } from "./tried"
import { laneBox, LEAST_MIN, type Running, runningSpans, timerLanes } from "./timerLanes"
import { isWholeDay } from "./wholeDay"
import { dockRoom } from "@/now/dockRoom"
import { inSpan, spanDay, useSpan } from "@/breaks/daySpan"

interface Props {
  dates: string[]
  calendar: Schemas["CalendarOut"]
  plan: Schemas["PlanOut"]
  marginRight: number // room for the day view's aside or the to-do drawer
  onTurn?: (by: 1 | -1) => void // a finger across it: a page on or back (phone/swipe.ts)
  loading?: boolean // its days are on their way: shapes where things will be (Loading.tsx)
}

/** The block an open card is about, in a new plan: itself, or, moved by a replan, the same to-do's nearest to where it
 * was, of those still ahead (23 Dec, the audit: the card kept the old time, and "Pin here" pinned the work back to it).
 * Cut at now, its first piece keeps its key and is over: the card goes on with the rest, or, timed over with none left
 * there, to the next (24 Dec, the audit: after Start and Pause it stood on the hour just worked). Null when it has none
 * to go to: done, over already, or on a day that isn't shown. */
export function followed(was: Block, blocks: Block[], dates: string[], now: number): Block | null {
  const itself = blocks.find((b) => b.key === was.key)
  if (itself && (was.state || !itself.state)) return itself
  const its = blocks.filter((b) => b.item_id === was.item_id && !b.state)
  const rest = itself && its.find((b) => b.start === itself.end)
  if (rest) return rest
  if (itself && itself.state !== "timed") return itself // missed, done or deleted: its card says so, and what to do
  if (was.state || !dates.includes(was.start.slice(0, 10))) return itself ?? null
  const far = (b: Block) => Math.abs(toMin(b.start) - toMin(was.start))
  return its.filter((b) => toMin(b.end) > now).sort((a, b) => far(a) - far(b))[0] ?? itself ?? null
}

export function Grid({ dates, calendar, plan, marginRight, loading = false, onTurn }: Props) {
  const { drag, begin } = useDragging()
  const { today, selected, select, drawer, event, setEvent, way, layout: { phone } } = useShell()
  const swipe = useSwipe((by) => onTurn?.(by))
  // A way previewed stays for as long as its banner says so (23 Dec, the audit: a replan meanwhile cleared it and the
  // banner stayed over your own plan); one just picked, until the plan it makes.
  const coming = useGhosts().data ?? []
  const ghosts = way?.blocks ?? coming
  const nowData = useNow().data
  const current = nowData?.current?.key
  const status = useStatus().data
  const timer = status?.timer
  const elapsed = useElapsed(timer)
  const drift = timer ? elapsed - (timer.elapsed_s ?? 0) : 0 // seconds since the server said, for those alongside too
  const open = new Set((useItems().data ?? []).map((i) => i.id))
  const moved = useMoved(plan, dates.join())
  // What if: what the tried changes made, changed or deleted, and blocks' moves against your real plan.
  const { tried, lookOf, bringBack, openEvent } = useTried(plan)
  const trying = useWhatIf().on
  const retime = useRetime()
  // The block whose card is open, as the plan has it now: what you do in the card leaves it open, showing what changed
  // (12 Nov: "when i hit skip it, the sidebar shouldn't close")
  useEffect(() => {
    if (!selected?.key.startsWith("T")) return
    const fresh = followed(selected, plan.blocks ?? [], dates, nowMin())
    if (fresh && fresh !== selected && JSON.stringify(fresh) !== JSON.stringify(selected)) select(fresh)
  }, [plan.blocks]) // eslint-disable-line react-hooks/exhaustive-deps
  const stays = (f: Item) => !!f.gives_way_to || lookOf(f.id) === "gone"
  const letGo = (f: Item) => selected?.key === `F${f.id}` && select(null) // its popover would act on where it was
  // Several picked with ⌘ or Shift (plan/picks.ts): drawn as selected, and dragged together.
  const picked = usePicks()
  const pickedKeys = new Set(picked.map((p) => p.key))
  const multi = (e?: React.MouseEvent) => !!e && (e.metaKey || e.ctrlKey || e.shiftKey)
  const now = useClock()
  // Today's column is the calendar's date, turning at midnight; planning's day runs on to your day start (15 Nov)
  const dated = fromMin(now).slice(0, 10)
  const { look } = useLook()
  const allDay24 = look.hours === "All day"
  // The due row under the dates (plan/DueRow.tsx) steps aside while the to-do drawer is out: the full list is showing.
  const lanes = look.deadlines === "Lanes" && !drawer
  const timed = plan.fixed.filter((f): f is Item & { start: string; end: string } => !!f.start && !!f.end)
  // A birthday or holiday spans whole days: a bar under the day headers, not a column-high block.
  const allDay = timed.filter(isWholeDay)
  const fixed = timed.filter((f) => !allDay.includes(f)) // what you toggled off is already gone (plan/shown.ts)
  // An optional event the plan gives to work is one you're skipping: it sits behind, full width, out of the way of
  // the events beside it, rather than take a column from them (27 Oct).
  // One you said you're not going to goes behind everything, faint, across the column (plan/layers.ts).
  const { notGoing, going, proposed: skipped } = layers(fixed)
  // An event whose time is for a task, by the task: its blocks in that time are drawn inside it (planner/holds.py).
  // Every event holding a to-do, not one a to-do: a to-do held on two days is in each day's event (plan/layers.ts).
  const heldIn = (b: Block) => holderOf(fixed, b)?.title
  // What was selected, picked too on the first ⌘-click, as the to-do list does.
  const selectedPick = (): Pick | null => {
    const found = selected?.key.startsWith("F") ? fixed.find((f) => f.id === selected.item_id) : undefined
    return found ? pickOfEvent(found) : selected?.key.startsWith("T") ? pickOfBlock(selected) : null
  }
  const navigate = useNavigate()
  const onBreak = new Map(calendar.days.filter((d) => d.vacation).map((d) => [d.date, d.vacation as NonNullable<(typeof d)["vacation"]>]))
  // Which blocks, sittings and meals are drawn (plan/drawn.ts), laid out together, side by side where they overlap,
  // rather than one drawn over the other.
  const { blocks: shown, sessions, meals } = useDrawn(plan, onBreak)
  const eatingKeys = new Set(meals.filter((m) => m.eating).map((m) => m.block.key))
  const mealBlocks = meals.map((m) => m.block)
  // What you're timing, from when you started to now, laid out with the blocks, sittings and meals of its hours, side
  // by side (11 Dec, the user: "i did some chem prep, then got breakfast ... none of that shows cuz the current timinig
  // is overshadowwing all of that"): drawn over the column, it hid them.
  const running = runningSpans(timerLanes(timer && nowData?.current_source === "timer" ? { key: "main", title: nowData.current?.title ?? "", seconds: elapsed } : null, status?.alongside ?? [], drift), now)
  // From the wake time to core sleep, stretched for anything earlier or later on these days.
  const axis: Axis = allDay24 ? { startMin: 0, endMin: 1440 } : fitAxis({ startMin: calendar.axis_start_min, endMin: calendar.axis_end_min }, [...fixed, ...plan.blocks, ...sessions, ...mealBlocks, ...running, ...nowSpan(now, dated, dates)], dates)
  useEffect(() => {
    if (!loading && !allDay24) drew({ startMin: axis.startMin, endMin: axis.endMin })
  }, [loading, allDay24, axis.startMin, axis.endMin])
  const panel = useRef<HTMLDivElement>(null)
  useGlide(panel, plan, dates.join())
  // All 24 hours open at the wake time, as a paper calendar opens at the morning.
  useLayoutEffect(() => {
    if (allDay24 && panel.current) panel.current.scrollTop = Math.max(0, calendar.axis_start_min - 30) * PX
  }, [allDay24, calendar.axis_start_min])
  const height = (axis.endMin - axis.startMin) * PX
  const days = new Map(calendar.days.map((d) => [d.date, d]))
  const planned = new Set(plan.blocks.map((b) => b.key))
  const news = ghosts.filter((g) => !planned.has(g.key))
  // The same time of day in every column: strong on today, faint on the others.
  const nowAt = now - toMin(dated) - axis.startMin
  // The day headers' hours: the server's, the one number every page reads (work over midnight counts on each side
  // of it; 23 Nov, the agreement check: worked out here, a header said "0.5 h over" of a day the rest counted at its
  // usual hours)
  const hours = plan.day_hours
  const cols = `52px repeat(${dates.length}, minmax(0,1fr))`
  return (
    <div
      ref={panel}
      {...(onTurn ? swipe : {})}
      className="fr-panel"
      data-tour={loading ? undefined : "calendar"}
      aria-busy={loading}
      // What if: the week framed in the accent while it shows changes not made, as Docs frames a suggestion.
      // A finger across is the page's: left to the browser, it takes it for a scroll, and an empty hour didn't turn the day.
      style={{ overflowY: "auto", position: "relative", marginRight, touchAction: onTurn && "pan-y pinch-zoom", ...(trying ? { boxShadow: "inset 0 0 0 2px color-mix(in srgb, var(--color-accent) 55%, transparent)" } : {}) }}
    >
      <div style={{ position: "sticky", top: 0, zIndex: 4, display: "grid", gridTemplateColumns: cols, background: "var(--color-surface)" }}>
        {!(phone && dates.length === 1) && <div />}
        {!(phone && dates.length === 1) && dates.map((date) => ( // a phone's one day is headed above (phone/PlanHead.tsx)
          <DayHead key={date} date={date} day={days.get(date)} hours={hours[date] ?? 0} isToday={date === dated} dues={lanes ? [] : calendar.dues} />
        ))}
        <WholeDays events={allDay} dates={dates} plan={plan} />
        <BreakRow days={calendar.days} dates={dates} />
        {lanes && <DueRow dues={calendar.dues} dates={dates} cols={cols} />}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: cols, padding: `10px 0 ${dockRoom(150)}`, pointerEvents: loading ? "none" : undefined }}>
        <div style={{ position: "relative", height }}>
          {hourMarks(axis).map((m) => (
            <div key={m.top} className="tnum" style={{ position: "absolute", right: 10, top: m.top * PX, transform: "translateY(-50%)", fontSize: 11, color: "var(--color-neutral-500)" }}>
              {m.label}
            </div>
          ))}
        </div>
        {dates.map((date, column) => {
          // An event you're going to, under the work; one you're skipping (or that work takes), over it, at the side,
          // where it can still be clicked to go after all (30 Oct)
          const fixedBox = (p: Placed<Item & { start: string; end: string }>, aside = false, over: Over[] = []) => {
            // one just added, drawn until the plan has it, isn't Friday's yet: nothing to open or move (24 Dec, the
            // audit: every change to it was refused, also once it was there)
            const adding = p.item.id < 0 && whatIf.madeBy(p.item.id) === null
            const held = adding || stays(p.item)
            return (
            <FixedBox
              aside={aside}
              room={aside ? undefined : roomAbove(p, over)}
              key={`f${p.item.id}`}
              p={p}
              tried={lookOf(p.item.id)}
              picked={pickedKeys.has(`F${p.item.id}`)}
              onOpen={(e) =>
                adding || justDragged()
                  ? undefined
                  : multi(e) && !tried && p.item.event_kind !== "shove"
                  ? (picks.toggle(pickOfEvent(p.item), selectedPick()), select(null))
                  : (picks.clear(), openEvent(p.item))
              }
              onEdit={adding || p.item.event_kind === "shove" ? undefined : () => (select(null), setEvent(draftOf(p.item)))}
              retime={adding ? undefined : { begin: () => select(null), save: (span) => retime.event(p.item, span) }}
              // It moves, and its edges stretch it, as a block's do (29 Oct); a picked one takes the others picked
              // with it. One skipped for work, or deleted in What if, stays put.
              onGrab={
                held
                  ? undefined
                  : (e) => (letGo(p.item), begin(e, { ...grabbedEvent(p.item, "move", minuteAt(e)), group: pickedKeys.has(`F${p.item.id}`) && picked.length > 1 }))
              }
              onResize={held ? undefined : (e, edge) => (letGo(p.item), begin(e, grabbedEvent(p.item, edge === "top" ? "resize-top" : "resize", minuteAt(e))))}
            />
            )
          }
          // A dashed event, which lets work over it, beside the work rather than under it (plan/layers.ts)
          // a held block over its event, in the event's column, whatever is beside it (plan/layers.ts)
          const placed = sideBySide(going, [...shown, ...sessions, ...mealBlocks, ...running] as (Block | Running)[], date, axis, givesTimeToWork, (b) => holderOf(going, b))
          const timing = placed.blocks.filter((p): p is Placed<Running> => "timer" in p.item)
          const work = placed.blocks.filter((p): p is Placed<Block> => !("timer" in p.item))
          // what's drawn over an event: its words stop above them (lines.roomAbove)
          const coverings: Over[] = placed.blocks.map((b) => ({ top: b.top, from: b.column / b.columns, to: (b.column + 1) / b.columns }))
          return (
            <div
              key={date}
              data-top-min={loading ? undefined : toMin(date) + axis.startMin} // nothing is dropped or made on hours not read yet
              onPointerDown={(e) => {
                if (e.target !== e.currentTarget) return
                begin(e, { ...selectionFrom(minuteAt(e)), itemId: null, blockKey: null, title: "" })
              }}
              onDoubleClick={(e) => {
                // Empty time, double-clicked: a new event there, drafted in the drawer (personal's way).
                if (e.target !== e.currentTarget) return
                const at = Math.floor(minuteAtMouse(e) / 15) * 15
                setEvent(draftAt(fromMin(at)))
              }}
              className={onBreak.has(date) ? "fr-break-day" : undefined}
              style={{
                position: "relative",
                height,
                touchAction: "pan-y" /* a finger scrolls the day; held still, it picks up (useDrag) */,
                backgroundImage: `repeating-linear-gradient(to bottom, color-mix(in srgb, var(--color-text) 5%, transparent) 0 1px, transparent 1px ${60 * PX}px)`,
                backgroundPositionY: `${((60 - (axis.startMin % 60)) % 60) * PX}px`,
                boxShadow: "inset 1px 0 0 color-mix(in srgb, var(--color-text) 5%, transparent)",
              }}
            >
              {loading && <SoonInHours column={column} />}
              {/* a break's nights aren't planned, unless it keeps your sleep schedule */}
              {(!onBreak.has(date) || onBreak.get(date)?.keep_sleep) && <Nights date={date} days={days} axis={axis} />}
              {layout(notGoing, date, axis).map((p) => fixedBox(p))}
              {placed.events.map((p) => fixedBox(p, false, coverings))}
              {event && !event.allDay && !loading && layout([event], date, axis).map((p) => <DraftBox key="draft" p={p} title={event.title} />)}
              {work.map((p) =>
                p.item.key.startsWith("M") ? (
                  // A meal you ate: a done Lunch where you had it, opening Insights → Meals to change it.
                  <BlockBox
                    key={p.item.key}
                    p={p}
                    isCur={eatingKeys.has(p.item.key)}
                    selected={false}
                    done={!eatingKeys.has(p.item.key)}
                    look={eatingKeys.has(p.item.key) ? "sitting" : undefined}
                    today={today}
                    onOpen={() => !justDragged() && navigate("/insights?tab=meals")}
                    onGrab={() => {}}
                    onResize={() => {}}
                  />
                ) : (
                <BlockBox
                  key={p.item.key}
                  p={p}
                  isCur={p.item.key === current}
                  selected={p.item.key === selected?.key || pickedKeys.has(p.item.key)}
                  done={p.item.state === "done" || (toMin(p.item.end) <= now && !open.has(p.item.item_id))}
                  look={p.item.key.startsWith("S") ? "sitting" : p.item.state === "missed" ? "missed" : undefined}
                  movedFrom={(tried?.moved ?? moved).get(p.item.key)}
                  inside={heldIn(p.item)}
                  tried={lookOf(p.item.item_id)}
                  today={today}
                  onOpen={(e) => {
                    if (justDragged()) return
                    const pickable = p.item.key.startsWith("T") && p.item.state !== "missed" && p.item.state !== "done"
                    if (multi(e) && pickable) return (picks.toggle(pickOfBlock(p.item), selectedPick()), select(null))
                    picks.clear()
                    if (lookOf(p.item.item_id) === "gone") return bringBack(p.item.item_id) // as a deleted event's press does
                    select(p.item)
                  }}
                  // A selected block let go of, as retyping its time does: its popover would act on where it was. A
                  // picked one takes the others picked with it.
                  onGrab={(e) => (p.item.key === selected?.key && select(null), begin(e, { ...grabbed(p.item, "move", minuteAt(e)), group: pickedKeys.has(p.item.key) && picked.length > 1 }))}
                  onResize={(e, edge) => (p.item.key === selected?.key && select(null), begin(e, grabbed(p.item, edge === "top" ? "resize-top" : "resize", minuteAt(e))))}
                  retime={{ begin: () => select(null), save: (span) => retime.block(p.item, span) }}
                  onEdit={p.item.item_id ? () => (select(null), picks.clear(), navigate(foundHref(p.item.item_id))) : undefined}
                />
                ),
              )}
              {layout(skipped, date, axis).map((p) => fixedBox(p, true))}
              {layout(news, date, axis).map((p) => (
                <GhostBox key={`g${p.item.key}`} p={p} />
              ))}
              {drag?.moved && drag.at && drag.over === "calendar" && (drag.group || drag.rows ? <GroupPreview drag={drag} list={picked} date={date} axis={axis} /> : <Preview drag={drag} date={date} axis={axis} today={today} />)}
              {/* in every day it spans: begun before midnight, yesterday's column shows its part too */}
              {timing.map((p) => (
                <TimerBox key={p.item.key} title={p.item.timer.title} top={p.top * PX} seconds={p.item.timer.seconds} shown={p.height} lane={p.column} lanes={p.columns} />
              ))}
              {nowAt >= 0 && nowAt <= axis.endMin - axis.startMin && <NowLine top={nowAt * PX} today={date === dated} />}
            </div>
          )
        })}
      </div>
      {loading && <Reading key={dates[0]} what={dates.length === 1 ? "day" : dates.length === 7 ? "week" : "days"} />}
    </div>
  )
}

const TWO_LINES = 42 // px: two lines of 12px type and the box's padding

/** What you're timing, from when you started to now: drawn from the timer itself, so it shows even when the plan
 * has no quarter hour for it (a few minutes before class). */
function TimerBox({ title, top, seconds, shown, lane, lanes }: { title: string; top: number; seconds: number; shown: number; lane: number; lanes: number }) {
  const height = Math.max(LEAST_MIN, shown) * PX // the minutes of it in this column
  const under = lanes > 1 && height >= TWO_LINES // in part of the column its time left no room for a title beside it
  return (
    <div
      style={{
        position: "absolute",
        ...laneBox(lane, lanes),
        top,
        height,
        zIndex: 1,
        pointerEvents: "none",
        borderRadius: 6,
        padding: "3px 8px",
        fontSize: 12,
        fontWeight: 500,
        overflow: "hidden",
        whiteSpace: "nowrap",
        color: "var(--color-accent-200)",
        background: "color-mix(in srgb, var(--color-accent) 16%, var(--color-surface))",
        boxShadow: "inset 0 0 0 1px color-mix(in srgb, var(--color-accent) 55%, transparent)",
      }}
    >
      {/* a long title ends in an ellipsis, so its time always shows (23 Dec, the audit: a narrow column cut both) */}
      <span data-timer-lane={lane} style={{ display: "flex", flexDirection: under ? "column" : "row" }}>
        <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>● {title}</span>
        <span className="tnum" style={{ flex: "none", whiteSpace: "pre" }}>{under ? hms(seconds) : ` · ${hms(seconds)}`}</span>
      </span>
    </div>
  )
}

/** How far a day's work runs over its hours. */
function Over({ day, hours }: { day?: Schemas["CalendarDay"]; hours: number }) {
  const over = day ? hours - day.cap_hours : 0
  if (over <= 0.05) return null
  return (
    <span className="fr-tag warn" style={{ flex: "none", maxWidth: "100%", minWidth: 0, alignSelf: "flex-start" }} title={`${hours.toFixed(1)} h planned of ${day?.cap_hours} h`}>
      <i className="ph ph-warning" style={{ fontSize: 11 }} />
      {over.toFixed(1)} h over
    </span>
  )
}

/** What a day's header says beside its date, where the date is said elsewhere (a phone's, phone/PlanHead.tsx). */
export function DayMarks({ date, day, hours, dues }: { date: string; day?: Schemas["CalendarDay"]; hours: number; dues: Schemas["DueMarker"][] }) {
  const { select } = useShell()
  return (
    <>
      {day?.pace && <span style={{ fontSize: 11, color: "var(--color-accent-300)" }}>{day.pace}</span>}
      <DueCount dues={dues.filter((d) => d.due.startsWith(date))} onPick={(d) => select(dueBlock(d))} />
      <Over day={day} hours={hours} />
    </>
  )
}

function DayHead(props: {
  date: string
  day?: Schemas["CalendarDay"]
  hours: number
  isToday: boolean
  dues: Schemas["DueMarker"][]
}) {
  const { date, day, hours, isToday, dues } = props
  const { select } = useShell()
  const { drag } = useDragging()
  const target = !!drag?.moved && drag.over === "day" && drag.day === date
  const spanned = inSpan(useSpan(), date) // dragged across, to make a break (breaks/daySpan)
  const mine = dues.filter((d) => d.due.startsWith(date))
  const big = { fontSize: 28, lineHeight: 0.95 }
  return (
    // The header is the day's all-day row: a task dropped here is due that day.
    <div data-drop-day={date} {...spanDay(date)} data-spanned={spanned ? "" : undefined} style={{ padding: "12px 10px 10px", display: "flex", flexDirection: "column", gap: 6, position: "relative", minWidth: 0, userSelect: "none", background: target ? "color-mix(in srgb, var(--color-accent) 12%, transparent)" : spanned ? "color-mix(in srgb, var(--fr-break) 26%, transparent)" : undefined }}>
      {/* the date's line wraps rather than run into the next day (3 Nov: "formatting issues with the hour going into
          the next day"); no hours count here any more, its overload is said below */}
      <div style={{ display: "flex", alignItems: "baseline", flexWrap: "wrap", gap: "4px 8px", minWidth: 0, whiteSpace: "nowrap" }}>
        <span
          className="fr-h tnum"
          style={isToday ? { ...big, color: "var(--color-accent-200)", textShadow: "0 0 calc(18px * var(--g-today)) var(--color-accent)" } : big}
        >
          {Number(date.slice(8, 10))}
        </span>
        <span style={{ color: isToday ? "var(--color-accent-300)" : "var(--color-neutral-400)" }}>{weekday(date)}</span>
        {day?.pace && <span style={{ fontSize: 11, color: "var(--color-accent-300)" }}>{day.pace}</span>}
        <DueCount dues={mine} onPick={(d) => select(dueBlock(d))} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 3, minWidth: 0 }}>
        <Over day={day} hours={hours} />
      </div>
      {isToday && (
        <div
          style={{
            position: "absolute",
            left: 10,
            right: 10,
            bottom: 0,
            height: 2,
            borderRadius: 1,
            background: "var(--color-accent)",
            boxShadow: "0 0 calc(12px * var(--g-today)) calc(1px * var(--g-today)) var(--color-accent)",
          }}
        />
      )}
    </div>
  )
}


function Nights({ date, days, axis }: { date: string; days: Map<string, Schemas["CalendarDay"]>; axis: Axis }) {
  const nights = [days.get(addDays(date, -1)), days.get(date)].filter((n) => n !== undefined)
  return (
    <>
      {layout(nights.map((n) => ({ start: n.bedtime, end: n.core })), date, axis).map((p) => (
        <SleepBand key={`m${p.top}`} p={p} core={false} />
      ))}
      {layout(nights.map((n) => ({ start: n.core, end: n.wake })), date, axis).map((p) => (
        <SleepBand key={`c${p.top}`} p={p} core />
      ))}
    </>
  )
}

/** The minute under a mouse event, as `minuteAt` reads a pointer event. */
function minuteAtMouse(e: React.MouseEvent): number {
  const top = Number((e.currentTarget as HTMLElement).dataset.topMin)
  return top + (e.clientY - e.currentTarget.getBoundingClientRect().top) / PX
}

function grabbedEvent(event: Item & { start: string; end: string }, kind: "move" | "resize" | "resize-top", minute: number) {
  const start = toMin(event.start)
  return { kind, start, end: toMin(event.end), grab: minute - start, itemId: event.id, blockKey: null, title: event.title, event: true }
}

function grabbed(block: Block, kind: "move" | "resize" | "resize-top", minute: number) {
  const start = toMin(block.start)
  return { kind, start, end: toMin(block.end), grab: minute - start, itemId: block.item_id, blockKey: block.key, title: block.title }
}

function Preview({ drag, date, axis, today }: { drag: Drag; date: string; axis: Axis; today: string }) {
  if (!drag.at) return null
  const span = { start: fromMin(drag.at.start), end: fromMin(drag.at.end) }
  const locked = drag.locked && !drag.event // an event isn't pinned: Shift changes nothing
  const label = `${drag.title} ${when(span.start, today)}–${clock(span.end)}${locked ? " · locked" : ""}`
  return (
    <>
      {layout([span], date, axis).map((p) => (
        <DropPreview key={p.top} p={p} label={label} locked={locked} />
      ))}
    </>
  )
}

/** Where each picked block and event would land, dragged together. */
function GroupPreview({ drag, list, date, axis }: { drag: Drag; list: Pick[]; date: string; axis: Axis }) {
  if (!drag.at) return null
  const spans = drag.rows ? inARow(drag.rows, drag.at.start) : shifted(list, drag.at.start - drag.start)
  return (
    <>
      {spans.flatMap((s) =>
        layout([s], date, axis).map((p) => <DropPreview key={`${s.key}${p.top}`} p={p} label={`${s.title} ${clock(s.start)}–${clock(s.end)}`} locked={drag.locked} />),
      )}
    </>
  )
}

/** A time typed over a box on the grid (Pieces' TimeField). An event is saved as the drawer saves it: this time only,
 * for a repeat, and back to its calendar if it saves there. A block is pinned there as dragging it there pins it,
 * and a new length changes a fixed-length item's length, as resizing it does. */
function useRetime() {
  const client = useQueryClient()
  const toast = useToast()
  return {
    event: (item: Item, span: Span) => retimeEvent(client, toast, item.id, item.title, span),
    block: (block: Block, span: Span) => void retimeBlock(client, toast, { key: block.key, itemId: block.item_id, start: block.start, end: block.end }, span, block.pinned === "locked" ? "locked" : "preferred"),
  }
}

/** Blocks a new plan moved, each with where it was, for ten seconds: a to-do's first block still ahead, if it's
 * somewhere else than its first still ahead in the plan before. By what's ahead now in both, so one that has begun or is
 * over, which "Friday's past plan" off leaves out, isn't taken for moved; and only against the same days (24 Dec, the
 * audit: each session begun or ended said "moved from", and so did another week's blocks). */
function useMoved(plan: Schemas["PlanOut"], place: string): Map<string, string> {
  const seen = useRef<{ planId: number | null; place: string; blocks: Block[] } | null>(null)
  const [moved, setMoved] = useState(new Map<string, string>())
  // the ten seconds run on whatever plan objects come in meanwhile (a patch drawn or dropped, What if): only a new
  // plan restarts them (the audit, 31 Oct: captions stuck when a same-plan update cleared the timer)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  useEffect(() => {
    const before = seen.current
    seen.current = { planId: plan.plan_id, place, blocks: plan.blocks }
    const elsewhere = before?.place !== place
    if (!before || (!elsewhere && before.planId === plan.plan_id)) return
    clearTimeout(timer.current)
    if (elsewhere) return setMoved(new Map())
    const now = nowMin()
    const ahead = firstAhead(plan.blocks, now)
    const from = movedSince(starts(firstAhead(before.blocks, now)), starts(ahead))
    setMoved(new Map([...from].map(([item, start]) => [(ahead.get(item) as Block).key, start])))
    timer.current = setTimeout(() => setMoved(new Map()), 10_000)
  }, [plan, place])
  return moved
}

/** Each to-do's first block still to begin. */
function firstAhead(blocks: Block[], now: number): Map<number, Block> {
  const first = new Map<number, Block>()
  for (const b of blocks) {
    const soonest = first.get(b.item_id)
    if (!b.state && toMin(b.start) > now && (!soonest || b.start < soonest.start)) first.set(b.item_id, b)
  }
  return first
}
const starts = (blocks: Map<number, Block>) => new Map([...blocks].map(([item, b]) => [item, b.start]))
