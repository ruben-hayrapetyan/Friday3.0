// The Now dock (v22): what you're doing right now. Timing something: the seconds ticking, how long the plan gives
// it and what's next, with Done, Pause, Switch and more. In a planned block: Start and Done (no More time). In a
// class:
// the class. Free: how long, what's next, and the best things to start, one tap each. The timer is an overlay on
// the plan, never a change to it (DESIGN §8), so Start and Pause move nothing on the calendar. With sleep tracking on
// (Settings → Schedule), a slim row on top offers the tap that fits the hour: I'm up, Ready to work, Done with work
// (with Going to bed beside it, for a night you go straight to bed), then Going to bed; with
// meal tracking on, another offers Eating now around a mealtime (or Skip), and Done eating while you eat. Napping, a
// row says since when, with I'm up; More and free time offer a nap and a snack (`breaks.ts`). Timing more than one
// thing at once (2 Nov: "working on two things at once even if friday didn't originally plan to"; up to 3), each is a
// whole card of its own, side by side in the order they were started, none of them a slim "also" row (16 Dec, the
// user: "if there are concurrent timers for both to look equally as important being timed"); "Do something else"
// offers starting one alongside.
//
// Minimal (Settings → Appearance) is the one-line pill its card draws (15 Nov: it was the full bar, narrower): a dot,
// what's on or what's free, and its main round actions. A tap opens the full bar, every row above; it folds back on
// a tap of the title or once what's on changes (an action taken). A sleep or meal tap waiting, or a second timer, is a
// small mark on the pill.

import { type KeyboardEvent, useEffect, useState } from "react"
import { useNavigate } from "react-router"
import type { Block, Item, Schemas } from "@/api/client"
import { Icon } from "@/components/fr/controls"
import { useCommand } from "@/hooks/useCommand"
import { nowMin, sittingOf, useClock, useElapsed } from "@/hooks/useClock"
import { EstimateNudge } from "@/components/EstimateNudge"
import { TimeInput } from "@/components/fr/TimeInput"
import { spanOn } from "@/lib/ampm"
import { useItem, useMeals, useNow, useSleep, useStatus } from "@/hooks/queries"
import { clock, dur, hms, span, startWhen as when } from "@/lib/format"
import { fromMin, toMin } from "@/lib/time"
import { fridays, underWay } from "@/lib/whatsLeft"
import { useLook } from "@/theme/LookProvider"
import { useBreakDay } from "@/breaks/BreakDay"
import { BREAK_ICON, things } from "@/breaks/words"
import { useShell } from "@/shell/ShellContext"
import { useBreaks } from "./breaks"
import { mealLabel } from "@/body/mealNames"
import { covered, DOCK_VAR } from "./dockRoom"
import { type Running, runningNow } from "./running"
import { eventLine, type Line, taskLine } from "./lineShare"

type Menu = "time" | "more" | "swap" | null
type Fit = { item_id: number; title: string; minutes: number }

/** Whether the bar's main row shows: on a break day there are no planned times (breaks/), so only what you're timing
 * or an event you're in has one; the break's own row says the rest. */
export function nowRow({ onBreak, timing, inEvent }: { onBreak: boolean; timing: boolean; inEvent: boolean }): boolean {
  return !onBreak || timing || inEvent
}

export function Dock() {
  const box = useDockCover()
  const now = useNow().data
  const status = useStatus().data
  const timer = status?.timer ?? null
  const alongside = status?.alongside ?? []
  const today = fromMin(useClock()).slice(0, 10)
  const { look, color } = useLook()
  const [menu, setMenu] = useState<Menu>(null)
  const [menuFor, setMenuFor] = useState<number | null>(null) // which timer's card the menu opened from, timing several
  const toggle = (m: Exclude<Menu, null>) => setMenu(menu === m ? null : m)
  const toggleFor = (m: Exclude<Menu, null>, id: number) => (menu === m && menuFor === id ? setMenu(null) : (setMenu(m), setMenuFor(id)))
  const { today: planningDay, layout } = useShell()
  const onBreak = !!useBreakDay(planningDay).data?.vacation
  const sleep = useSleep().data
  const meals = useMeals().data
  const [opened, setOpened] = useState(false)
  // What the bar shows: when it changes (Start, Done, Pause, a tap on the sleep or meal row, the next block), an
  // opened Minimal bar folds back to its pill.
  const shows = [now?.current?.key, now?.current_source, timer?.item_id, alongside.length, sleep?.next, !!sleep?.napping, meals?.next, !!meals?.eating].join("|")
  useEffect(() => (setOpened(false), setMenu(null)), [shows])
  if (!now) return null
  const cur = now.current
  const next = now.next ? `${now.next.title} ${when(now.next.start, today)}` : "nothing else today"
  const minimal = look.dockStyle === "Minimal" || layout.phone // a phone has room for the pill
  const pill = minimal && !opened
  const fold = minimal ? () => (setOpened(false), setMenu(null)) : undefined
  const timing = !!cur && !!timer && timer.item_id === cur.item_id
  const work = !!cur && !cur.fixed
  const room = "100% - var(--fr-side) - var(--fr-drawer) - 12px" // beside the sidebar and any drawer (Shell's variables)
  // a tap waiting on the sleep or meal row, or another timer: a mark on the pill, so the pill is never all there is
  // Two or more going at once (timers, a meal): side by side on the pill, which widens for them (21 Nov)
  const running = runningNow(status, meals)
  const several = running.length > 1
  const timers = timersInOrder(status)
  const sideBySide = timers.length > 1
  const waiting = [
    ...(sleep?.on && sleep.napping ? ["bed"] : sleep?.on && sleep.next ? [TAPS[sleep.next].icon] : []),
    ...(meals?.on && (meals.eating || meals.next) && !(several && meals.eating) ? [MEAL_ICON[meals.eating?.kind ?? meals.next ?? "snack"] ?? "fork-knife"] : []),
  ]
  return (
    <div
      ref={box}
      className="fr-float"
      data-tour="now"
      data-pill={pill ? "" : undefined}
      style={{
        position: "absolute",
        left: layout.phone ? "50%" : `calc(var(--fr-side) + (${room}) / 2)`,
        bottom: "calc(var(--fr-tabs, 6px) + 12px)", // above a phone's tabs
        transform: "translateX(-50%)",
        width: `min(${pill ? (several ? 640 : 440) : sideBySide ? timers.length * 400 : 780}px, ${layout.phone ? "100% - 24px" : `calc(${room} - 16px)`})`,
        zIndex: 8,
        borderRadius: pill ? 999 : "var(--radius-lg)",
        overflow: "hidden",
      }}
    >
      {pill ? (
        <Pill now={now} cur={cur} timing={timing} timer={timing ? timer : null} dot={cur ? color(cur.area, cur.preset) : "var(--color-neutral-500)"} today={today} marks={waiting} alongside={alongside.length} running={several ? running : null} phone={layout.phone} onOpen={() => setOpened(true)} />
      ) : (
        <>
          {sideBySide
            ? menu === "more" && menuFor != null && <MoreMenu itemId={menuFor} onSwitch={() => setMenu("swap")} onClose={() => setMenu(null)} />
            : work && menu === "more" && <MoreMenu itemId={cur.item_id} onSwitch={() => setMenu("swap")} onClose={() => setMenu(null)} />}
          <BreakTap />
          <SleepTap />
          <MealTap />
          {sideBySide ? (
            <SideBySide timers={timers} next={next} menu={menu} menuFor={menuFor} onMenu={toggleFor} onFold={fold} />
          ) : !nowRow({ onBreak, timing: !!timer, inEvent: !!cur?.fixed }) ? null : cur && timing && timer ? (
            <Timing key={sittingOf(timer)} cur={cur} timer={timer} next={next} nextAt={now.next?.start ?? null} thenSame={!!now.then_same} dot={color(cur.area, cur.preset)} menu={menu} onMenu={toggle} onFold={fold} />
          ) : cur?.fixed ? (
            <InEvent cur={cur} next={next} dot={color(cur.area, cur.preset)} onFold={fold} />
          ) : cur ? (
            <On cur={cur} next={next} dot={color(cur.area, cur.preset)} menu={menu} onMenu={toggle} onFold={fold} />
          ) : (
            <Free {...freeLine(now)} gap={now.gap_minutes} fits={now.fits} today={today} onFold={fold} />
          )}
          {(work || sideBySide) && menu === "swap" && <Swaps options={now.swaps} timing={!!timer} from={sideBySide ? timers.find((t) => t.item_id === menuFor) : undefined} onClose={() => setMenu(null)} />}
        </>
      )}
    </div>
  )
}

