// A break day's list inside the calendar, in the day view (20 Dec, the user, of round 2's mockup: "i really like the
// one day view with the mandatory todo list open (the middle should be a slider that saves position of where the user
// wants the calendar vs the todo list and the position of that slider shouldn't affect other lisders' positions wether
// it is activly being shown or not)"). Where the day's own panel (plan/DayAside.tsx) goes on other days: always open,
// narrowed by its slider, never closed; the slider's place is its own (lib/split.ts), apart from the to-do drawer's.
import { useRef } from "react"
import type { Schemas } from "@/api/client"
import { dockRoom } from "@/now/dockRoom"
import { laneWidth, type SplitSpec, useSplit } from "@/lib/split"
import { BreakDayList } from "./BreakDay"
import { dayWords } from "./words"

export const LANE: SplitSpec = { key: "break-day", fallback: 0.42, min: 240, maxShare: 0.6 }
const STEP = 0.03 // a key press moves the line 3% of the width

/** The line between the hours and the list, on a page `main` wide: where it is, and moving it. The page works it out,
 * for the hours to leave the list its room from the first moment: measured once drawn, the list had 340 px of a phone's
 * 390 kept for it till the day's plan came (25 Dec). */
export function useLane(main: number) {
  const total = main - 24
  const split = useSplit(LANE)
  return { ...split, total, width: laneWidth(LANE, split.share, total) }
}

/** The lane, at the calendar's right; `on` is the break as the calendar has it. */
export function BreakLane({ date, on, line: { share, set, reset, total, width } }: { date: string; on: Schemas["VacationDay"]; line: ReturnType<typeof useLane> }) {
  const box = useRef<HTMLElement>(null)
  const drag = (e: React.PointerEvent) => {
    const parent = box.current?.parentElement
    if (!parent) return
    e.currentTarget.setPointerCapture(e.pointerId)
    const right = parent.getBoundingClientRect().right - 12
    const move = (ev: PointerEvent) => set((right - ev.clientX) / total)
    const up = () => (window.removeEventListener("pointermove", move), window.removeEventListener("pointerup", up))
    window.addEventListener("pointermove", move)
    window.addEventListener("pointerup", up)
  }
  const key = (e: React.KeyboardEvent) => {
    const to = { ArrowLeft: share + STEP, ArrowRight: share - STEP, Home: LANE.maxShare, End: 0.05 }[e.key]
    if (to === undefined) return
    e.preventDefault()
    set(Math.min(LANE.maxShare, to))
  }
  return (
    <section
      ref={box}
      role="region"
      aria-label={`${on.name}, ${dayWords(date)}: the day's list`}
      className="fr-scroll-column"
      style={{ position: "absolute", right: 12, top: 60, bottom: 0, width, zIndex: 5, display: "flex", flexDirection: "column", gap: 12, padding: `14px 16px ${dockRoom(120)}`, overflowY: "auto", background: "var(--color-surface)", borderRadius: "var(--radius-lg) var(--radius-lg) 0 0" }}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Drag to share the room between your hours and the list"
        aria-valuenow={Math.round(share * 100)}
        aria-valuemin={5}
        aria-valuemax={Math.round(LANE.maxShare * 100)}
        tabIndex={0}
        title="Drag to share the room; double-click puts it back"
        className="fr-split"
        onPointerDown={drag}
        onKeyDown={key}
        onDoubleClick={reset}
        style={{ position: "absolute", left: -10, top: 0, bottom: 0, width: 12, cursor: "col-resize", touchAction: "none" }}
      />
      <BreakDayList date={date} on={on} />
    </section>
  )
}
