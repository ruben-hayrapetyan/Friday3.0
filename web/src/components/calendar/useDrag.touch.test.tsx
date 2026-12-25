// @vitest-environment happy-dom
// 23 Dec, the audit: a finger swiped over the to-do drawer's rows picked one up instead of scrolling the list. A swipe
// scrolls; a finger held still a moment picks the row up, and then the list stays put under it.
import { act, cleanup, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { type Drag, DragProvider, HOLD_MS, useDragging } from "./useDrag"

beforeEach(() => void vi.useFakeTimers())
afterEach(() => (cleanup(), vi.useRealTimers()))

function Handle({ kind }: { kind: Drag["kind"] }) {
  const { drag, begin } = useDragging()
  return (
    <div data-testid="row" onPointerDown={(e) => begin(e, { kind, start: 0, end: 60, grab: 0, itemId: 7, blockKey: null, title: "Essay" })}>
      {drag ? "carried" : "still"}
    </div>
  )
}
const dropped: Drag[] = []
function start(kind: Drag["kind"] = "row") {
  dropped.length = 0
  render(<DragProvider onDrop={(d) => dropped.push(d)}><Handle kind={kind} /></DragProvider>)
  document.elementsFromPoint = () => []
}
const row = () => screen.getByTestId("row")
const fire = (type: string, y: number, pointerType = "touch", on: EventTarget = window) => {
  const e = new PointerEvent(type, { clientX: 5, clientY: y, button: 0, bubbles: true, cancelable: true, pointerType })
  act(() => void on.dispatchEvent(e))
  return e
}
const wait = (ms: number) => act(() => void vi.advanceTimersByTime(ms))
const scrolls = () => {
  const e = new Event("touchmove", { bubbles: true, cancelable: true })
  row().dispatchEvent(e)
  return !e.defaultPrevented
}

it("a swipe scrolls: nothing is picked up, then or later, and nothing dropped", () => {
  start()
  expect(fire("pointerdown", 0, "touch", row()).defaultPrevented).toBe(false)
  fire("pointermove", 30)
  expect(row().textContent).toBe("still")
  expect(scrolls()).toBe(true)
  wait(HOLD_MS * 2)
  fire("pointermove", 60)
  fire("pointerup", 60)
  expect(row().textContent).toBe("still")
  expect(dropped).toEqual([])
})

it("a finger held still picks the row up, the list stays put, and letting go drops it", () => {
  start()
  fire("pointerdown", 0, "touch", row())
  fire("pointermove", 3) // a finger is never quite still
  wait(HOLD_MS)
  expect(row().textContent).toBe("carried")
  expect(scrolls()).toBe(false)
  // the menu a held finger brings up on some systems doesn't end the drag
  expect(fire("contextmenu", 3, "touch", row()).defaultPrevented).toBe(true)
  fire("pointermove", 40)
  fire("pointerup", 40)
  expect(dropped).toHaveLength(1)
  expect(dropped[0]).toMatchObject({ itemId: 7, moved: true })
  expect(scrolls()).toBe(true)
})

it("a tap, and a scroll the browser takes over, pick nothing up", () => {
  for (const end of ["pointerup", "pointercancel"]) {
    start()
    fire("pointerdown", 0, "touch", row())
    fire(end, 0)
    wait(HOLD_MS * 2)
    expect(row().textContent).toBe("still")
    expect(dropped).toEqual([])
    cleanup()
  }
})

it("a mouse still picks it up at once; a finger holds a block on the calendar, or its hours, as it does a row", () => {
  // (25 Dec, change 1: on a phone a finger on the calendar scrolls it, so it can't take hold of what it lands on)
  start()
  fire("pointerdown", 0, "mouse", row())
  expect(row().textContent).toBe("carried")
  fire("pointerup", 0, "mouse")
  cleanup()
  for (const kind of ["move", "resize", "select"] as const) {
    start(kind)
    fire("pointerdown", 0, "touch", row())
    expect(row().textContent).toBe("still")
    fire("pointermove", 30)
    fire("pointerup", 30)
    expect(dropped).toEqual([])
    fire("pointerdown", 0, "touch", row())
    wait(HOLD_MS)
    expect(row().textContent).toBe("carried")
    fire("pointerup", 0)
    cleanup()
  }
})