/** Minimal's pill: the dot, what's on (or free), and its main round actions; the rest is a tap away. */
function Pill({ now, cur, timing, timer, dot, today, marks, alongside, running, phone, onOpen }: { phone: boolean; now: Schemas["NowOut"]; cur: Block | null | undefined; timing: boolean; timer: Schemas["TimerOut"] | null; dot: string; today: string; marks: string[]; alongside: number; running: Running[] | null; onOpen: () => void }) {
  const seconds = useElapsed(timer)
  const nowMin = useClock()
  const pause = useCommand("stop", { label: (o) => o.result.message ?? "Paused" })
  const finish = useCommand("stop", { label: (o) => o.result.message ?? "Done" })
  const start = useCommand("start", { label: (o) => o.result.message ?? "Timing" })
  const done = useCommand("done", { label: () => `${cur?.title}: done` })
  const worked = useItem(cur && !cur.fixed && !timing ? cur.item_id : null).data?.item.done_min ?? 0
  const fit = now.fits[0]
  const until = freeLine(now).until // as the opened bar says it (23 Dec, the audit: the next thing's time, past a hidden calendar's)
  const title = cur ? cur.title : until ? `Free until ${when(until, today)}` : "Free for the rest of today"
  const free = freeLine(now).next
  // on a phone a line of its own under the name, as drawn (25 Dec): there's no room beside it
  const aside = timing ? (phone ? `Timing · ${hms(seconds)}` : hms(seconds)) : cur?.fixed ? `until ${clock(cur.end)}` : cur ? (phone ? `Now, until ${clock(cur.end)}` : `${span(toMin(cur.end) - nowMin)} left`) : phone && free ? `then ${free}` : ""
  const size = phone ? 40 : 32
  const round = { width: size, height: size, borderRadius: "50%", boxShadow: "none", flex: "none" } as const
  if (running) return <PillOfSeveral running={running} dot={dot} marks={marks} round={round} onOpen={onOpen} />
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 6, padding: "5px 6px 5px 6px" }}>
      <button className="fr-plain" onClick={onOpen} aria-expanded={false} aria-label={`Open the Now bar: ${title}`} title="Open the Now bar" style={{ flex: 1, minWidth: 0, display: "flex", alignItems: "center", gap: 8, padding: "4px 8px 4px 10px", textAlign: "left", borderRadius: 999 }}>
        {timing ? <Pulse color={dot} /> : <span style={{ flex: "none", width: 7, height: 7, borderRadius: "50%", background: dot }} />}
        <span style={{ flex: "0 1 auto", minWidth: 0, display: "flex", ...(phone ? { flexDirection: "column", gap: 3 } : { alignItems: "center", gap: 8 }) }}>
          <span className="fr-h" style={{ fontSize: 15, lineHeight: 1.1, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", minWidth: 0 }}>
            {title}
          </span>
          {aside && (
            <span className="tnum" style={{ flex: "none", fontSize: 12, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", color: timing ? "var(--color-accent-200)" : "var(--color-neutral-400)" }}>
              {aside}
            </span>
          )}
        </span>
        <span style={{ flex: 1 }} />
        {marks.map((icon) => (
          <Icon key={icon} name={icon} size={13} style={{ flex: "none", color: "var(--color-accent-300)" }} />
        ))}
        {alongside > 0 && (
          <span className="tnum" style={{ flex: "none", fontSize: 11, color: "var(--color-neutral-400)" }}>
            +{alongside}
          </span>
        )}
      </button>
      {timing && cur ? (
        <>
          <button className="btn btn-icon btn-primary" onClick={() => finish({ id: cur.item_id, done: true })} aria-label="Stop the timer and mark it done" title="Stop the timer and mark it done" style={round}>
            <Icon name="check" size={15} />
          </button>
          <button className="btn btn-icon btn-secondary" onClick={() => pause({ id: cur.item_id })} aria-label="Pause the timer (Space)" title="Pause the timer (Space)" style={{ ...round, background: "var(--fr-chip-bg)" }}>
            <Icon name="pause" size={15} />
          </button>
        </>
      ) : cur && !cur.fixed ? (
        <>
          <button className="btn btn-icon btn-primary" onClick={() => start({ id: cur.item_id })} aria-label={worked ? `Resume the timer: ${dur(worked)} done so far (Space)` : "Start the timer (Space)"} title={worked ? `Resume the timer: ${dur(worked)} done so far (Space)` : "Start the timer (Space)"} style={round}>
            <Icon name="play" size={14} fill />
          </button>
          <button className="btn btn-icon btn-secondary" onClick={() => done({ id: cur.item_id })} aria-label="Mark it done" title="Mark it done" style={{ ...round, background: "var(--fr-chip-bg)" }}>
            <Icon name="check" size={15} />
          </button>
        </>
      ) : !cur && fit ? (
        <button className="btn btn-icon btn-primary" onClick={() => start({ id: fit.item_id })} aria-label={`Start ${fit.title}`} title={`Start ${fit.title}, ${dur(fit.minutes)}: the plan stays as it is`} style={round}>
          <Icon name="play" size={14} fill />
        </button>
      ) : null}
    </div>
  )
}

/** In an opened Minimal bar, the title folds it back to the pill. A key pressed on something inside it, the time you
 * started, is that thing's (23 Dec, the audit: Enter on "Timing since 2pm" folded the bar instead of opening it). */
function foldable(onFold?: () => void) {
  if (!onFold) return {}
  return {
    role: "button",
    tabIndex: 0,
    "aria-expanded": true,
    "aria-label": "Fold the Now bar",
    title: "Fold the Now bar",
    onClick: onFold,
    onKeyDown: (e: KeyboardEvent) => e.target === e.currentTarget && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onFold()),
    style: { cursor: "pointer" },
  } as const
}

/** Says in --fr-dock how much of the window's foot the dock covers, whenever its rows come and go or the window
 * resizes, so the page's columns leave that much room (dockRoom); 0 once it's gone. */
function useDockCover() {
  const [box, setBox] = useState<HTMLDivElement | null>(null)
  useEffect(() => {
    const root = document.documentElement
    const say = () => root.style.setProperty(DOCK_VAR, `${covered(box ? box.getBoundingClientRect().top : null, window.innerHeight)}px`)
    say()
    const watch = box && typeof ResizeObserver !== "undefined" ? new ResizeObserver(say) : null
    if (box) watch?.observe(box)
    window.addEventListener("resize", say)
    return () => (watch?.disconnect(), window.removeEventListener("resize", say), root.style.setProperty(DOCK_VAR, "0px"))
  }, [box])
  return setBox
}

const TAPS = {
  up: { icon: "sun-horizon", ask: "Just up?", button: "I'm up" },
  ready: { icon: "coffee", ask: "Morning routine done?", button: "Ready to work" },
  done: { icon: "laptop", ask: "Done with work for the night?", button: "Done with work" },
  bed: { icon: "moon", ask: "Heading to sleep?", button: "Going to bed" },
} as const

/** Tracked sleep's one tap, when there's one to make; Friday learns your nights, mornings and evenings from them.
 * Napping, the nap and I'm up instead. */
/** On a break (breaks/): today's list in a line, opening today's day view, where the list is inside the calendar
 * (breaks/BreakLane.tsx, 20 Dec: the list moved from beside the calendar into it). */
function BreakTap() {
  const { today, setPlace } = useShell()
  const navigate = useNavigate()
  const day = useBreakDay(today).data
  const v = day?.vacation
  if (!day || !v) return null
  const left = day.items.filter((t) => !t.ticked).length
  const said = v.mode === "off" || !day.items.length ? "nothing to do today" : left ? `${things(left)} to do today` : "today's list is done"
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 14px 6px 18px", boxShadow: "inset 0 -1px 0 var(--fr-hairline)", fontSize: 12, color: "var(--color-neutral-400)" }}>
      <Icon name={BREAK_ICON} size={14} style={{ color: "var(--fr-break)" }} />
      <span style={{ flex: 1, minWidth: 0 }}>
        <span style={{ color: "var(--color-text)" }}>{v.name}</span> · {said}
      </span>
      {day.items.length > 0 && (
        <button className="btn btn-secondary fr-press" onClick={() => (navigate("/"), setPlace({ view: 1, first: today }))} style={{ fontSize: 12, padding: "2px 10px" }}>
          Today's list
        </button>
      )}
    </div>
  )
}

