// @vitest-environment happy-dom
// Which choice is picked is said, not only drawn (23 Dec, the audit: a screen reader heard the paces, the swatches, a
// repeat's days and the review's feels as plain buttons, and the days as "T, T, S, S").
import { cleanup, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { renderToStaticMarkup } from "react-dom/server"
import { afterEach, expect, it, vi } from "vitest"
import { WeeklyReview } from "@/insights/WeeklyReview"
import { PacePop } from "@/pops/PacePop"
import { Appearance } from "@/settings/Appearance"
import { TagsKinds } from "@/settings/TagsKinds"
import { onePage } from "@/test/onePage"
import { RepeatPicker } from "@/todo/Pickers"
import { Box } from "./fr/controls"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

const PACES = { default: "Normal", paces: { Normal: {}, Easy: {}, Push: {} }, now_label: "Easy", now_dials: {}, period_end: null }
/** The buttons of these names that are said to be pressed. */
const pressed = (names: string[]) => names.filter((name) => screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true")
/** Each of them says whether it is, pressed or not. */
const said = (names: string[]) => names.every((name) => screen.getByRole("button", { name }).hasAttribute("aria-pressed"))

it("the paces, and for how long", async () => {
  onePage("2026-12-23", <PacePop />, { paces: PACES, settings: {}, pace: { command_id: null, result: {}, changes: null } })
  await screen.findByText("Pace")
  const [paces, lengths] = [["Normal", "Easy", "Push"], ["Today", "3 days", "Until Sunday", "Until I change it"]]
  expect([pressed(paces), pressed(lengths), said([...paces, ...lengths])]).toEqual([["Easy"], ["3 days"], true])
  await userEvent.setup().click(screen.getByRole("button", { name: "Push" }))
  expect(pressed(paces)).toEqual(["Push"])
})

it("a repeat's days, by their names", async () => {
  onePage("2026-12-23", <RepeatPicker value={{ every: "tue,thu", perWindow: null }} onPick={() => {}} />)
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
  expect([pressed(days), said(days)]).toEqual([["Tuesday", "Thursday"], true])
})

it("the accent's hue, and a tag's color", async () => {
  const page = onePage("2026-12-23", <Appearance />, { settings: {} })
  const user = userEvent.setup()
  await user.click(await screen.findByRole("button", { name: "Hue 90" }))
  expect(screen.getAllByRole("button", { name: /^Hue / }).filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.getAttribute("aria-label"))).toEqual(["Hue 90"])
  page.unmount()
  onePage("2026-12-23", <TagsKinds />, { areas: [{ id: 1, name: "Chemistry", color: "n", archived: false }], settings: {}, week_review: { areas: [] } })
  const gray = await screen.findByRole("button", { name: "Gray" })
  const swatches = within(gray.parentElement as HTMLElement).getAllByRole("button")
  expect(swatches.filter((b) => b.getAttribute("aria-pressed") === "true")).toEqual([gray])
  expect(swatches.every((b) => b.hasAttribute("aria-pressed"))).toBe(true)
})

it("how the week felt", async () => {
  const week = { start: "2026-12-21", end: "2026-12-27", areas: [], groups: [], deadlines: [], finished: [], carried: [], coming: [], note: { feel: "Heavy", notes: "" }, last_note: null }
  onePage("2026-12-23", <WeeklyReview />, { week_review: week, paces: PACES, settings: {}, week_note: { command_id: 1, result: {} } })
  const heavy = await screen.findByRole("button", { name: "Heavy" })
  const feels = within(heavy.parentElement as HTMLElement).getAllByRole("button")
  const picked = () => feels.filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent)
  expect(picked()).toEqual(["Heavy"])
  await userEvent.setup().click(screen.getByRole("button", { name: "Great" }))
  expect(picked()).toEqual(["Great"])
})

// every one of them is drawn inside a button, which says it: a checkbox inside a button is heard by nobody
it("a list's square check is only its picture", () => {
  for (const on of [true, false]) {
    const box = renderToStaticMarkup(<Box on={on} />)
    expect(box).toContain('aria-hidden="true"')
    expect(box).not.toMatch(/role=|aria-checked/)
  }
})
