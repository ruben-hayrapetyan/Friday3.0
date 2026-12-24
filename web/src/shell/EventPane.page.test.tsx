// @vitest-environment happy-dom
// The event's drawer (24 Dec, the audit): what it asks and sends of an event that repeats, two clicks on Delete, a last
// day before the first, and an event What if made, which is the change's to put another way or take out.
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { onePage, refused } from "@/test/onePage"
import { whatIf } from "@/whatif/store"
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