export function SleepTap() {
  const sleep = useSleep().data
  const mark = useCommand("sleep_mark", { label: (o) => o.result.message ?? "Saved" })
  const up = useCommand("nap_end", { label: (o) => o.result.message ?? "Saved" })
  const [busy, setBusy] = useState(false)
  const nowMin = useClock()
  if (sleep?.on && sleep.napping) {
    const since = sleep.napping.start
    return (
      <div data-tap style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 14px 6px 18px", boxShadow: "inset 0 -1px 0 var(--fr-hairline)", fontSize: 12, color: "var(--color-neutral-400)" }}>
        <Icon name="bed" size={14} style={{ color: "var(--color-accent-300)" }} />
        <span className="tnum" style={{ flex: 1 }}>
          Napping since {clock(since)} · {dur(Math.max(1, nowMin - toMin(since)))}
        </span>
        <button className="btn btn-secondary fr-press" disabled={busy} onClick={async () => (setBusy(true), await up({}), setBusy(false))} style={{ fontSize: 12, padding: "2px 10px" }}>
          I'm up
        </button>
      </div>
    )
  }
  if (!sleep?.on || !sleep.next) return null
  const kind = sleep.next
  const tap = TAPS[kind]
  return (
    <div data-tap style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 14px 6px 18px", boxShadow: "inset 0 -1px 0 var(--fr-hairline)", fontSize: 12, color: "var(--color-neutral-400)" }}>
      <Icon name={tap.icon} size={14} style={{ color: "var(--color-accent-300)" }} />
      <span style={{ flex: 1 }}>{tap.ask}</span>
      {kind === "done" && (
        <button className="fr-link" disabled={busy} onClick={async () => (setBusy(true), await mark({ kind: "bed" }), setBusy(false))} style={{ fontSize: 12 }}>
          Going to bed
        </button>
      )}
      <button className="btn btn-secondary fr-press" disabled={busy} onClick={async () => (setBusy(true), await mark({ kind }), setBusy(false))} style={{ fontSize: 12, padding: "2px 10px" }}>
        {tap.button}
      </button>
    </div>
  )
}

const MEAL_ICON: Record<string, string> = { breakfast: "coffee", lunch: "bowl-food", dinner: "fork-knife", snack: "cookie" }

/** Tracked meals' tap: Eating now when it's a meal's time, Done eating while you eat (the plan keeps your meal free). */
export function MealTap() {
  const meals = useMeals().data
  const start = useCommand("meal_start", { label: (o) => o.result.message ?? "Saved" })
  const end = useCommand("meal_end", { label: (o) => o.result.message ?? "Saved" })
  const skip = useCommand("meal_skip", { label: (o) => o.result.message ?? "Saved" })
  const [busy, setBusy] = useState(false)
  const nowMin = useClock()
  if (!meals?.on || !(meals.eating || meals.next)) return null
  const run = async (act: () => Promise<unknown>) => (setBusy(true), await act(), setBusy(false))
  const kind = meals.eating?.kind ?? meals.next ?? "snack"
  const since = meals.eating?.start
  return (
    <div data-tap style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 14px 6px 18px", boxShadow: "inset 0 -1px 0 var(--fr-hairline)", fontSize: 12, color: "var(--color-neutral-400)" }}>
      <Icon name={MEAL_ICON[kind] ?? "fork-knife"} size={14} style={{ color: "var(--color-accent-300)" }} />
      {since ? (
        <>
          <span className="tnum" style={{ flex: 1 }}>
            Eating {mealLabel(kind, meals.eating?.nth ?? 1).toLowerCase()} since {clock(since)} · {dur(Math.max(1, nowMin - toMin(since)))}
          </span>
          <button className="btn btn-secondary fr-press" disabled={busy} onClick={() => run(() => end({}))} style={{ fontSize: 12, padding: "2px 10px" }}>
            Done eating
          </button>
        </>
      ) : (
        <>
          <span style={{ flex: 1 }}>{kind[0].toUpperCase() + kind.slice(1)}?</span>
          <button className="fr-link" disabled={busy} onClick={() => run(() => skip({ kind: kind as "breakfast" | "lunch" | "dinner" }))} style={{ fontSize: 12 }}>
            Skip
          </button>
          <button className="btn btn-secondary fr-press" disabled={busy} onClick={() => run(() => start({ kind: kind as "breakfast" | "lunch" | "dinner" }))} style={{ fontSize: 12, padding: "2px 10px" }}>
            Eating now
          </button>
        </>
      )}
    </div>
  )
}

