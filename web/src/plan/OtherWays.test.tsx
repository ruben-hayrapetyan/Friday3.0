// @vitest-environment happy-dom
// Other ways, with no server (23 Dec, the audit): a previewed way stays on the calendar as long as the banner says
// so, whatever replans meanwhile, and shows from the month too; ways found before a pick aren't offered after it; and a
// card's little week starts early enough for your mornings.
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react"
import { useLocation, useNavigate } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Schemas } from "@/api/client"
import { setGhosts } from "@/api/events"
import { setDayStart } from "@/lib/dayStart"
import { useShell } from "@/shell/ShellContext"
import { onePage, refused } from "@/test/onePage"
import { finding } from "./finding"
import { Grid } from "./Grid"
import { OtherWaysDialog, WayBanner } from "./OtherWays"

const DAY = "2026-12-22"
const calendar = { now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: [{ date: DAY, cap_hours: 8, pace: null, bedtime: `${DAY}T23:30`, core: `${DAY}T23:45`, wake: "2026-12-23T07:00" }], dues: [] } as unknown as Schemas["CalendarOut"]
const block = (id: number, title: string, from: string, to: string, day = DAY) => ({ key: `T${id}@${day}T${from}`, item_id: id, title, start: `${day}T${from}`, end: to.includes("T") ? to : `${day}T${to}`, cost: {} }) as Block
const way = (seed: number, blocks: Block[]) => ({ weights: { spread: seed }, seed, summary: `Differs by ${seed}`, blocks, hours: 4, sessions: 3, late: {}, rule_totals: {}, signature: `s${seed}` }) as unknown as Schemas["OtherWay"]
const FIRST = way(1, [block(1, "Essay", "14:00", "15:00")])
const SECOND = way(2, [block(2, "Reading", "16:00", "17:00")])

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 10, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const settle = () => act(() => new Promise((r) => setTimeout(r, 30)))
let path = "" // the page you're on
let go: (to: string) => void
function Page() {
  const { dialog, setDialog } = useShell()
  path = useLocation().pathname
  go = useNavigate()
  const plan = { plan_id: 1, blocks: [], fixed: [], sessions: [], day_hours: {} } as unknown as Schemas["PlanOut"]
  return (
    <>
      <Grid dates={[DAY]} calendar={calendar} plan={plan} marginRight={0} />
      <WayBanner />
      {dialog === "ways" && <OtherWaysDialog onClose={() => setDialog(null)} />}
    </>
  )
}
async function open(ways = [FIRST, SECOND], answers: Record<string, unknown> = {}) {
  const page = onePage(DAY, <Page />, {
    other_way: ({ params }: { params: URLSearchParams }) => ({ way: ways[Number(params.get("seed")) - 1], tries: 6, wanted: 2 }),
    other_way_pick: { command_id: 1, generation: 2, result: { message: "Picked" } },
    meals: { on: false },
    items: [],
    ...answers,
  })
  act(() => finding.stop())
  act(() => page.shell().setDialog("ways"))
  await settle()
  const again = screen.queryByRole("button", { name: "Plan again" })
  if (again) fireEvent.click(again) // what the test before found
  await settle()
  return { ...page, asks: () => page.asked.filter((a) => a.name === "other_way").length }
}
const ways = () => screen.getByRole("dialog", { name: "Other ways" })
const button = (name: string, nth = 0) => within(ways()).getAllByRole("button", { name })[nth]
const drawn = (title: string) => screen.queryAllByText(title).length

it("says one sitting as one (23 Dec, the audit: \"1 sittings\")", async () => {
  await open([{ ...FIRST, sessions: 1 }, SECOND])
  expect(within(ways()).getAllByText(/sitting/).map((tag) => tag.textContent)).toEqual(["1 sitting", "3 sittings"])
})

describe("a way previewed", () => {
  it("stays on the calendar through a replan, until you stop it", async () => {
    const { client } = await open()
    fireEvent.click(button("Preview"))
    expect([drawn("Essay"), drawn("Previewing")]).toEqual([1, 1])
    act(() => setGhosts(client, [])) // what a replan does (api/events)
    await settle()
    expect([drawn("Essay"), drawn("Previewing")]).toEqual([1, 1])
    fireEvent.click(screen.getByRole("button", { name: "Stop previewing" }))
    expect([drawn("Essay"), drawn("Previewing")]).toEqual([0, 0])
  })
  it("picked from its banner, shows until the plan it makes, and not a moment without", async () => {
    const { client } = await open()
    fireEvent.click(button("Preview", 1))
    fireEvent.click(screen.getByRole("button", { name: "Pick this" }))
    expect([drawn("Reading"), drawn("Previewing")]).toEqual([1, 0])
    await settle()
    expect(drawn("Reading")).toBe(1)
    act(() => setGhosts(client, []))
    await settle()
    expect(drawn("Reading")).toBe(0)
  })
  it("from the month, which draws none, opens on the week around today", async () => {
    const { shell } = await open()
    act(() => shell().setPlace({ view: "month", first: "2027-02-01" }))
    fireEvent.click(button("Preview"))
    expect(shell().place).toEqual({ view: 7, first: null })
  })
  it("from another page, goes to the calendar, where it is", async () => {
    // 24 Dec, the audit: opened from Search or "See them" on To-do, Preview closed the window and nothing else happened
    const { shell } = await open()
    for (const page of ["/todo", "/settings/calendars"]) {
      act(() => (go(page), shell().setDialog("ways")))
      fireEvent.click(button("Preview"))
      expect([path, shell().way?.seed]).toEqual(["/", FIRST.seed])
    }
    act(() => shell().setDialog("ways"))
    fireEvent.click(button("Preview", 1)) // on the calendar already: stays
    expect([path, shell().way?.seed]).toEqual(["/", SECOND.seed])
  })
  it("from a week or a day, stays there", async () => {
    const { shell } = await open()
    act(() => shell().setPlace({ view: 3, first: "2026-12-24" }))
    fireEvent.click(button("Preview"))
    expect(shell().place).toEqual({ view: 3, first: "2026-12-24" })
  })
})

