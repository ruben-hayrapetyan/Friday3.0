// @vitest-environment happy-dom
// Drops that did nothing, or too much (24 Dec, the audit): picked events let go on a day, a to-do over an event while
// trying What if, and a block stretched there, which is one drag and so one ⌘Z.
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Item } from "@/api/client"
import type { Drag } from "@/components/calendar/useDrag"
import { toMin } from "@/lib/time"
import { type Pick, picks } from "@/plan/picks"
import { onePage, refused } from "@/test/onePage"
import { whatIf } from "@/whatif/store"
import { useDrop } from "./useDrop"

const DAY = "2026-11-12" // a Thursday
const drag = (more: Partial<Drag>): Drag => ({ kind: "move", start: 0, end: 60, grab: 0, itemId: null, blockKey: null, title: "", locked: false, at: null, over: null, day: null, moved: true, x: 10, y: 20, ...more })
const event = (id: number, title: string, from: string, to: string, day = DAY) => ({ id, title, start: `${day}T${from}`, end: `${day}T${to}`, when: "fixed", event_kind: "other", left_out: null, holds: null, gives_way_to: null }) as unknown as Item
const pickE = (id: number, title: string, from: string, to: string, day = DAY): Pick => ({ key: `F${id}`, itemId: id, title, start: `${day}T${from}`, end: `${day}T${to}`, event: true })
const pickB = (id: number, title: string, from: string, to: string): Pick => ({ key: `T${id}@${DAY}T${from}`, itemId: id, title, start: `${DAY}T${from}`, end: `${DAY}T${to}`, event: false })

let drop: (d: Drag) => unknown
const Page = () => ((drop = useDrop(() => {})), null)
const ok = (n: number) => ({ command_id: n, generation: n, result: { message: "Saved" } })
function open(answers: Record<string, unknown> = {}) {
  let n = 0
  const page = onePage(DAY, <Page />, { edit: () => ok(++n), pin: () => ok(++n), settings: {}, ...answers })
  const sent = (name: string) => page.asked.filter((a) => a.name === name).map((a) => a.body)
  return { ...page, sent }
}
const onDay = (day: string) => act(async () => void (await drop(drag({ group: true, over: "day", day, itemId: 1, event: true }))))

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 10, 12, 9, 0))
})
afterEach(() => {
  act(() => (whatIf.stop(), whatIf.here(false), picks.clear()))
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe("events picked together, let go on a day", () => {
  it("go to that day, each at its own time, as one of them alone does", async () => {
    const { sent } = open()
    act(() => picks.set([pickE(1, "Lab", "14:00", "16:00"), pickE(2, "Choir", "19:00", "20:30")]))
    await onDay("2026-11-14")
    expect(await screen.findByText(/^2 moved to Sat 14\. /)).toBeTruthy()
    expect(sent("edit")).toEqual(expect.arrayContaining([{ id: 1, start: "2026-11-14T14:00", end: "2026-11-14T16:00" }, { id: 2, start: "2026-11-14T19:00", end: "2026-11-14T20:30" }]))
    expect(picks.get().map((p) => p.start).sort()).toEqual(["2026-11-14T14:00", "2026-11-14T19:00"]) // to move again from there
  })
  it("with to-dos among them: those due that day, the events there, both said", async () => {
    const { sent } = open()
    act(() => picks.set([{ ...pickE(1, "Lab", "23:00", "23:30"), end: "2026-11-13T01:00" }, pickB(5, "Essay", "10:00", "11:00"), pickB(6, "Reading", "11:00", "12:00")]))
    await onDay("2026-11-14")
    expect(await screen.findByText(/^2 due Sat 14, 1 moved there\. /)).toBeTruthy()
    expect(sent("edit")).toEqual(expect.arrayContaining([{ id: 5, due: "2026-11-14T23:59" }, { id: 6, due: "2026-11-14T23:59" }, { id: 1, start: "2026-11-14T23:00", end: "2026-11-15T01:00" }]))
  })
  it("one Friday refuses says how many went, and its pick stays where it was", async () => {
    open({ edit: ({ body }: { body: { id: number } }) => (body.id === 2 ? refused("Choir's calendar can't be changed") : ok(1)) })
    act(() => picks.set([pickE(1, "Lab", "14:00", "16:00"), pickE(2, "Choir", "19:00", "20:30")]))
    await onDay("2026-11-14")
    await screen.findByText("Choir's calendar can't be changed")
    expect(picks.get().find((p) => p.itemId === 2)?.start).toBe(`${DAY}T19:00`)
  })
  it("on the day they're on already, stay, with nothing sent", async () => {
    const { sent } = open()
    act(() => picks.set([pickE(1, "Lab", "14:00", "16:00"), pickE(2, "Choir", "19:00", "20:30")]))
    await onDay(DAY)
    expect(sent("edit")).toEqual([])
  })
})

describe("while trying What if", () => {
  const trying = () => act(() => (whatIf.start(), whatIf.here(true)))
  const lab = { plan_id: 1, blocks: [], fixed: [event(1, "Lab", "14:00", "16:00")], sessions: [], day_hours: {} }
  const over = drag({ kind: "row", itemId: 5, title: "Essay", over: "calendar", at: { start: toMin(`${DAY}T14:30`), end: toMin(`${DAY}T15:30`) } })

  it("a to-do let go over an event isn't asked about: its Yes can't be tried", async () => {
    const { client } = open()
    client.setQueryData(["plan", `${DAY}T00:00`, "2026-11-19T00:00"], lab)
    trying()
    await act(async () => void (await drop(over)))
    expect(whatIf.get().changes.map((c) => c.command)).toEqual(["pin"])
    expect(screen.queryByText(/Is Lab time for it/)).toBeNull()
  })
  it("otherwise it is", async () => {
    const { client } = open()
    client.setQueryData(["plan", `${DAY}T00:00`, "2026-11-19T00:00"], lab)
    await act(async () => void (await drop(over)))
    await waitFor(() => expect(screen.getByText(/Is Lab time for it/)).toBeTruthy())
  })

  it("a block stretched is taken back whole by one ⌘Z: its length as well as its place", async () => {
    const { client } = open()
    client.setQueryData(["items"], [{ id: 5, title: "Essay", amount: "fixed", duration_min: 120 }])
    trying()
    act(() => void whatIf.stage("skip", { id: 9 }))
    const at = (from: string, to: string) => ({ start: toMin(`${DAY}T${from}`), end: toMin(`${DAY}T${to}`) })
    await act(async () => void (await drop(drag({ kind: "resize", itemId: 5, blockKey: `T5@${DAY}T09:00`, title: "Essay", ...at("09:00", "11:00"), over: "calendar", at: at("09:00", "12:00") }))))
    expect(whatIf.get().changes.map((c) => c.command)).toEqual(["skip", "edit", "pin"])
    act(() => void whatIf.undoLast())
    expect(whatIf.get().changes.map((c) => c.command)).toEqual(["skip"])
  })
})