interface State {
  cur: Block
  next: string
  dot: string
  menu: Menu
  onMenu: (m: Exclude<Menu, null>) => void
  onFold?: () => void // an opened Minimal bar: the title folds it back to the pill
}

const row = { display: "flex", alignItems: "center", gap: 14, padding: "10px 14px 12px 18px" } as const
const column = { display: "flex", flexDirection: "column", minWidth: 0, flex: 1 } as const
// in a phone's width what's on has a line of its own, the clock and the buttons under it (24 Dec, the audit: its name had
// 19px beside them)
const tightRow = { ...row, flexWrap: "wrap", justifyContent: "space-between", rowGap: 8 } as const
const tightColumn = { ...column, flex: "1 1 100%" } as const
const kicker = { display: "flex", gap: 6, alignItems: "center", fontSize: 12, color: "var(--color-neutral-400)", whiteSpace: "nowrap", overflow: "hidden" } as const
const dim = { overflow: "hidden", textOverflow: "ellipsis", color: "var(--color-neutral-500)", flexShrink: 1000 } as const
// the kicker's time: "· then …" gives way first; in a phone's width the time itself ends in … rather than being cut
// part way (15 Nov: "Now 12:30pm–1pm" lost its last 6px at 390px)
const kickerTime = { minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" } as const
const buttons = { display: "flex", gap: 6, flex: "none" } as const
const titleStyle = { fontSize: 22, lineHeight: 1.05, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" } as const

/** The timer running on what you're doing: the seconds, the plan's room for it, then what's next. Its buttons say which
 * timer, as every one here does: the one started last may be another by now (23 Dec, the audit: switched on the phone
 * a moment before, Done stopped what had just begun and marked that done). */
function Timing({ cur, timer, next, nextAt, thenSame, dot, menu, onMenu, onFold }: State & { timer: Schemas["TimerOut"]; nextAt: string | null; thenSame: boolean }) {
  const { tight } = useShell().layout
  const started = timer.started ?? null
  const seconds = useElapsed(timer)
  const nowMin = useClock()
  const pause = useCommand("stop", { label: (o) => o.result.message ?? "Paused" })
  const finish = useCommand("stop", { label: (o) => o.result.message ?? "Done" })
  // What's also planned next is this work (21 Nov, a user's notes: "0:09 left · then Preliminary Thesis 20:00" over
  // "48m left"): how long it has left in all, as the estimate below says, not this block; "then" is the next other.
  // Otherwise when this block ends, as an event's line says it, if that's before the next begins: "left" is only ever the
  // work's (25 Dec: "0:36 left · then Dinner" over "about 1h left").
  const item = useItem(thenSame ? cur.item_id : null).data?.item
  const task = useItem(cur.item_id).data?.item // the line: how much of it is done, the timer's minutes in
  const allLeft = leftOf(item, seconds)
  const past = (allLeft ?? toMin(cur.end) - nowMin) <= 0
  const [forgot, setForgot] = useState(false)
  const [began, setBegan] = useState(false) // "Wrong start time?": when you really started (8 Dec)
  const fixStart = () => (setForgot(false), setBegan(true))
  return (
    <>
      <Bar line={taskLine(task, Math.floor(seconds / 60))} live />
      <div style={tight ? tightRow : row}>
        <div {...foldable(onFold)} style={{ ...(tight ? tightColumn : column), ...foldable(onFold).style }}>
          <div style={kicker}>
            <Pulse color={dot} />
            <span className="tnum" style={kickerTime}>
              Timing since{" "}
              {started ? (
                <button type="button" className="fr-plain fr-editable" onClick={(e) => (e.stopPropagation(), fixStart())} title="Click to change when you started" style={{ font: "inherit", color: "inherit" }}>
                  {clock(cur.start)}
                </button>
              ) : (
                clock(cur.start)
              )}
            </span>
            <span style={dim}>
              {past ? "· past its time " : allLeft != null ? `· ${span(allLeft)} left ` : !nextAt || cur.end < nextAt ? `· until ${clock(cur.end)} ` : ""}· then {next}
            </span>
          </div>
          <div className="fr-h" title={cur.title} style={titleStyle}>
            {cur.title}
          </div>
        </div>
        <span className="tnum" style={{ flex: "none", fontSize: 26, fontWeight: 500, letterSpacing: "-0.02em", color: "var(--color-accent-200)", minWidth: 84, textAlign: "right" }}>
          {hms(seconds)}
        </span>
        <div style={buttons}>
          <button className="btn btn-primary" onClick={() => finish({ id: cur.item_id, done: true })} title="Stop the timer and mark it done" style={{ whiteSpace: "nowrap" }}>
            <Icon name="check" size={15} />
            Done
          </button>
          <IconButton icon="pause" label="Pause the timer (Space)" onClick={() => pause({ id: cur.item_id })} />
          <IconButton icon="swap" label="Do something else" on={menu === "swap"} onClick={() => onMenu("swap")} />
          <IconButton icon="dots-three" label="More" on={menu === "more"} onClick={() => onMenu("more")} />
        </div>
      </div>
      {/* Started and finding it's longer (or shorter) than you thought: the estimate, a tap from here. */}
      <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "0 14px 10px 18px", fontSize: 12, color: "var(--color-neutral-400)" }}>
        <EstimateNudge itemId={cur.item_id} runningMin={seconds / 60} />
        {started && !forgot && !began && (
          <span style={{ marginLeft: "auto", display: "flex", gap: 12, flex: "none" }}>
            <button className="fr-link" onClick={fixStart} style={{ fontSize: 12 }}>
              Wrong start time?
            </button>
            <button className="fr-link" onClick={() => setForgot(true)} style={{ fontSize: 12 }}>
              Forgot to stop?
            </button>
          </span>
        )}
      </div>
      {started && forgot && <ForgotToStop id={cur.item_id} started={started} now={nowMin} onClose={() => setForgot(false)} />}
      {started && began && <StartedAt id={cur.item_id} started={started} onClose={() => setBegan(false)} />}
    </>
  )
}

/** Enter in the row's time saves it; on a button it's that button's (24 Dec, the audit: Enter on Cancel stopped the
 * timer). */
const typedEnter = (e: KeyboardEvent): boolean => e.key === "Enter" && !(e.target instanceof HTMLButtonElement)

/** A timer left running (28 Oct: "what if i forgot to turn the timer off"): stop it as of when you really stopped, so
 * only that counts as done and as how long it took. Its own row under the timer, opened at the time it is now (9 Nov:
 * an empty box's arrows counted from 9am, so a timer started at 5:34pm was "stopped" at 8:50am), every control the same
 * height, the buttons before Cancel and none moving with the time typed (5 Nov). */
