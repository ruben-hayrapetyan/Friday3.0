// Drag on pointer events, no library (DESIGN §18.4). One drag at a time, shared by the calendar and the to-do pane:
// day columns carry `data-top-min` (the minute at their top), the pane `data-drop="todo"`, and whole days (month
// cells, the mini month, day headers) `data-drop-day` with their date: a task dropped there is due that day
//.

import { createContext, type ReactNode, useCallback, useContext, useRef, useState } from "react"
import { type DragStart, dragged } from "@/lib/drag"
import { ROW_MIN } from "@/lib/time"
import { PX as PX_PER_MIN } from "@/plan/Pieces"

export interface Drag extends DragStart {
  itemId: number | null // null for a selection of empty time
  blockKey: string | null
  title: string
  locked: boolean // Shift held: pin as locked
  at: { start: number; end: number } | null // where it would land in the calendar
  over: "calendar" | "todo" | "day" | null
  day: string | null // the date of the day it's over
  moved: boolean
  x: number
  y: number
  group?: boolean // a picked block, carrying the others picked with it (plan/picks.ts)
  rows?: Row[] // to-do rows picked together in the drawer, planned one after another where they're dropped
  event?: boolean // an event's edge (29 Oct): its new time is saved as typing it over the event saves it
}

export interface Row {
  id: number
  title: string
  length: number // minutes
}

export type DropHandler = (drag: Drag) => void

interface DragApi {
  drag: Drag | null
  begin: (e: React.PointerEvent, from: Omit<Drag, "at" | "over" | "day" | "moved" | "locked" | "x" | "y">) => void
}

const DragContext = createContext<DragApi>({ drag: null, begin: () => {} })

export const useDragging = () => useContext(DragContext)

/** The calendar minute under the pointer, "todo", a whole day, or nothing. */
export function pointAt(x: number, y: number): number | "todo" | { day: string } | null {
  for (const el of document.elementsFromPoint(x, y)) {
    if (!(el instanceof HTMLElement)) continue
    if (el.dataset.drop === "todo") return "todo"
    if (el.dataset.dropDay) return { day: el.dataset.dropDay }
    if (el.dataset.topMin) return Number(el.dataset.topMin) + (y - el.getBoundingClientRect().top) / PX_PER_MIN
  }
  return null
}

/** Whether letting go on the to-do list gives it back to Friday: a whole block, or picked things with one among them.
 * Not an edge, and not an event alone, which Friday doesn't plan. */
export const goesBack = (drag: Pick<Drag, "kind" | "event" | "group">): boolean => drag.kind === "move" && (!drag.event || !!drag.group)

/** Where what's dragged would land: what's under the pointer, as far as that means something for it. An edge changes
 * times, so it lands only on the calendar (23 Dec, the audit: a task's top edge let go over the day's header gave the
 * task that day as its due, and over the sidebar unpinned it); an event has no place in the to-do list. */
function landing(drag: Drag, point: ReturnType<typeof pointAt>): Pick<Drag, "over" | "day" | "at"> {
  const nowhere = { over: null, day: null, at: null }
  if (point === null) return nowhere
  if (typeof point === "number") return { over: "calendar", day: null, at: dragged(drag, point) }
  if (drag.kind === "resize" || drag.kind === "resize-top") return nowhere
  if (point === "todo") return drag.kind === "row" || goesBack(drag) ? { over: "todo", day: null, at: null } : nowhere
  return { over: "day", day: point.day, at: null }
}

/** The calendar minute under a pointer event. */
export function minuteAt(e: React.PointerEvent): number {
  const found = pointAt(e.clientX, e.clientY)
  return typeof found === "number" ? found : 0
}

// A click follows the pointerup that ends a short drag inside a block; it shouldn't also open the drawer.
let draggedAt = 0
export const justDragged = () => Date.now() - draggedAt < 300

/** How long a finger rests on something before it picks it up. Moved sooner, it scrolls. */
export const HOLD_MS = 400