describe("Other ways opened again", () => {
  it("after a pick plans afresh: what it found was against the plan you left", async () => {
    const { asks, shell } = await open()
    const before = asks()
    fireEvent.click(button("Pick this"))
    await settle()
    act(() => shell().setDialog("ways"))
    await settle()
    expect(asks()).toBeGreaterThan(before)
  })
  it("after a pick Friday refused, or none, shows what it found", async () => {
    const { asks, shell } = await open([FIRST, SECOND], { other_way_pick: () => refused("no") })
    const before = asks()
    fireEvent.click(button("Pick this"))
    await settle()
    act(() => shell().setDialog("ways"))
    await settle()
    expect(asks()).toBe(before)
    expect(within(ways()).getByText("Differs by 2")).toBeTruthy()
  })
})

describe("a card's little week", () => {
  const bars = (card: number) => {
    const strip = within(ways()).getAllByLabelText("The next seven days")[card]
    return Object.fromEntries([...strip.querySelectorAll<HTMLElement>("[title]")].map((b) => [b.title.split(" ")[0], [Number.parseFloat(b.style.top), Number.parseFloat(b.style.height)]]))
  }
  it("starts at the earliest hour either way has work, the same for both, so each bar is at its own time", async () => {
    await open([way(1, [block(1, "Swim", "06:00", "07:00"), block(2, "Essay", "08:00", "09:00")]), way(2, [block(3, "Reading", "08:00", "09:00", "2026-12-24")])])
    const hour = 100 / 18 // 6am to midnight
    expect(bars(0).Swim[0]).toBeCloseTo(0)
    expect(bars(0).Essay[0]).toBeCloseTo(2 * hour)
    expect(bars(0).Essay[1]).toBeCloseTo(hour)
    expect(bars(1).Reading[0], "the other card's 8am is as far down").toBeCloseTo(2 * hour)
  })
  it("starts at 8am as ever with nothing earlier, and a bar past midnight stops at the strip's foot", async () => {
    await open([way(1, [block(1, "Late", "23:00", "2026-12-23T01:00"), block(2, "Essay", "08:00", "09:00")]), SECOND])
    expect(bars(0).Essay[0]).toBeCloseTo(0)
    const [top, height] = bars(0).Late
    expect(top).toBeCloseTo((15 / 16) * 100)
    expect(top + height).toBeCloseTo(100)
  })
})

// 24 Dec, the audit: two cards of 141 px on a phone, their buttons over each other; and the bar over a previewed way, at
// most half the window, cut the end off what's different about it, which is what it costs. The layout is the browser's:
// what lets it fit is held here.
describe("in a narrow window", () => {
  it("the cards go one under another once they're too narrow for their buttons, which wrap", async () => {
    await open()
    const cards = button("Preview").closest(".fr-well")?.parentElement as HTMLElement
    const least = /^repeat\(auto-fit, minmax\(min\((\d+)px, 100%\), 1fr\)\)$/.exec(cards.style.gridTemplateColumns)?.[1]
    expect(Number(least)).toBeGreaterThanOrEqual(92 + 8 + 100 + 2 * 14) // the two buttons, their gap and the card's padding
    expect(2 * Number(least) + 12).toBeLessThanOrEqual(900 - 2 * 24) // and side by side in the window's full width
    expect((button("Preview").parentElement as HTMLElement).style.flexWrap).toBe("wrap")
  })
  it("the bar over a preview says all of how it differs, and holds all its buttons", async () => {
    const summary = "Spreads the essay over more days; but busier weekday evenings and less work in your best hours"
    await open([{ ...FIRST, summary }, SECOND])
    fireEvent.click(button("Preview"))
    const words = screen.getByText(summary)
    expect([words.style.whiteSpace, words.style.textOverflow, words.style.overflow]).toEqual(["", "", ""])
    const bar = words.closest("[role=status]") as HTMLElement
    // centered by its margins, not from the middle on, which leaves it half the window
    expect([bar.style.left, bar.style.right, bar.style.transform]).toEqual(["0px", "0px", ""])
    expect(bar.style.maxWidth).toBe("calc(100% - 24px)")
    expect(bar.style.flexWrap).toBe("wrap")
    for (const name of ["Pick this", "Back to the options"]) expect(within(bar).getByRole("button", { name }).style.whiteSpace).toBe("nowrap")
  })
})