function ForgotToStop({ id, started, now, onClose }: { id: number; started: string; now: number; onClose: () => void }) {
  const [at, setAt] = useState(() => stoppedGuess(now, toMin(started)))
  const stop = useCommand("stop", { label: (o) => o.result.message ?? "Stopped" })
  const end = (done: boolean) => {
    if (!at) return
    stop({ id, at: spanOn(started.slice(0, 10), started.slice(11, 16), at).end, done })
    onClose()
  }
  const control = { fontSize: 12, height: 28, minHeight: 0, padding: "0 10px", flex: "none" } as const
  return (
    <div role="group" aria-label="When you stopped" onKeyDown={(e) => typedEnter(e) && end(false)} style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8, padding: "0 14px 12px 18px", fontSize: 12, color: "var(--color-neutral-400)" }}>
      <span style={{ flex: "none" }}>You stopped at</span>
      <TimeInput value={at} onChange={setAt} label="Stopped at" expect={{ after: started.slice(11, 16), near: stoppedGuess(now, toMin(started)) }} style={{ fontSize: 12, height: 28, minHeight: 0, padding: "0 10px", width: 92 }} />
      <button className="btn btn-primary fr-press" disabled={!at} onClick={() => end(false)} style={control}>
        Stop then
      </button>
      <button className="btn btn-secondary fr-press" disabled={!at} onClick={() => end(true)} style={control}>
        Done then
      </button>
      <button className="btn btn-ghost" onClick={onClose} style={control}>
        Cancel
      </button>
    </div>
  )
}

/** When you really started what's being timed, as Forgot to stop says when you stopped (8 Dec, the user: "can you also
 * add changing the start time during the work session"): earlier, when you began before pressing Start; later, when
 * you pressed it first. Its own row under the timer, opened at the start it has; the bar times from the new start at
 * once, and Undo is in the toast. */
function StartedAt({ id, started, onClose }: { id: number; started: string; onClose: () => void }) {
  const [at, setAt] = useState(started.slice(11, 16))
  const change = useCommand("started_at", {
    label: (o) => o.result.message ?? "Saved",
    optimistic: (client, input) => {
      const from = input.at as string
      const elapsed = Math.max(0, (nowMin() - toMin(from)) * 60 + new Date().getSeconds())
      const fix = (t: Schemas["TimerOut"]) => ({ ...t, started: from, elapsed_s: elapsed, at: Date.now(), minutes: Math.floor(elapsed / 60) })
      const main = (s?: Schemas["StatusOut"]) => s?.timer?.item_id === id // or one beside it
      client.setQueryData<Schemas["StatusOut"]>(["status"], (s) => (!s ? s : main(s) ? (s.timer ? { ...s, timer: fix(s.timer) } : s) : { ...s, alongside: (s.alongside ?? []).map((t) => (t.item_id === id ? fix(t) : t)) }))
      if (main(client.getQueryData<Schemas["StatusOut"]>(["status"])))
        client.setQueryData<Schemas["NowOut"]>(["now"], (n) => (n?.current && n.current_source === "timer" ? { ...n, current: { ...n.current, start: from } } : n))
    },
  })
  const save = () => {
    if (!at) return
    change({ id, at: startedOn(at, started, nowMin()) }) // now as it is, not the bar's last tick
    onClose()
  }
  const control = { fontSize: 12, height: 28, minHeight: 0, padding: "0 10px", flex: "none" } as const
  return (
    <div role="group" aria-label="When you started" onKeyDown={(e) => (typedEnter(e) ? save() : e.key === "Escape" && onClose())} style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8, padding: "0 14px 12px 18px", fontSize: 12, color: "var(--color-neutral-300)" }}>
      <span style={{ flex: "none" }}>You started at</span>
      <TimeInput value={at} onChange={setAt} label="Started at" expect={{ near: started.slice(11, 16) }} style={{ fontSize: 12, height: 28, minHeight: 0, padding: "0 10px", width: 96 }} />
      <button className="btn btn-primary fr-press" disabled={!at} onClick={save} style={control}>
        Save
      </button>
      <button className="btn btn-ghost" onClick={onClose} style={control}>
        Cancel
      </button>
    </div>
  )
}

/** The day and time a start typed as a time means: the one nearest the start the timer has, on no day to come; begun
 * before midnight, that evening's. A minute ahead of the clock is now (23 Dec, the audit: 2:06pm typed while the clock
 * still said 2:05 was taken as yesterday's, and a whole day counted as work). */
export function startedOn(time: string, started: string, now: number): string {
  const today = fromMin(now).slice(0, 10)
  const from = toMin(started)
  const at = [-1440, 0, 1440]
    .map((days) => toMin(`${fromMin(from + days).slice(0, 10)}T${time}`))
    .filter((m) => fromMin(m).slice(0, 10) <= today)
    .sort((a, b) => Math.abs(a - from) - Math.abs(b - from))[0]
  return fromMin(at === now + 1 ? now : at)
}

/** Where "you stopped at" starts: now, to the 5 minutes before (it was earlier, and the arrows step by 5), never
 * before the timer started (a stop before its start would read as the next day's). */
export function stoppedGuess(now: number, started: number): string {
  const round = Math.floor(now / 5) * 5
  return fromMin(round > started ? round : now).slice(11, 16)
}

/** In a planned block, not timing it yet. */
function On({ cur, next, dot, menu, onMenu, onFold }: State) {
  const { tight } = useShell().layout
  const nowMin = useClock()
  const start = useCommand("start", { label: (o) => o.result.message ?? "Timing" })
  const done = useCommand("done", { label: () => `${cur.title}: done` })
  const task = useItem(cur.item_id).data?.item
  const worked = task?.done_min ?? 0 // some done already: Resume, not Start
  return (
    <>
      <Bar line={taskLine(task)} />
      <div style={tight ? tightRow : row}>
        <div {...foldable(onFold)} style={{ ...(tight ? tightColumn : column), ...foldable(onFold).style }}>
          <div style={kicker}>
            <span style={{ flex: "none", width: 6, height: 6, borderRadius: "50%", background: dot }} />
            <span className="tnum" style={kickerTime}>
              Now {clock(cur.start)}–{clock(cur.end)}
            </span>
            <span style={dim}>· then {next}</span>
          </div>
          <div className="fr-h" title={cur.title} style={titleStyle}>
            {cur.title}
          </div>
        </div>
        <span className="tnum" style={{ flex: "none", fontSize: 20, fontWeight: 500, letterSpacing: "-0.02em", whiteSpace: "nowrap" }}>
          {span(toMin(cur.end) - nowMin)} left
        </span>
        <div style={buttons}>
          <button className="btn btn-primary" onClick={() => start({ id: cur.item_id })} title={worked ? `Resume the timer: ${dur(worked)} done so far (Space)` : "Start the timer (Space)"} style={{ whiteSpace: "nowrap" }}>
            <Icon name="play" size={14} fill />
            {worked ? "Resume" : "Start"}
          </button>
          <IconButton icon="check" label="Mark it done" onClick={() => done({ id: cur.item_id })} />
          <IconButton icon="dots-three" label="More" on={menu === "more"} onClick={() => onMenu("more")} />
        </div>
      </div>
    </>
  )
}

/** In a class or other fixed event: where you are, until when, and what's after. */
function InEvent({ cur, next, dot, onFold }: { cur: Block; next: string; dot: string; onFold?: () => void }) {
  const { tight } = useShell().layout
  const nowMin = useClock()
  return (
    <>
      <Bar line={eventLine(cur, nowMin)} muted />
      <div style={tight ? tightRow : row}>
        <div {...foldable(onFold)} style={{ ...(tight ? tightColumn : column), ...foldable(onFold).style }}>
          <div style={kicker}>
            <span style={{ flex: "none", width: 6, height: 6, borderRadius: "50%", background: dot }} />
            <span className="tnum" style={kickerTime}>Now, until {clock(cur.end)}</span>
            <span style={dim}>· then {next}</span>
          </div>
          <div className="fr-h" title={cur.title} style={titleStyle}>
            {cur.title}
          </div>
        </div>
        <span className="tnum" style={{ flex: "none", fontSize: 18, fontWeight: 500, whiteSpace: "nowrap" }}>
          {span(toMin(cur.end) - nowMin)} left
        </span>
      </div>
    </>
  )
}

