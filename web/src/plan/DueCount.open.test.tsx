// @vitest-environment happy-dom
// 23 Dec, the audit: a day's list of what's due was cut off by what it was drawn in: the month's square, and in the
// week the calendar's edge, which a panel at the side brings in well before the window's. Both lists are placed on the
// window beside their button, as every menu is (lib/menuPlace).
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { DueCount } from "./DueCount"
import { DueRow } from "./DueRow"

const DAY = "2026-12-22"
const due = (item_id: number, title: string, hour = 17) => ({ item_id, title, due: `${DAY}T${hour}:00` })
const at = (left: number, top: number, width: number, height: number) => ({ left, top, width, height, right: left + width, bottom: top + height, x: left, y: top, toJSON: () => ({}) }) as DOMRect

beforeEach(() => {
  window.innerWidth = 1200
  window.innerHeight = 800
  // Saturday's button, at the right end of a calendar with a drawer open beside it
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return this.tagName === "BUTTON" ? at(700, 100, 60, 20) : at(0, 0, 280, 120)
  })
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(280)
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(120)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("a day's count of what's due, opened", () => {
  it("lies under its button, ending where the button ends", () => {
    render(<DueCount dues={[due(1, "Quiz notes")]} onPick={() => {}} />)
    fireEvent.click(screen.getByRole("button"))
    const { position, left, top } = screen.getByRole("menu").style
    expect([position, left, top]).toEqual(["fixed", "480px", "124px"]) // 280 wide, its right edge the button's, 760
  })
  it("closes on a press elsewhere and on Escape, giving the focus back; not on a press in it", () => {
    render(<DueCount dues={[due(1, "Quiz notes")]} onPick={() => {}} />)
    const button = screen.getByRole("button")
    fireEvent.click(button)
    fireEvent.pointerDown(screen.getByRole("menuitem"))
    expect(screen.queryByRole("menu")).not.toBeNull()
    expect(document.activeElement).toBe(screen.getByRole("menuitem")) // the keyboard goes on from the list, drawn at the page's end
    fireEvent.keyDown(document.activeElement as Element, { key: "Escape" })
    expect(screen.queryByRole("menu")).toBeNull()
    expect(document.activeElement).toBe(button)
    fireEvent.click(button)
    fireEvent.pointerDown(document.body)
    expect(screen.queryByRole("menu")).toBeNull()
  })
})

describe("the due row's list of a busy day, opened", () => {
  it("lies on the window beside +2 more, not inside the calendar's edge", async () => {
    vi.useFakeTimers({ toFake: ["Date"] })
    vi.setSystemTime(new Date(2026, 11, 22, 9, 0))
    onePage(DAY, <DueRow dues={[1, 2, 3, 4, 5].map((n) => due(n, `Task ${n}`, 10 + n))} dates={[DAY]} cols="52px 1fr" />)
    act(() => screen.getByRole("button", { name: "+2 more" }).click())
    const list = screen.getByRole("dialog", { name: `Everything due ${DAY}` })
    expect([list.style.position, list.style.left, list.style.top]).toEqual(["fixed", "480px", "124px"])
    expect(within(list).getAllByRole("checkbox")).toHaveLength(5)
    vi.useRealTimers()
  })
})
