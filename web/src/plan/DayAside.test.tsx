// @vitest-environment happy-dom
// 23 Dec, the audit: the day view's side panel said another thing than the calendar beside it. "Due in the next 3
// days" was only ever that day's, and said "Nothing." of a quiz due tomorrow; a deleted to-do's block and one you
// missed were both "Planned", what you timed wasn't there, a holiday was a 24-hour block from 12am, and an event's row
// did nothing when clicked. The panel lists what the calendar draws. No server here: the plan and the days are given.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Item, Schemas } from "@/api/client"
import { setDayStart } from "@/lib/dayStart"
import { never, onePage, refused } from "@/test/onePage"
import { DayAside } from "./DayAside"

const DAY = "2026-12-22" // a Tuesday; it's 3pm
type Day = Partial<Schemas["CalendarDay"]>
const calendar = (day: Day = {}, dues: Schemas["DueMarker"][] = []) =>
  ({ now: `${DAY}T15:00`, today: DAY, axis_start_min: 450, axis_end_min: 1425, days: [{ date: DAY, cap_hours: 8, pace: null, ...day }], dues }) as unknown as Schemas["CalendarOut"]
const block = (id: number, title: string, from: string, to: string, extra: Partial<Block> = {}) =>
  ({ key: `T${id}@${DAY}T${from}`, item_id: id, title, start: `${DAY}T${from}`, end: `${DAY}T${to}`, cost: {}, ...extra }) as Block
const event = (id: number, title: string, start: string, end: string, extra: Partial<Item> = {}) => ({ id, title, when: "fixed", start, end, status: "todo", tags: [], ...extra }) as unknown as Item

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function open({ blocks = [] as Block[], fixed = [] as Item[], sessions = [] as Block[], date = DAY, day = {} as Day, dues = [] as Schemas["DueMarker"][], answers = {} as Record<string, unknown> } = {}) {
  const plan = { plan_id: 1, blocks, fixed, sessions, day_hours: { [DAY]: 3 } } as unknown as Schemas["PlanOut"]
  return onePage(DAY, <DayAside date={date} calendar={calendar(day, dues)} plan={plan} />, answers)
}
const inOrder = () => screen.getByText("In order").parentElement as HTMLElement
const rows = () => within(inOrder()).queryAllByRole("button")
/** Each row as said: its time, its title, and what it is. */
const said = () => rows().map((r) => [r.children[0].textContent, ...[...r.children[2].children].map((c) => c.textContent)].join(" | "))
const count = () => screen.getByText("blocks").previousElementSibling?.textContent
const soon = () => screen.getByText("Due in the next 3 days").parentElement as HTMLElement
const due = (item_id: number, title: string, at: string) => ({ item_id, title, due: at })

describe("due in the next 3 days", () => {
  it("lists what's due today, tomorrow and the day after, not today's alone", async () => {
    const { asked } = open({
      dues: [due(1, "Email", `${DAY}T20:00`)], // all the day view itself has read
      answers: {
        calendar: ({ params }: { params: URLSearchParams }) =>
          params.get("start") === DAY && Number(params.get("days")) === 3
            ? calendar({}, [due(3, "Essay", "2026-12-24T17:00"), due(1, "Email", `${DAY}T20:00`), due(2, "Quiz notes", "2026-12-23T17:00"), due(4, "Far off", "2026-12-25T09:00")])
            : calendar(),
      },
    })
    await waitFor(() => expect(soon().textContent).toContain("Quiz notes"))
    expect([...soon().children].slice(1).map((r) => r.children[0].textContent)).toEqual(["Email", "Quiz notes", "Essay"])
    expect(asked.filter((a) => a.name === "calendar")).toHaveLength(1)
  })
  it("doesn't say Nothing before it has read them", async () => {
    open({ answers: { calendar: never } })
    await new Promise((r) => setTimeout(r, 20))
    expect(soon().textContent).not.toContain("Nothing")
  })
  it("says Nothing when there is nothing, and that it couldn't read them when it couldn't", async () => {
    open({ answers: { calendar: calendar() } })
    await waitFor(() => expect(soon().textContent).toContain("Nothing."))
    cleanup()
    open({ answers: { calendar: () => refused("no", 500) } })
    await waitFor(() => expect(soon().textContent).toContain("Couldn’t read what’s due."))
    expect(soon().textContent).not.toContain("Nothing.")
  })
})