interface FreeProps {
  until: string | null
  gap: number
  next: string | null
  fits: Fit[]
  today: string
  onFold?: () => void
}

/** Nothing on: how long you're free, what's next, and what to start, one tap each. */
function Free({ until, gap, next, fits, today, onFold }: FreeProps) {
  const start = useCommand("start", { label: (o) => o.result.message ?? "Timing" })
  const breaks = useBreaks()
  const quiet = { fontSize: 12, display: "inline-flex", gap: 4, alignItems: "center" } as const
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: "12px 14px 12px 18px" }}>
      <div {...foldable(onFold)} style={{ display: "flex", alignItems: "baseline", gap: 12, minWidth: 0, ...foldable(onFold).style }}>
        <span className="fr-h" style={{ fontSize: 22, lineHeight: 1.05, whiteSpace: "nowrap" }}>
          {until ? `Free until ${when(until, today)}` : "Free for the rest of today"}
        </span>
        {until && gap > 0 && (
          <span className="tnum" style={{ fontSize: 13, color: "var(--color-neutral-400)", whiteSpace: "nowrap" }}>
            {dur(gap)}
          </span>
        )}
        <span style={{ flex: 1 }} />
        {next && <span style={{ ...dim, fontSize: 12, whiteSpace: "nowrap", minWidth: 0 }}>then {next}</span>}
      </div>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        {fits.length ? (
          <>
            <span style={{ fontSize: 12, color: "var(--color-neutral-400)", marginRight: 2 }}>Start now:</span>
            {fits.slice(0, 3).map((f, n) => (
              <button
                key={f.item_id}
                className={n === 0 ? "btn btn-primary" : "btn btn-secondary"}
                onClick={() => start({ id: f.item_id })}
                title="Starts the timer; the plan stays as it is"
                style={{ maxWidth: "100%", whiteSpace: "nowrap", boxShadow: "none", padding: "4px 10px", background: n === 0 ? undefined : "var(--fr-chip-bg)" }}
              >
                {n === 0 && <Icon name="play" size={13} fill />}
                {/* a long one ends in … beside its length (23 Dec, the audit: it ran out of a narrow window's bar) */}
                <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>{f.title}</span>
                <span className="tnum" style={{ flex: "none", opacity: 0.65 }}>
                  {dur(f.minutes)}
                </span>
              </button>
            ))}
          </>
        ) : (
          <span style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>Nothing needs this time. It's yours.</span>
        )}
        <span style={{ flex: 1 }} />
        {breaks.again && (
          // First of the three, so Nap and Snack keep their places when it comes and goes
          <button className="fr-link" onClick={breaks.again.run} title={`Having another ${breaks.again.kind}: the plan keeps the time clear`} style={{ ...quiet, marginRight: 8 }}>
            <Icon name={MEAL_ICON[breaks.again.kind] ?? "fork-knife"} size={12} />
            Another {breaks.again.kind}
          </button>
        )}
        {breaks.nap && (
          <button className="fr-link" onClick={breaks.nap} title="Taking a nap: the plan keeps the time clear" style={quiet}>
            <Icon name="bed" size={12} />
            Nap
          </button>
        )}
        {breaks.snack && (
          <button className="fr-link" onClick={breaks.snack} title="Having a snack: the plan keeps the time clear" style={{ ...quiet, marginLeft: 8 }}>
            <Icon name="cookie" size={12} />
            Snack
          </button>
        )}
      </div>
    </div>
  )
}

/** The line along the bar's top: for work, how much of it is done; in a class, how much of it has gone (30 Nov: it
 * was how far through the planned block you were, unlabeled, and read as how much of the assignment was done). Its
 * words on hover; 6px to hover over, 2px drawn. */
function Bar({ line, live, muted }: { line: Line; live?: boolean; muted?: boolean }) {
  const color = muted ? "var(--color-neutral-500)" : "var(--color-accent)"
  return (
    <div
      role="progressbar"
      aria-label={line.words || "How much is done"}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={line.pct}
      title={line.words || undefined}
      style={{ height: 6, marginBottom: -4, position: "relative", zIndex: 1 }}
    >
      <div style={{ height: 2, background: "color-mix(in srgb, var(--color-text) 6%, transparent)" }}>
        <div style={{ height: "100%", width: `${line.pct}%`, background: color, boxShadow: live ? "0 0 calc(12px * var(--g-dock)) calc(2px * var(--g-dock)) var(--color-accent)" : undefined }} />
      </div>
    </div>
  )
}

// Its ring is RING px past the dot; the line it sits in hides what's outside it, so the dot keeps that much room around
// it (16 Nov, a screenshot: the ring's left side was cut off at the line's edge).
export const RING = 3

/** The pill with two or more going at once: each side by side, oldest first, its own time ticking; Done and Pause act
 * on the timer you started last, as on the one-thing pill; a tap anywhere else opens the bar with each one's row. */
function PillOfSeveral({ running, dot, marks, round, onOpen }: { running: Running[]; dot: string; marks: string[]; round: object; onOpen: () => void }) {
  const pause = useCommand("stop", { label: (o) => o.result.message ?? "Paused" })
  const finish = useCommand("stop", { label: (o) => o.result.message ?? "Done" })
  const main = running.find((r) => r.main)
  const names = running.map((r) => r.title).join(", ")
  return (
    <div className="fr-several" style={{ display: "flex", alignItems: "center", gap: 6, padding: "5px 6px" }}>
      <button className="fr-plain" onClick={onOpen} aria-expanded={false} aria-label={`Open the Now bar: ${names}`} title="Open the Now bar" style={{ flex: 1, minWidth: 0, display: "flex", alignItems: "center", gap: 6, padding: "4px 8px 4px 6px", textAlign: "left", borderRadius: 999, overflow: "hidden" }}>
        {running.map((r, i) => (
          <span key={r.key} style={{ display: "contents" }}>
            {i > 0 && <span aria-hidden style={{ flex: "none", width: 1, height: 16, margin: "0 6px", background: "color-mix(in srgb, var(--color-text) 14%, transparent)" }} />}
            <Going r={r} dot={dot} />
          </span>
        ))}
        <span style={{ flex: 1 }} />
        {marks.map((icon) => (
          <Icon key={icon} name={icon} size={13} style={{ flex: "none", color: "var(--color-accent-300)" }} />
        ))}
      </button>
      {main && (
        <>
          <button className="btn btn-icon btn-primary" onClick={() => finish({ id: main.item_id, done: true })} aria-label={`Stop the timer and mark ${main.title} done`} title={`Stop the timer and mark ${main.title} done`} style={round}>
            <Icon name="check" size={15} />
          </button>
          <button className="btn btn-icon btn-secondary" onClick={() => pause({ id: main.item_id })} aria-label={`Pause the timer on ${main.title} (Space)`} title={`Pause the timer on ${main.title} (Space)`} style={{ ...round, background: "var(--fr-chip-bg)" }}>
            <Icon name="pause" size={15} />
          </button>
        </>
      )}
    </div>
  )
}

