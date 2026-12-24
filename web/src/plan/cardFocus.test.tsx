// @vitest-environment happy-dom
// 24 Dec, the audit: Return on a block opened its card, and the keyboard stayed on the block: Tab went on through every
// later block before it got to Start, and a screen reader said nothing had opened. The same of Shove and Pace.
import { act, cleanup, fireEvent, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { Block, Schemas } from "@/api/client"
import { usePaces } from "@/hooks/queries"
import { setDayStart } from "@/lib/dayStart"
import { PacePop } from "@/pops/PacePop"
import { ShovePop } from "@/pops/ShovePop"
import { useShell } from "@/shell/ShellContext"
import { onePage } from "@/test/onePage"
import { BlockPopover } from "./BlockPopover"
import { Grid } from "./Grid"

const DAY = "2026-12-22" // it's 10am
const calendar = { now: `${DAY}T10:00`, today: DAY, axis_start_min: 420, axis_end_min: 1425, days: [{ date: DAY, cap_hours: 8, pace: null, bedtime: `${DAY}T23:30`, core: `${DAY}T23:45`, wake: "2026-12-23T07:00" }], dues: [] } as unknown as Schemas["CalendarOut"]
const block = (id: number, title: string, from: string, to: string) => ({ key: `T${id}@${DAY}T${from}`, item_id: id, title, start: `${DAY}T${from}`, end: `${DAY}T${to}`, cost: {} }) as Block
const ESSAY = block(5, "Essay", "14:00", "15:00")
const READING = block(6, "Reading", "16:00", "17:00")

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(new Date(2026, 11, 22, 10, 0))
  setDayStart("04:00")
  window.innerWidth = 1440
  document.elementsFromPoint = () => [] // happy-dom has no layout for a press to be over
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const settle = () => act(() => new Promise((r) => setTimeout(r, 30)))
let replan: (blocks: Block[]) => void
function Page() {
  const { pop, select } = useShell()
  usePaces() // as the Plan's menu has them, before Pace is opened
  const [now, set] = useState({ blocks: [ESSAY, READING], plan_id: 1 })
  replan = (blocks) => act(() => set({ blocks, plan_id: now.plan_id + 1 }))
  return (
    <div onKeyDown={(e) => e.key === "Escape" && select(null)}>
      <input aria-label="Add a to-do" />
      <Grid dates={[DAY]} calendar={calendar} plan={{ ...now, fixed: [], day_hours: {}, sessions: [] } as unknown as Schemas["PlanOut"]} marginRight={0} />
      <BlockPopover />
      {pop === "shove" && <ShovePop />}
      {pop === "pace" && <PacePop />}
    </div>
  )
}
const item = { id: 5, title: "Essay", when: "window", status: "todo", amount: "open", done_min: 0, firmness: "none", tags: [] }
const open = async () => {
  const page = onePage(DAY, <Page />, { items: [], meals: { on: false }, settings: {}, status: { ready: true, timer: null, alongside: [], generation: 1, plan_generation: 1 }, item: { item, progress: [] }, paces: { now_label: "Normal", default: "Normal", period_end: null, paces: { Normal: {}, Push: {} } }, rules: [] })
  await settle()
  return page
}
const box = (b: Block) => document.querySelector(`[data-block-key="${b.key}"]`) as HTMLElement
const card = () => document.querySelector<HTMLElement>(".fr-block-card")
const inCard = () => !!card()?.contains(document.activeElement)
/** A key on what the keyboard is on, as a browser sends it. */
const key = (name: string) => fireEvent.keyDown(document.activeElement ?? document.body, { key: name })
const press = (b: Block) => (fireEvent.pointerDown(box(b)), box(b).focus(), fireEvent.click(box(b), { detail: 1 }))

describe("a block opened with the keyboard", () => {
  it("takes it to its card, named for the block; closed, back to the block", async () => {
    await open()
    for (const name of ["Enter", " "]) {
      box(ESSAY).focus()
      key(name)
      expect(card()?.getAttribute("role")).toBe("group") // not a dialog: the page's own keys go on working beside it
      expect(card()?.getAttribute("aria-label")).toBe("Essay")
      expect(inCard(), name).toBe(true)
      expect(document.activeElement?.tagName).toBe("BUTTON")
      key("Escape")
      expect(card()).toBeNull()
      expect(document.activeElement).toBe(box(ESSAY))
    }
  })
  it("the arrows still move the page's things from in it, and it stays where it was in the card", async () => {
    await open()
    box(ESSAY).focus()
    key("Enter")
    screen.getByRole("button", { name: /^Start/ }).focus()
    const later = block(5, "Essay", "18:00", "19:00")
    replan([READING, later]) // the arrows' move, or a replan's
    await settle()
    expect(document.activeElement?.textContent).toMatch(/^Start/)
    key("Escape")
    expect(document.activeElement, "the block it goes back to is where it is now").toBe(box(later))
  })
  it("another opened from it takes it too", async () => {
    await open()
    box(ESSAY).focus()
    key("Enter")
    box(READING).focus()
    key("Enter")
    expect(card()?.getAttribute("aria-label")).toBe("Reading")
    expect(inCard()).toBe(true)
    key("Escape")
    expect(document.activeElement).toBe(box(READING))
  })
})

describe("the keyboard isn't taken from where you are", () => {
  it("by a card the mouse opened, nor when it closes", async () => {
    const { shell } = await open()
    press(ESSAY)
    expect(card()).not.toBeNull()
    expect(inCard()).toBe(false)
    act(() => shell().select(null))
    expect(document.activeElement).not.toBe(card())
  })
  it("by an open card that a replan moves while you type", async () => {
    await open()
    press(ESSAY)
    const typing = screen.getByLabelText("Add a to-do")
    typing.focus()
    key("Enter")
    await settle()
    replan([block(5, "Essay", "18:00", "19:00"), READING])
    await settle()
    expect(card()?.textContent).toContain("6pm–7pm")
    expect(document.activeElement).toBe(typing)
  })
  it("on closing, when you've gone on to something else", async () => {
    const { shell } = await open()
    box(ESSAY).focus()
    key("Enter")
    const typing = screen.getByLabelText("Add a to-do")
    typing.focus()
    act(() => shell().select(null))
    expect(document.activeElement).toBe(typing)
  })
})

describe("Shove and Pace", () => {
  it("are named, and take the keyboard when a key opens them; closed, it's back where it was", async () => {
    const { shell } = await open()
    for (const [pop, name] of [["shove", "Shove"], ["pace", "Pace"]] as const) {
      box(ESSAY).focus()
      act(() => void (key(pop[0]), shell().setPop(pop))) // S or P (Shell's keys)
      const panel = screen.getByRole("group", { name })
      expect(panel.contains(document.activeElement)).toBe(true)
      act(() => void (key("Escape"), shell().setPop(null)))
      expect(document.activeElement).toBe(box(ESSAY))
    }
  })
})