describe("the day's things in order", () => {
  it("are the ones the calendar draws, each by what became of it", () => {
    open({
      blocks: [
        block(1, "Deleted", "08:00", "09:00", { state: "gone" }),
        block(2, "Timed over", "09:00", "10:00", { state: "timed" }),
        block(3, "Missed one", "10:00", "11:00", { state: "missed" }),
        block(4, "Done one", "11:00", "11:30", { state: "done" }),
        block(5, "Later", "16:00", "17:00"),
        block(6, "Held", "17:00", "18:00", { pinned: "locked" }),
        block(7, "Another day's", "10:00", "11:00", { start: "2026-12-23T10:00", end: "2026-12-23T11:00" }),
      ],
      sessions: [{ ...block(2, "Timed over", "12:00", "13:00"), key: `S2@${DAY}T12:00` }],
      fixed: [event(20, "Lecture", `${DAY}T14:00`, `${DAY}T15:00`), event(21, "Skipped lab", `${DAY}T13:00`, `${DAY}T14:00`, { left_out: "skipped" })],
    })
    expect(said()).toEqual([
      "10am | Missed one | 1h, Missed",
      "11am | Done one | 30m, Done",
      "12pm | Timed over | 1h, Timed",
      "2pm | Lecture | 1h, Fixed time",
      "4pm | Later | 1h, Planned",
      "5pm | Held | 1h, Locked",
    ])
    expect(count()).toBe("6")
  })
  it("a meal you ate, where you ate it, in its routine's place", async () => {
    open({
      blocks: [block(30, "Lunch", "12:00", "12:30", { preset: "Routine" })],
      answers: { meals: { on: true, days: [{ date: DAY, meals: [{ id: 9, kind: "lunch", date: DAY, start: `${DAY}T13:10`, end: `${DAY}T13:40`, minutes: 30, skipped: false, item_id: 30, nth: 1 }] }], eating: null } },
    })
    await waitFor(() => expect(said()).toEqual(["1:10pm | Lunch | 30m, Done"]))
  })
  it("none of a break day's planned work, which isn't drawn either", () => {
    open({ blocks: [block(5, "Later", "16:00", "17:00")], day: { vacation: { id: 1, name: "Winter break", mode: "off", things: 0 } } as unknown as Day })
    expect(rows()).toHaveLength(0)
  })
  it("a whole-day event first, as all day, on each of its days, and out of the count", () => {
    const trip = event(40, "Trip", "2026-12-21T00:00", "2026-12-23T00:00")
    open({ blocks: [block(5, "Later", "16:00", "17:00")], fixed: [trip] })
    expect(said()).toEqual(["all day | Trip | Fixed time", "4pm | Later | 1h, Planned"])
    expect(count()).toBe("1")
    cleanup()
    open({ fixed: [trip] })
    expect(count()).toBe("0")
    expect(document.body.textContent).not.toContain("last block ends")
    cleanup()
    open({ fixed: [trip], date: "2026-12-23" }) // it ended as this day began
    expect(rows()).toHaveLength(0)
  })
  it("an event over several days on each of them: from its start, all day, until its end", () => {
    const hackathon = event(41, "Hackathon", "2026-12-21T17:00", "2026-12-23T14:00")
    open({ fixed: [hackathon] })
    expect(said()).toEqual(["all day | Hackathon | Fixed time"])
    cleanup()
    open({ fixed: [hackathon], date: "2026-12-23" })
    expect(said()).toEqual(["until 2pm | Hackathon | Fixed time"])
    cleanup()
    open({ fixed: [hackathon], date: "2026-12-21" })
    expect(said()[0]).toMatch(/^5pm \| Hackathon/)
    expect(document.body.textContent, "it doesn't end that day").not.toContain("last block ends")
  })
  it("the last block to end, not the last to begin", () => {
    open({ blocks: [block(5, "Reading", "14:00", "15:00")], fixed: [event(42, "Open house", `${DAY}T13:00`, `${DAY}T21:00`, { left_out: "through" })] })
    expect(document.body.textContent).toContain("last block ends 9pm")
  })
  it("each opens its card, an event's too", () => {
    const { shell } = open({ blocks: [block(5, "Later", "16:00", "17:00")], fixed: [event(20, "Lecture", `${DAY}T14:00`, `${DAY}T15:00`)] })
    fireEvent.click(rows()[0])
    expect(shell().selected).toMatchObject({ key: "F20", item_id: 20, start: `${DAY}T14:00`, end: `${DAY}T15:00` })
    fireEvent.click(rows()[1])
    expect(shell().selected?.key).toBe(`T5@${DAY}T16:00`)
  })
})

describe("what's over", () => {
  it("dims as its time ends, without waiting for something else to change (24 Dec, the audit)", () => {
    vi.useRealTimers()
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] })
    vi.setSystemTime(new Date(2026, 11, 22, 15, 0))
    open({ blocks: [block(3, "Before", "13:00", "14:00"), block(5, "Now", "14:00", "15:01"), block(6, "Later", "16:00", "17:00")] })
    const dimmed = () => rows().map((r) => r.style.opacity)
    expect(dimmed()).toEqual(["0.55", "1", "1"])
    act(() => void vi.advanceTimersByTime(2 * 60_000))
    expect(dimmed()).toEqual(["0.55", "0.55", "1"])
  })
})