/** One thing going on, in the pill of several: a pulse (or the meal's icon), its name, how long so far. */
function Going({ r, dot }: { r: Running; dot: string }) {
  const seconds = useElapsed(r.kind === "timer" ? r : null)
  const nowMin = useClock()
  const soFar = r.kind === "timer" ? hms(seconds) : dur(Math.max(0, nowMin - (r.started ? toMin(r.started) : nowMin)))
  // Only names give way, a long one far before a short one ("Lunch" whole beside "Prep: PHYS 1112 Prel…"); the dot and
  // the time keep their room. Its parts sit in the pill's own row (display: contents), so each shrinks on its own.
  return (
    <span data-going={r.kind} style={{ display: "contents" }}>
      {r.kind === "meal" ? <Icon name={MEAL_ICON[r.meal ?? ""] ?? "fork-knife"} size={13} style={{ flex: "none", color: "var(--color-accent-300)" }} /> : <Pulse color={r.main ? dot : "var(--color-neutral-400)"} />}
      <span className={`fr-h fr-going-name${r.title.length <= 12 ? " is-short" : ""}`} style={{ ["--shrink" as string]: r.title.length ** 3, fontSize: 14, lineHeight: 1.1, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", color: r.main ? "var(--color-text)" : "var(--color-neutral-300)" }}>
        {r.title}
      </span>
      <span className="tnum" style={{ flex: "none", fontSize: 12, whiteSpace: "nowrap", color: r.kind === "timer" ? "var(--color-accent-200)" : "var(--color-neutral-400)" }}>
        {soFar}
      </span>
    </span>
  )
}

function Pulse({ color }: { color: string }) {
  return <span data-pulse style={{ flex: "none", width: 8, height: 8, margin: RING, borderRadius: "50%", background: color, boxShadow: `0 0 0 ${RING}px color-mix(in srgb, ${color} 30%, transparent)` }} />
}

function IconButton({ icon, label, on, small, onClick }: { icon: string; label: string; on?: boolean; small?: boolean; onClick: () => void }) {
  return (
    <button
      className="btn btn-icon btn-secondary"
      onClick={onClick}
      aria-label={label}
      title={label}
      style={{ boxShadow: "none", background: on ? "color-mix(in srgb, var(--color-accent) 18%, transparent)" : "var(--fr-chip-bg)", ...(small ? { width: 26, height: 26 } : {}) }}
    >
      <Icon name={icon} size={small ? 13 : 15} />
    </button>
  )
}

/** Longer by a preset, or until a time; the item gets that much more length. */

function MoreMenu({ itemId, onSwitch, onClose }: { itemId: number; onSwitch: () => void; onClose: () => void }) {
  const navigate = useNavigate()
  const { setPop } = useShell()
  const stuck = useCommand("stuck", { label: (o) => o.result.message ?? "Noted" })
  const breaks = useBreaks()
  const options = [
    { icon: "swap", label: "Switch", desc: "Do something else now", run: onSwitch },
    { icon: "warning-circle", label: "Stuck", desc: "Note it, and see what else fits", run: () => (stuck({ id: itemId }), onSwitch()) },
    { icon: "hand-palm", label: "Shove", desc: "Take time back", run: () => (onClose(), setPop("shove")) },
    { icon: "gauge", label: "Pace", desc: "Push harder or ease off", run: () => (onClose(), setPop("pace")) },
    { icon: "arrow-square-out", label: "Open", desc: "Details, sessions and why", run: () => (onClose(), navigate(`/todo?item=${itemId}`)) },
    ...(breaks.nap ? [{ icon: "bed", label: "Nap", desc: "Pause and nap; work waits", run: () => (onClose(), breaks.nap?.()) }] : []),
    ...(breaks.snack ? [{ icon: "cookie", label: "Snack", desc: "Eat something; work waits", run: () => (onClose(), breaks.snack?.()) }] : []),
  ]
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: 4, padding: "10px 12px 6px", boxShadow: "inset 0 -1px 0 color-mix(in srgb, var(--color-text) 7%, transparent)" }}>
      {options.map((o) => (
        <button key={o.label} className="fr-plain" onClick={o.run} style={{ display: "grid", gridTemplateColumns: "18px minmax(0,1fr)", gap: "2px 10px", alignItems: "center", padding: "8px 10px", borderRadius: "var(--radius-md)" }}>
          <Icon name={o.icon} size={16} style={{ color: "var(--color-neutral-300)" }} />
          <span>{o.label}</span>
          <span />
          <span style={{ fontSize: 11, color: "var(--color-neutral-500)" }}>{o.desc}</span>
        </button>
      ))}
    </div>
  )
}

/** What's being timed, oldest first (the same minute: what was started alongside before the one started last), as
 * the calendar lays their lanes out. */
export function timersInOrder(status: Schemas["StatusOut"] | undefined): Schemas["TimerOut"][] {
  const all = [...(status?.alongside ?? []), ...(status?.timer ? [status.timer] : [])].filter((t) => t.item_id != null)
  return all.map((t, i) => [t, i] as const).sort(([a, i], [b, j]) => (a.started ?? "").localeCompare(b.started ?? "") || i - j).map(([t]) => t)
}

/** Two or three things timed at once, as equals (16 Dec): each the whole card a single timer has, side by side in the
 * order they were started; what's next said once, under them all. In a phone's width one under the other (24 Dec, the
 * audit: each one's links ran over the next and off the bar). */
function SideBySide({ timers, next, menu, menuFor, onMenu, onFold }: { timers: Schemas["TimerOut"][]; next: string; menu: Menu; menuFor: number | null; onMenu: (m: Exclude<Menu, null>, id: number) => void; onFold?: () => void }) {
  const { tight } = useShell().layout
  return (
    <div data-testid="timers" role="group" aria-label={`Timing ${timers.length === 3 ? "three" : "two"} things`}>
      <div style={{ display: "grid", gridTemplateColumns: tight ? "minmax(0, 1fr)" : `repeat(${timers.length}, minmax(0, 1fr))` }}>
        {timers.map((t, i) => (
          <TimerCard key={sittingOf(t)} timer={t} first={i === 0} few={timers.length} menu={menuFor === t.item_id ? menu : null} onMenu={(m) => onMenu(m, t.item_id as number)} onFold={onFold} />
        ))}
      </div>
      <div style={{ padding: "7px 18px 9px", fontSize: 12, color: "var(--color-neutral-400)", borderTop: "1px solid color-mix(in srgb, var(--color-text) 6%, transparent)" }}>then {next}</div>
    </div>
  )
}

/** The minutes left of a task with a length, its timer's in: a length of yours can run out, one of Friday's never does
 * while you're on it (lib/whatsLeft.ts). */
function leftOf(task: Item | null | undefined, seconds: number): number | null {
  if (!task || task.amount !== "fixed" || task.duration_min == null) return null
  const ran = Math.floor(seconds / 60)
  return fridays(task) ? (underWay(task, ran).remaining_min ?? null) : task.duration_min - task.done_min - ran
}

