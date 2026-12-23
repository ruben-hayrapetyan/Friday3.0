// @vitest-environment happy-dom
// The whole-day bars (23 Dec, the audit): one you skipped looked as before, though its card said "crossed out, its time
// free"; and a pile of them, opened, grew past the calendar's foot with Show less under it.
import { cleanup, fireEvent, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import { onePage } from "@/test/onePage"
import { WholeDays } from "./WholeDays"

const WEEK = Array.from({ length: 7 }, (_, i) => `2026-12-${21 + i}`)
const event = (id: number, title: string, extra: Partial<Item> = {}) => ({ id, title, start: "2026-12-22T00:00", end: "2026-12-23T00:00", ...extra }) as unknown as Item & { start: string; end: string }
const open = (events: ReturnType<typeof event>[]) => onePage("2026-12-22", <WholeDays events={events} dates={WEEK} />)
const bar = (name: string) => screen.getByRole("button", { name })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("a whole-day event you're not going to", () => {
  it("is crossed out, as in the hours below; one Friday would skip isn't, nor one you go to", () => {
    open([event(1, "Conference", { left_out: "skipped" }), event(2, "Reading day", { left_out: "paused" }), event(3, "Fair", { left_out: "skipped", gives_way_to: "Essay" })])
    expect(["Conference", "Reading day", "Fair"].map((n) => bar(n).style.textDecoration)).toEqual(["line-through", "line-through", ""])
    expect(bar("Conference").style.background).toBe("transparent")
    cleanup()
    open([event(4, "Birthday")])
    expect([bar("Birthday").style.textDecoration, bar("Birthday").style.background]).not.toEqual(["line-through", "transparent"])
  })
})

describe("a pile of whole-day events, opened", () => {
  it("scrolls inside a part of the calendar, Show less always in reach under it", () => {
    open(Array.from({ length: 14 }, (_, i) => event(i + 1, `Day ${i + 1}`)))
    const scrolls = (el: HTMLElement | null): HTMLElement | null => (!el ? null : el.style.overflowY === "auto" ? el : scrolls(el.parentElement))
    expect(scrolls(bar("Day 1"))).toBeNull() // folded, as it was
    fireEvent.click(bar("+12 more"))
    const box = scrolls(bar("Day 14"))
    expect(box?.style.maxHeight).toBe("40vh")
    expect(box?.contains(bar("Show less"))).toBe(false)
    fireEvent.click(bar("Show less"))
    expect(screen.queryByRole("button", { name: "Day 14" })).toBeNull()
  })
  it("keeps the bars it has, opened and closed, so the one the keyboard is on isn't lost", () => {
    open(Array.from({ length: 14 }, (_, i) => event(i + 1, `Day ${i + 1}`)))
    const first = bar("Day 1")
    fireEvent.click(bar("+12 more"))
    expect(bar("Day 1")).toBe(first)
    fireEvent.click(bar("Show less"))
    expect(bar("Day 1")).toBe(first)
  })
})
