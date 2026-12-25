// A finger drawn sideways turns the page: a day on or back over the calendar, a week over its strip (change 1, drawn 25
// Dec), as the iPhone app's do. Up and down still scrolls, and a block being carried stays the finger's.
import { type PointerEvent, useRef } from "react"
import { useDragging } from "@/components/calendar/useDrag"

const FAR = 50 // px sideways, and twice as far as it went up or down

/** What a drag across means: 1 is the next, as when a page is turned; 0, that it wasn't one. */
export function turned(dx: number, dy: number): 1 | 0 | -1 {
  return Math.abs(dx) < FAR || Math.abs(dx) < 2 * Math.abs(dy) ? 0 : dx < 0 ? 1 : -1
}

export function useSwipe(turn: (by: 1 | -1) => void) {
  const from = useRef<{ x: number; y: number } | null>(null)
  const { drag } = useDragging()
  return {
    onPointerDownCapture: (e: PointerEvent) => void (from.current = e.pointerType === "mouse" ? null : { x: e.clientX, y: e.clientY }),
    onPointerCancelCapture: () => void (from.current = null),
    onPointerUpCapture: (e: PointerEvent) => {
      const was = from.current
      from.current = null
      const by = was && !drag ? turned(e.clientX - was.x, e.clientY - was.y) : 0
      if (by) turn(by)
    },
  }
}
