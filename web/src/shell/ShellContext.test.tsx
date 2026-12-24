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

// 24 Dec, the audit
describe("what you were writing, set aside for the list", () => {
  const typed = (title: string) => ({ ...draftAt("2026-11-12T14:00"), title })
  const page = () => {
    const { shell } = onePage("2026-11-12", null)
    const list = (on: boolean) => act(() => shell().setDrawer(on))
    const event = (draft: ReturnType<typeof saved> | null) => act(() => shell().setEvent(draft))
    return { shell, list, event }
  }
  it("is still back when another event was only looked at meanwhile (it was gone without a word)", () => {
    const { shell, list, event } = page()
    const dentist = typed("Dentist")
    event(dentist)
    list(true)
    event(saved())
    list(true) // T again, for the list
    list(false)
    expect(shell().event).toEqual(dentist)
  })
  it("two of them are back in turn: the last one, then, that one closed, the one before", () => {
    const { shell, list, event } = page()
    const [dentist, haircut] = [typed("Dentist"), typed("Haircut")]
    event(dentist)
    list(true)
    event(haircut)
    list(true)
    list(false)
    expect(shell().event).toEqual(haircut)
    act(() => shell().closeEvent(haircut.opened))
    expect([shell().event, shell().drawer]).toEqual([dentist, false])
    act(() => shell().closeEvent(dentist.opened))
    expect(shell().event).toBeNull()
  })
  it("an event opened from the list and closed leaves the list there, and what's aside for when it closes", () => {
    const { shell, list, event } = page()
    const dentist = typed("Dentist")
    event(dentist)
    list(true)
    const looked = saved()
    event(looked)
    act(() => shell().closeEvent(looked.opened))
    expect([shell().event, shell().drawer]).toEqual([null, true])
    list(false)
    expect(shell().event).toEqual(dentist)
  })
  it("added meanwhile, isn't back as a draft to add again", () => {
    const { shell, list, event } = page()
    const dentist = typed("Dentist")
    event(dentist)
    list(true)
    act(() => shell().closeEvent(dentist.opened)) // its answer is in: added
    list(false)
    expect(shell().event).toBeNull()
  })
  it("an event closed is that one alone, not another opened since", () => {
    const { shell, event } = page()
    const other = typed("Haircut")
    event(other)
    act(() => shell().closeEvent(typed("Dentist").opened))
    expect(shell().event).toEqual(other)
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
