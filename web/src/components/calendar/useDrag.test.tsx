// @vitest-environment happy-dom
// Where a drag can be let go: what's under the pointer, as far as it means something for what's dragged (23 Dec, the
// audit: a task's top edge let go a little too high, over the day's header, gave the task that day as its due; over the
// sidebar, it was unpinned). An edge changes times, so it lands only on the calendar.
import { act, cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { type Drag, DragProvider, goesBack, useDragging } from "./useDrag"

afterEach(cleanup)

function Handle(from: Pick<Drag, "kind" | "event" | "group">) {
  const { drag, begin } = useDragging()
  return (
    <>
      <div data-testid="handle" onPointerDown={(e) => begin(e, { ...from, start: 600, end: 660, grab: 0, itemId: 7, blockKey: "T7@x", title: "Essay" })} />
      <span data-testid="over">{drag ? `${drag.over} ${drag.day}` : "none"}</span>
      <div data-testid="head" data-drop-day="2026-11-14" />
      <div data-testid="sidebar" data-drop="todo" />
      <div data-testid="column" data-top-min="0" />
    </>
  )
}

/** Dragged from its handle to `place` and let go: what was shown on the way, and what the drop was given. */
function dragged(from: Pick<Drag, "kind" | "event" | "group">, place: "head" | "sidebar" | "column") {
  const dropped: Drag[] = []
  render(<DragProvider onDrop={(d) => dropped.push(d)}><Handle {...from} /></DragProvider>)
  document.elementsFromPoint = () => [screen.getByTestId(place)]
  const at = (type: string, on: EventTarget, x: number, y: number) => act(() => void on.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y, button: 0, bubbles: true })))
  at("pointerdown", screen.getByTestId("handle"), 0, 0)
  at("pointermove", window, 5, 40)
  const shown = screen.getByTestId("over").textContent
  at("pointerup", window, 5, 40)
  return { shown, drop: dropped[0] }
}

describe("a block's or an event's edge", () => {
  it.each([["resize"], ["resize-top"]] as const)("%s lands nowhere on a day's header or the sidebar, and says so on the way", (kind) => {
    for (const event of [false, true]) {
      for (const place of ["head", "sidebar"] as const) {
        const { shown, drop } = dragged({ kind, event }, place)
        expect(shown).toBe("null null") // nothing lit up to take it
        expect(drop).toMatchObject({ over: null, day: null, at: null })
        cleanup()
      }
    }
  })

  it("lands on the calendar as before", () => {
    expect(dragged({ kind: "resize" }, "column").drop).toMatchObject({ over: "calendar" })
  })
})

describe("a whole block, or a to-do's row", () => {
  it("still lands on a day, to be due then, and on the sidebar", () => {
    expect(dragged({ kind: "move" }, "head").drop).toMatchObject({ over: "day", day: "2026-11-14" })
    cleanup()
    expect(dragged({ kind: "move" }, "sidebar").drop.over).toBe("todo")
    cleanup()
    expect(dragged({ kind: "row" }, "head").drop).toMatchObject({ over: "day", day: "2026-11-14" })
  })

  it("an event moves to a day, but has no place in the to-do list; picked with tasks, they go back together", () => {
    expect(dragged({ kind: "move", event: true }, "head").drop.over).toBe("day")
    cleanup()
    expect(dragged({ kind: "move", event: true }, "sidebar").drop.over).toBeNull()
    cleanup()
    expect(dragged({ kind: "move", event: true, group: true }, "sidebar").drop.over).toBe("todo")
  })
})

describe("the sidebar's \"Drop to let Friday decide\"", () => {
  it("shows only for what it would take: not an edge being stretched, nor an event alone (23 Dec, the audit)", () => {
    expect(goesBack({ kind: "move" })).toBe(true)
    expect(goesBack({ kind: "move", event: true, group: true })).toBe(true)
    for (const kind of ["resize", "resize-top", "select", "row"] as const) expect(goesBack({ kind })).toBe(false)
    expect(goesBack({ kind: "move", event: true })).toBe(false)
  })
})
