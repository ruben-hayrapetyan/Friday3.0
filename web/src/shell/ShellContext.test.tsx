// @vitest-environment happy-dom
// The plan's right side holds one thing: an open event or the to-do list (23 Dec, the audit: with an event open, N, T
// and the To-do list button changed nothing on screen, and the button lit up for a list that wasn't there).
import { act, cleanup } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { draftAt, draftOf } from "./eventDraft"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const saved = () => draftOf({ id: 7, title: "Gym", start: "2026-11-12T14:00", end: "2026-11-12T15:00", series_id: null, notes: "" } as never)

describe("the to-do list asked for with an event open", () => {
  it("takes its place, and the event only looked at is closed", () => {
    const { shell } = onePage("2026-11-12", null)
    act(() => shell().setEvent(saved()))
    expect(shell().drawer).toBe(false)
    act(() => shell().setDrawer(!shell().drawer))
    expect([shell().drawer, shell().event]).toEqual([true, null])
    act(() => shell().setDrawer(false))
    expect([shell().drawer, shell().event]).toEqual([false, null])
  })

  it("keeps what you were writing for when the list closes", () => {
    const { shell } = onePage("2026-11-12", null)
    const typed = { ...draftAt("2026-11-12T14:00"), title: "Dentist" }
    act(() => shell().setEvent(typed))
    act(() => shell().setDrawer(true))
    expect([shell().drawer, shell().event]).toEqual([true, null])
    act(() => shell().setDrawer(false))
    expect([shell().drawer, shell().event]).toEqual([false, typed])
  })

  it("says the list isn't showing while an event opened over it is, and shows it again after", () => {
    const { shell } = onePage("2026-11-12", null)
    act(() => shell().setDrawer(true))
    act(() => shell().setEvent(saved()))
    expect(shell().drawer).toBe(false)
    act(() => shell().setDrawer(!shell().drawer)) // T
    expect([shell().drawer, shell().event]).toEqual([true, null])
    act(() => shell().setEvent(saved()))
    act(() => shell().setEvent(null))
    expect(shell().drawer).toBe(true)
  })
})

describe("the calendar sent back to today", () => {
  it("takes the sidebar's list with it (it stayed on the day picked before)", () => {
    const { shell } = onePage("2026-11-12", null)
    act(() => (shell().setAgendaDay("2026-11-20"), shell().setPlace({ view: 7, first: "2026-11-20" })))
    expect(shell().agendaDay).toBe("2026-11-20")
    act(() => shell().setPlace({ view: 3, first: "2026-11-20" })) // another view of that day: still that day
    expect(shell().agendaDay).toBe("2026-11-20")
    act(() => shell().setPlace({ view: 3, first: null }))
    expect(shell().agendaDay).toBeNull()
  })
})
