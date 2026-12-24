// @vitest-environment happy-dom
// The event's drawer (24 Dec, the audit): what it asks and sends of an event that repeats, two clicks on Delete, a last
// day before the first, and an event What if made, which is the change's to put another way or take out.
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { onePage, refused } from "@/test/onePage"
import { placeholder, whatIf } from "@/whatif/store"
import { draftAt, draftOf } from "./eventDraft"
import { EventPane } from "./EventPane"
import { type EventDraft, useShell } from "./ShellContext"

const TODAY = "2026-11-10" // a Tuesday
const gym = (more: object = {}) => draftOf({ id: 7, title: "Gym", start: "2026-11-12T14:00", end: "2026-11-12T15:00", series_id: null, color: null, notes: "", alert_min: 10, ...more } as never)
const weekly = { id: 3, title: "Gym", rule: "FREQ=WEEKLY;BYDAY=TH", pattern: "Every Thursday", external: false, ends: null, left: null, next: "2026-11-12" }

function Page() {
  const { event } = useShell()
  return event && <EventPane key={event.opened} draft={event} />
}
function open(draft: EventDraft, answers: Record<string, unknown> = {}) {
  const page = onePage(TODAY, <Page />, { settings: {}, calendars: [], mac_calendars: [], vacations: { vacations: [] }, series_list: [weekly], item: {}, fit: { verdict: "fits", said: "Fits: no deadline gets later", exact: false }, ...answers })
  act(() => page.shell().setEvent(draft))
  const sent = (name: string) => page.asked.filter((a) => a.name === name).map((a) => a.body)
  return { ...page, sent, user: userEvent.setup() }
}
type User = ReturnType<typeof userEvent.setup>
async function pick(user: User, menu: string, option: string | RegExp) {
  await user.click(await screen.findByRole("button", { name: menu }))
  await user.click(screen.getByRole("option", { name: option }))
}
const done = { command_id: 1, result: { message: "Done", description: "Every Thursday" } }

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 10, 10, 10, 0))
})
afterEach(() => {
  act(() => (whatIf.stop(), whatIf.here(false)))
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe("whether you have time for a new event that repeats", () => {
  it("is asked of the repeat it will add, not of its first time alone", async () => {
    const { sent } = open({ ...draftAt("2026-11-10T08:00", "2026-11-10T20:00"), title: "Shift", every: "rrule:FREQ=DAILY" })
    await screen.findByText(/^Fits/)
    expect(sent("fit")[0]).toMatchObject({ command: "add", input: { title: "Shift", start: "2026-11-10T08:00", every: "rrule:FREQ=DAILY" } })
  })
  it("of one that doesn't, says nothing of repeating", async () => {
    const { sent } = open({ ...draftAt("2026-11-10T08:00"), title: "Shift" })
    await screen.findByText(/^Fits/)
    expect(sent("fit")[0]).toMatchObject({ input: { title: "Shift" } })
    expect((sent("fit")[0] as { input: object }).input).not.toHaveProperty("every")
  })
  it("another day offered takes its repeat to that day", async () => {
    const { user, shell } = open(
      { ...draftAt("2026-11-12T14:00", "2026-11-12T17:00"), title: "Shift", every: "rrule:FREQ=WEEKLY;BYDAY=TH" },
      { fit: { verdict: "late", said: "Makes Essay late", exact: false, instead: [{ start: "2026-11-13T14:00", end: "2026-11-13T17:00" }] } },
    )
    await screen.findByText("Nothing gets later at")
    await user.click(screen.getByRole("button", { name: /2pm$/ }))
    expect(shell().event).toMatchObject({ start: "2026-11-13T14:00", every: "rrule:FREQ=WEEKLY;BYDAY=FR" })
  })
})

describe("an event that repeats already", () => {
  it("isn't offered Doesn't repeat, which did nothing: Ends and Delete do that", async () => {
    const { user } = open(gym({ series_id: 3 }))
    await user.click(await screen.findByRole("button", { name: "Repeats" }))
    expect(screen.queryByRole("option", { name: "Doesn't repeat" })).toBeNull()
    expect(screen.getByRole("option", { name: "Every day" })).toBeTruthy()
  })
  it("made once, it is", async () => {
    const { user } = open(gym())
    await user.click(await screen.findByRole("button", { name: "Repeats" }))
    expect(screen.getByRole("option", { name: "Doesn't repeat" })).toBeTruthy()
  })

  it("an end set after a new pattern was picked is the new pattern's too", async () => {
    const { user, sent } = open(gym({ series_id: 3 }), { series_end: done, series_edit: done })
    await pick(user, "Repeats", "Every day")
    await pick(user, "Ends", /^End of this month/)
    await waitFor(() => expect(sent("series_end")).toEqual([{ id: 3, last: "2026-11-30", times: null }]))
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(screen.getByRole("button", { name: "This and later times" }))
    await waitFor(() => expect(sent("series_edit")).toHaveLength(1))
    expect(sent("series_edit")[0]).toMatchObject({ id: 3, every: "rrule:FREQ=DAILY;UNTIL=20261130T235959" })
  })
  it("Never, after a pattern was picked with the old end on it, takes that end off", async () => {
    const ending = { ...weekly, rule: "FREQ=WEEKLY;BYDAY=TH;UNTIL=20261210T235959", ends: "2026-12-10" }
    const { user, shell } = open(gym({ series_id: 3 }), { series_list: [ending], series_end: done })
    await pick(user, "Repeats", "Every day")
    expect(shell().event?.every).toBe("rrule:FREQ=DAILY;UNTIL=20261210T235959")
    await pick(user, "Ends", "Never")
    expect(shell().event?.every).toBe("rrule:FREQ=DAILY")
  })
  it("a pattern picked, then its own again, with another end meanwhile, isn't a new pattern", async () => {
    const { user, sent } = open(gym({ series_id: 3 }), { series_end: done })
    await pick(user, "Repeats", "Every day")
    await pick(user, "Repeats", "Every week on Thursday")
    await pick(user, "Ends", /^End of this month/)
    await user.click(screen.getByRole("button", { name: "Save" }))
    expect(screen.queryByRole("group", { name: "Change which times" })).toBeNull() // nothing left to save: it closed
    expect(sent("series_edit")).toEqual([])
  })
})

describe("Delete, clicked twice before Friday answers", () => {
  it.each([
    ["drop", gym(), "Delete"],
    ["skip", gym({ series_id: 3 }), "Just this one"],
    ["series_delete", gym({ series_id: 3 }), "From this one on"],
  ])("sends one %s", async (command, draft, last) => {
    let answer!: (out: unknown) => void
    const { user, sent, shell } = open(draft, { [command]: () => new Promise((go) => (answer = go)) })
    await user.click(screen.getByRole("button", { name: "Delete" }))
    if (last !== "Delete") await user.click(screen.getByRole("button", { name: last }))
    await user.click(screen.getByRole("button", { name: last }))
    await waitFor(() => expect(sent(command)).toHaveLength(1))
    await act(async () => answer(done))
    await waitFor(() => expect(shell().event).toBeNull())
    await act(() => new Promise((r) => setTimeout(r, 30))) // the second would go once the first is answered
    expect(sent(command)).toHaveLength(1)
  })
})

describe("a new event, with the to-do list opened before Friday answers", () => {
  const dentist = () => ({ ...draftAt("2026-11-12T14:00"), title: "Dentist" })
  async function adding(answer: unknown) {
    let give!: (out: unknown) => void
    const { user, sent, shell } = open(dentist(), { add: () => new Promise((go) => (give = go)) })
    await user.click(screen.getByRole("button", { name: "Add" }))
    await waitFor(() => expect(sent("add")).toHaveLength(1))
    act(() => shell().setDrawer(true))
    await act(async () => give(answer))
    await act(() => new Promise((r) => setTimeout(r, 20)))
    act(() => shell().setDrawer(false))
    return shell
  }
  it("isn't back as a draft once it's added, to be added twice", async () => {
    const shell = await adding(done)
    expect(shell().event).toBeNull()
  })
  it("is, refused", async () => {
    const shell = await adding(refused("Friday couldn't add it"))
    expect(shell().event).toMatchObject({ id: null, title: "Dentist" })
  })
})

describe("an all-day event's days", () => {
  it("say why it can't be saved with its last day before its first", () => {
    open(gym({ start: "2026-11-06T00:00", end: "2026-11-08T00:00" }))
    const why = "Its last day is before its first"
    expect(screen.queryByText(why)).toBeNull()
    fireEvent.change(screen.getByLabelText("Last day"), { target: { value: "2026-11-05" } })
    expect(screen.getByText(why)).toBeTruthy()
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(screen.getByLabelText("Last day"), { target: { value: "2026-11-06" } })
    expect(screen.queryByText(why)).toBeNull()
  })
})

describe("an event What if made", () => {
  const answered = (created: number[], more: object = {}) =>
    whatIf.learned(whatIf.get().changes, { plan: { blocks: [], fixed: [], day_hours: {}, sessions: [] }, changes: [{ said: "", created, changed: [], ...more }], verdict: "fits", said: "Fits" } as unknown as Schemas["WhatIfOut"])
  function trying(command: string, input: Record<string, unknown>, more: object = {}) {
    act(() => {
      whatIf.start()
      whatIf.here(true)
      whatIf.stage(command, input)
      answered([501, 502, 503], more)
    })
  }
  const later = (more: object = {}) => gym({ id: 503, title: "Yoga", start: "2026-11-25T10:00", end: "2026-11-25T11:00", series_id: 9, ...more })
  /** The change itself, as the panel's pencil opens it: by its place, at its first time. */
  const change = () => later({ id: placeholder(0), start: "2026-11-11T10:00", end: "2026-11-11T11:00" })
  const inputs = () => whatIf.get().changes.map((c) => c.input)

  it("tried in words, its change moved an hour moves every time of it", async () => {
    trying("add", { text: "yoga every wed 10am" }, { start: "2026-11-11T10:00", end: "2026-11-11T11:00", every: "rrule:FREQ=WEEKLY;BYDAY=WE" })
    const { user, shell } = open(change())
    act(() => shell().setEvent((e) => e && { ...e, start: "2026-11-11T11:00", end: "2026-11-11T12:00" }))
    await user.click(screen.getByRole("button", { name: "Update" }))
    expect(inputs()).toEqual([{ text: "yoga every wed 10am", start: "2026-11-11T11:00", end: "2026-11-11T12:00", when: "fixed" }])
    expect(shell().event).toBeNull()
  })
  it("and moved to another day, its rule moves with it, which only the answer knew", async () => {
    trying("add", { text: "yoga every wed 10am" }, { start: "2026-11-11T10:00", end: "2026-11-11T11:00", every: "rrule:FREQ=WEEKLY;BYDAY=WE" })
    const { user } = open(change())
    fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-11-12" } })
    await user.click(screen.getByRole("button", { name: "Update" }))
    expect(inputs()).toEqual([{ text: "yoga every wed 10am", start: "2026-11-12T10:00", end: "2026-11-12T11:00", every: "rrule:FREQ=WEEKLY;BYDAY=TH", when: "fixed" }])
  })
  it("one time of it pressed on the calendar is that time: moved, it asks which", async () => {
    trying("add", { text: "yoga every wed 10am" }, { start: "2026-11-11T10:00", end: "2026-11-11T11:00", every: "rrule:FREQ=WEEKLY;BYDAY=WE" })
    const { user, shell } = open(later())
    act(() => shell().setEvent((e) => e && { ...e, start: "2026-11-25T11:00", end: "2026-11-25T12:00" }))
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(screen.getByRole("button", { name: "This time only" }))
    expect(whatIf.get().changes.map((c) => [c.command, c.input])).toEqual([["add", { text: "yoga every wed 10am" }], ["edit", { id: placeholder(0, 2), start: "2026-11-25T11:00", end: "2026-11-25T12:00" }]])
    expect(shell().event).toBeNull()
  })

  it("is taken out without asking which times, and doesn't say it asks", async () => {
    trying("add", { title: "Yoga", when: "fixed", start: "2026-11-11T10:00", end: "2026-11-11T11:00", every: "rrule:FREQ=WEEKLY;BYDAY=WE" })
    const { user, shell } = open(change())
    expect(screen.getByText("Tried event")).toBeTruthy()
    expect(screen.queryByText(/^Saving asks/)).toBeNull()
    await user.click(screen.getByRole("button", { name: "Take out" }))
    expect(inputs()).toEqual([])
    expect(shell().event).toBeNull()
  })

  it("by a repeat of an event you have is changed as any event is: the repeat goes on, with a change of its own", async () => {
    trying("repeat", { id: 7, every: "tue" })
    const { user } = open(later({ title: "Gym" }))
    expect(screen.queryByText("Tried event")).toBeNull()
    await user.type(screen.getByRole("textbox", { name: "Title" }), " with Sam")
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(screen.getByRole("button", { name: "This time only" }))
    expect(whatIf.get().changes.map((c) => c.command)).toEqual(["repeat", "edit"])
    expect(inputs()).toEqual([{ id: 7, every: "tue" }, { id: -3, title: "Gym with Sam" }])
  })
  it("and deleted, just that one is skipped, or the repeat isn't tried any more", async () => {
    trying("repeat", { id: 7, every: "tue" })
    const { user, shell } = open(later({ title: "Gym" }))
    await user.click(screen.getByRole("button", { name: "Delete" }))
    expect(screen.queryByRole("button", { name: "From this one on" })).toBeNull()
    await user.click(screen.getByRole("button", { name: "The whole change" }))
    expect(inputs()).toEqual([]) // never the repeat's number, which only the try knows
    act(() => (trying("repeat", { id: 7, every: "tue" }), shell().setEvent(later({ title: "Gym" }))))
    await user.click(screen.getByRole("button", { name: "Delete" }))
    await user.click(screen.getByRole("button", { name: "Just this one" }))
    expect(whatIf.get().changes.map((c) => [c.command, c.input])).toEqual([["repeat", { id: 7, every: "tue" }], ["skip", { id: -3 }]])
  })
})

// 24 Dec, the user's answer: guests and a video call were left behind without a word when an event went to another
// service's calendar (Friday can't take them along: they're the service's own)
describe("the Calendar menu says what stays behind", () => {
  const google = (id: string, name: string, more: object = {}) => ({ id, name, writable: true, on: true, account: "you@school.edu", color: null, ...more })
  const CALENDARS = { calendars: [google("classes", "Classes"), google("research", "Research")], google_calendars: [google("classes", "Classes"), google("research", "Research")], mac_calendars: [{ ...google("home", "Home"), account: "iCloud", type: "caldav" }] }
  const at = (detail: object) => open(gym({ calendar: "Classes", saves_to_calendar: true }), { ...CALENDARS, item: { item: { id: 7, title: "Gym", start: "2026-11-12T14:00", end: "2026-11-12T15:00" }, blocks: [], ...detail } })
  const lines = () => screen.getAllByRole("option").map((o) => [...o.querySelectorAll(".fr-menu-hint")].map((h) => h.textContent))
  const behind = "Its 3 guests and video call stay behind"

  it("under each calendar of another service and Only Friday, before you pick", async () => {
    const { user } = at({ stays_behind: behind, whole_to: ["classes", "research"] })
    await user.click(await screen.findByRole("button", { name: "Calendar" }))
    await waitFor(() => expect(screen.getByRole("option", { name: /^Home/ }).textContent).toContain(behind))
    expect(lines()).toEqual([["Taken off its calendar, kept here", behind], ["you@school.edu"], ["you@school.edu"], ["iCloud", behind]])
    // heard with its calendar by someone who can't see it
    expect(screen.getByRole("option", { name: new RegExp(`Home\\s*iCloud\\s*${behind}`) })).toBeTruthy()
    expect(screen.getByRole("button", { name: "Calendar" }).textContent).not.toContain("stay behind")
  })
  it("nothing for an event with none of it, nor before Friday has answered", async () => {
    const { user } = at({ stays_behind: null, whole_to: [] })
    await user.click(await screen.findByRole("button", { name: "Calendar" }))
    expect(lines().flat().join()).not.toContain("behind")
  })
  it("nor for a new event, which has nothing to leave", async () => {
    const { user } = open({ ...draftAt("2026-11-12T14:00"), title: "Shift" }, CALENDARS)
    await user.click(await screen.findByRole("button", { name: "Calendar" }))
    expect(lines().flat().join()).not.toContain("behind")
  })
})