/** `pickUp` once the finger that came down at `e` has been held still a moment (23 Dec, the audit: a swipe over the
 * drawer's rows picked one up, so the list couldn't be scrolled). */
function whenHeld(e: React.PointerEvent, pickUp: () => void) {
  const from = { x: e.clientX, y: e.clientY }
  let held = false
  const wait = window.setTimeout(() => ((held = true), navigator.vibrate?.(10), pickUp()), HOLD_MS)
  const moved = (ev: PointerEvent) => !held && Math.hypot(ev.clientX - from.x, ev.clientY - from.y) > 8 && over()
  const still = (ev: Event) => held && ev.preventDefault() // the list stays put under a row being carried
  // the menu some systems bring up under a held finger isn't a ctrl-click's, which ends a drag
  const menu = (ev: Event) => (ev.preventDefault(), ev.stopPropagation())
  const over = () => {
    window.clearTimeout(wait)
    window.removeEventListener("pointermove", moved)
    window.removeEventListener("touchmove", still)
    window.removeEventListener("contextmenu", menu, true)
    window.removeEventListener("pointerup", over)
    window.removeEventListener("pointercancel", over)
  }
  window.addEventListener("pointermove", moved)
  window.addEventListener("touchmove", still, { passive: false })
  window.addEventListener("contextmenu", menu, true)
  window.addEventListener("pointerup", over)
  window.addEventListener("pointercancel", over)
}

export function DragProvider({ onDrop, children }: { onDrop: DropHandler; children: ReactNode }) {
  const [drag, setDrag] = useState<Drag | null>(null)
  const current = useRef<Drag | null>(null)
  const show = (next: Drag | null) => {
    current.current = next
    setDrag(next)
  }
  const start = useCallback<DragApi["begin"]>(
    (e, from) => {
      if (e.button !== 0) return
      e.preventDefault()
      const origin = { x: e.clientX, y: e.clientY }
      show({ ...from, at: null, over: null, day: null, moved: false, locked: e.shiftKey, x: e.clientX, y: e.clientY })
      const move = (ev: PointerEvent) => {
        const was = current.current
        if (!was) return
        show({
          ...was,
          ...landing(was, pointAt(ev.clientX, ev.clientY)),
          moved: was.moved || Math.hypot(ev.clientX - origin.x, ev.clientY - origin.y) > 4,
          locked: ev.shiftKey,
          x: ev.clientX,
          y: ev.clientY,
        })
      }
      const end = () => {
        window.removeEventListener("pointermove", move)
        window.removeEventListener("pointerup", up)
        window.removeEventListener("pointercancel", cancel)
        window.removeEventListener("contextmenu", cancel)
        const done = current.current
        show(null)
        return done
      }
      const up = () => {
        const done = end()
        if (done?.moved) draggedAt = Date.now()
        if (done) onDrop(done)
      }
      // the pointer taken away (a ctrl-click's menu, the system): nothing dropped, and no drag left waiting for the
      // next click
      const cancel = () => void end()
      window.addEventListener("pointermove", move)
      window.addEventListener("pointerup", up)
      window.addEventListener("pointercancel", cancel)
      window.addEventListener("contextmenu", cancel)
    },
    [onDrop],
  )
  // a finger (or a pen) holds first, on a row or on the calendar, as a swipe there scrolls or turns the day; a mouse
  // picks up at once
  const begin = useCallback<DragApi["begin"]>((e, from) => (e.pointerType === "touch" || e.pointerType === "pen" ? whenHeld(e, () => start(e, from)) : start(e, from)), [start])
  return <DragContext.Provider value={{ drag, begin }}>{children}</DragContext.Provider>
}

export function selectionFrom(minute: number): DragStart {
  const start = Math.floor(minute / ROW_MIN) * ROW_MIN
  return { kind: "select", start, end: start + ROW_MIN, grab: 0 }
}