/** One of several things timed at once: its line, since when, its name and clock, its expected time, Done, Pause,
 * Switch and More, and "Wrong start time?" and "Forgot to stop?" for it, as the card of a single timer has them. */
function TimerCard({ timer, first, few, menu, onMenu, onFold }: { timer: Schemas["TimerOut"]; first: boolean; few: number; menu: Menu; onMenu: (m: Exclude<Menu, null>) => void; onFold?: () => void }) {
  const id = timer.item_id as number
  const title = timer.title ?? ""
  const started = timer.started ?? null
  const seconds = useElapsed(timer)
  const nowMin = useClock()
  const { color } = useLook()
  const { tight } = useShell().layout
  const task = useItem(id).data?.item
  const pause = useCommand("stop", { label: (o) => o.result.message ?? "Paused" })
  const finish = useCommand("stop", { label: (o) => o.result.message ?? "Done" })
  const left = leftOf(task, seconds)
  const dot = task ? color(task.area, task.preset) : "var(--color-neutral-400)"
  const [forgot, setForgot] = useState(false)
  const [began, setBegan] = useState(false)
  const fixStart = () => (setForgot(false), setBegan(true))
  return (
    <div data-testid="timer" data-timer={id} style={{ minWidth: 0, display: "flex", flexDirection: "column", [tight ? "borderTop" : "borderLeft"]: first ? undefined : "1px solid color-mix(in srgb, var(--color-text) 8%, transparent)" }}>
      <Bar line={taskLine(task, Math.floor(seconds / 60))} live />
      <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "10px 14px 10px 18px", minWidth: 0 }}>
        <div {...foldable(onFold)} style={{ ...kicker, ...foldable(onFold).style }}>
          <Pulse color={dot} />
          <span className="tnum" style={kickerTime}>
            Timing since{" "}
            {started ? (
              <button type="button" className="fr-plain fr-editable" onClick={(e) => (e.stopPropagation(), fixStart())} title="Click to change when you started" style={{ font: "inherit", color: "inherit" }}>
                {clock(started)}
              </button>
            ) : null}
          </span>
          {left != null && <span style={dim}>· {left > 0 ? `${span(left)} left` : "past its time"}</span>}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
          <div className="fr-h" title={title} style={{ ...titleStyle, fontSize: few > 2 ? 19 : 22, flex: 1, minWidth: 0 }}>
            {title}
          </div>
          <span className="tnum" style={{ flex: "none", fontSize: few > 2 ? 22 : 26, fontWeight: 500, letterSpacing: "-0.02em", color: "var(--color-accent-200)" }}>
            {hms(seconds)}
          </span>
        </div>
        <div style={{ fontSize: 12, color: "var(--color-neutral-400)" }}>
          <EstimateNudge itemId={id} runningMin={seconds / 60} />
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", rowGap: 8 }}>
          <button className="btn btn-primary" onClick={() => finish({ id, done: true })} title={`Stop the timer on ${title} and mark it done`} aria-label={`Done: stop the timer on ${title} and mark it done`} style={{ whiteSpace: "nowrap" }}>
            <Icon name="check" size={15} />
            Done
          </button>
          <IconButton icon="pause" label={`Pause the timer on ${title}`} onClick={() => pause({ id })} />
          <IconButton icon="swap" label="Do something else" on={menu === "swap"} onClick={() => onMenu("swap")} />
          <IconButton icon="dots-three" label={`More: ${title}`} on={menu === "more"} onClick={() => onMenu("more")} />
          {started && !forgot && !began && (
            <span style={{ marginLeft: "auto", display: "flex", flexWrap: "wrap", gap: "4px 12px", justifyContent: "flex-end" }}>
              <button className="fr-link" onClick={fixStart} style={{ fontSize: 12 }}>
                Wrong start time?
              </button>
              <button className="fr-link" onClick={() => setForgot(true)} style={{ fontSize: 12 }}>
                Forgot to stop?
              </button>
            </span>
          )}
        </div>
      </div>
      {started && forgot && <ForgotToStop id={id} started={started} now={nowMin} onClose={() => setForgot(false)} />}
      {started && began && <StartedAt id={id} started={started} onClose={() => setBegan(false)} />}
    </div>
  )
}

/** Other things to do now, safe for every deadline, best first; starting one moves the timer, not the plan, and
 * while you time something, + starts one alongside it instead. `from`: timing several, the one whose card it was asked
 * on, whose place it takes (23 Dec, the audit: a switch asked on one card stopped every timer). */
function Swaps({ options, timing, from, onClose }: { options: Fit[]; timing: boolean; from?: Schemas["TimerOut"]; onClose: () => void }) {
  const start = useCommand("start", { label: (o) => o.result.message ?? "Switched" })
  const replaces = from?.item_id != null ? { replaces: from.item_id } : {}
  return (
    <div style={{ display: "flex", gap: 6, alignItems: "center", padding: "0 14px 12px 18px", flexWrap: "wrap" }}>
      <span style={{ fontSize: 12, color: "var(--color-neutral-400)", marginRight: 4 }}>
        {options.length ? "Instead, with nothing going late:" : "Nothing else fits right now without something going late."}
      </span>
      {options.slice(0, 3).map((s) => (
        // One chip, two buttons: the title switches to it, + starts it alongside what you're on (2 Nov)
        <span key={s.item_id} style={{ display: "inline-flex", borderRadius: "var(--radius-md)", background: "color-mix(in srgb, var(--color-text) 6%, transparent)", overflow: "hidden" }}>
          <button
            className="fr-plain fr-hover-accent"
            onClick={() => (start({ id: s.item_id, ...replaces }), onClose())}
            title={timing ? `Switch to it: ${from?.title ?? "what you're on"} stops` : undefined}
            style={{ display: "flex", alignItems: "center", gap: 8, padding: "5px 10px" }}
          >
            {s.title}
            <span className="tnum" style={{ color: "var(--color-neutral-500)" }}>
              {dur(s.minutes)}
            </span>
          </button>
          {timing && (
            <button
              className="fr-plain fr-hover-accent"
              onClick={() => (start({ id: s.item_id, alongside: true }), onClose())}
              aria-label={`Start ${s.title} alongside`}
              title="Alongside: keep timing what you're on too"
              style={{ display: "flex", alignItems: "center", padding: "5px 8px", borderLeft: "1px solid color-mix(in srgb, var(--color-text) 12%, transparent)", color: "var(--color-accent-300)" }}
            >
              <Icon name="plus" size={13} />
            </button>
          )}
        </span>
      ))}
    </div>
  )
}

/** Until when you're free and what comes then, from one fact: the free time's end, as its length counts it. Busy time
 * on a calendar you hid ends it unnamed (24 Nov, the agreement check: "Free until" the next visible thing's time, beside
 * the shorter length to the hidden meeting). */
export function freeLine(now: { free_until?: string | null; next?: { start: string; title: string } | null }): { until: string | null; next: string | null } {
  const until = now.free_until ?? now.next?.start ?? null
  const hidden = !!now.free_until && !!now.next && now.free_until < now.next.start
  return { until, next: hidden ? "busy" : (now.next?.title ?? null) }
}
