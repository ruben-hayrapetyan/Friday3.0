// @vitest-environment happy-dom
// The month page's title and place (22 Dec, the user: "the scrolling on the months, on the friday app is really bad"),
// on a page whose weeks are 100px high and that shows six of them: which month the title says as you scroll, while it
// glides, and when midnight brings a new one.
import { act, cleanup, render } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { CalendarPlace } from "@/shell/ShellContext"
import { monthStart, useMonthScroll, weekStart } from "./monthScroll"

const WEEK = 100
const PAGE = 600

let box: HTMLDivElement
let weeks: string[] = []
let title = ""
let setToday: (day: string) => void = () => {}
let setPlace: (place: CalendarPlace) => void = () => {}

function Page({ from }: { from: string }) {
  const [today, day] = useState(from)
  const [at, place] = useState<CalendarPlace>({ view: "month", first: null })
  setToday = day
  setPlace = place
  const month = monthStart(at.first ?? today)
  title = month
  const scroll = useMonthScroll({ at, month, offset: 0, onPlace: place })
  weeks = scroll.weeks
  return (
    <div ref={(el) => void ((scroll.box as { current: HTMLDivElement | null }).current = el, el && (box = el))}>
      <div ref={scroll.list}>
        {scroll.weeks.map((w) => (
          <div key={w} data-week={w} />
        ))}
      </div>
    </div>
  )
}

const topOf = (month: string) => weeks.indexOf(weekStart(month, 0)) * WEEK
/** The page moved there, as a wheel does it. */
const scrollTo = (top: number) =>
  act(() => {
    box.dispatchEvent(new Event("wheel"))
    box.scrollTop = top
    box.dispatchEvent(new Event("scroll"))
  })
const frames = (ms: number) => act(() => void vi.advanceTimersByTime(ms))

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockImplementation(function (this: HTMLElement) {
    return this.dataset.week ? weeks.indexOf(this.dataset.week) * WEEK : 0
  })
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(PAGE)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe("the month page", () => {
  it("opens on this month's first week", () => {
    render(<Page from="2026-12-31" />)
    expect([title, box.scrollTop]).toEqual(["2026-12-01", topOf("2026-12-01")])
  })

  it("says the month 0.4 of the way down the page: neither its top row's nor its last's", () => {
    render(<Page from="2026-12-31" />)
    // the line is 240px down: January's first week reaches it from 240px above its own top
    scrollTo(topOf("2027-01-01") - 0.4 * PAGE - 1)
    expect(title).toBe("2026-12-01")
    scrollTo(topOf("2027-01-01") - 0.4 * PAGE)
    expect(title).toBe("2027-01-01")
    scrollTo(topOf("2027-01-01") - 0.4 * PAGE - 1)
    expect(title, "and back").toBe("2026-12-01")
  })

  it("while it glides to a month, the title keeps saying where it's going, not the months it passes", () => {
    render(<Page from="2026-12-31" />)
    act(() => setPlace({ view: "month", first: "2027-03-01" }))
    const said = new Set<string>()
    let moved = 0
    for (let ms = 0; ms < 1000; ms += 16) {
      const was = box.scrollTop
      frames(16)
      act(() => void box.dispatchEvent(new Event("scroll")))
      if (box.scrollTop !== was) moved++
      said.add(title)
    }
    expect(moved, "it glided").toBeGreaterThan(5)
    expect([...said]).toEqual(["2027-03-01"])
    expect(box.scrollTop).toBe(topOf("2027-03-01"))
  })

  it("your own hand on the page ends a glide where it is", () => {
    render(<Page from="2026-12-31" />)
    act(() => setPlace({ view: "month", first: "2027-03-01" }))
    frames(64)
    act(() => void box.dispatchEvent(new Event("wheel")))
    const at = box.scrollTop
    frames(1000)
    expect(box.scrollTop).toBe(at)
    expect(at).toBeLessThan(topOf("2027-03-01"))
  })

  it("goes to the new month when midnight brings one, as its title does", () => {
    // left open on New Year's Eve: the title said January over December's weeks
    render(<Page from="2026-12-31" />)
    act(() => setToday("2027-01-01"))
    frames(1000)
    expect([title, box.scrollTop]).toEqual(["2027-01-01", topOf("2027-01-01")])
  })

  it("but stays where you went yourself, and through a midnight inside the month", () => {
    render(<Page from="2026-12-30" />)
    act(() => setToday("2026-12-31"))
    frames(1000)
    expect([title, box.scrollTop]).toEqual(["2026-12-01", topOf("2026-12-01")])
    scrollTo(topOf("2027-02-01"))
    expect(title).toBe("2027-02-01")
    act(() => setToday("2027-01-01"))
    frames(1000)
    expect([title, box.scrollTop]).toEqual(["2027-02-01", topOf("2027-02-01")])
  })
})
