// @vitest-environment happy-dom
// Settings → Appearance behind the iPhone's eye (29 Dec, the user: "the iphone visual customization should be seperate from
// the macs"): it says whose look it is, there and on the computer, and offers what changes the iPhone (of the drawing,
// UI/iphone-own-look: "don't add the minimal bar for iphone. other then that its all good"). That it's kept on the phone
// and what each choice draws: iPhone/Tests/main.swift, iPhone/UITests/FridayPhonePagesTests.swift.
import { cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Appearance } from "./Appearance"

const { phone } = vi.hoisted(() => ({ phone: { on: true } }))
vi.mock("@/api/wire", async (original) => ({
  ...(await original<object>()),
  get IN_THE_APP() {
    return phone.on
  },
}))
beforeEach(() => localStorage.clear())
afterEach(() => (cleanup(), (phone.on = true)))
const words = () => document.body.textContent ?? ""

const LOOK = { theme: "Dark", accent_hue: 90, blocks: "Soft", head_font: "Serif", head_weight: "Bold", hours: "Waking", deadlines: "Chips", todo_rows: "Compact" }
const MINE = { ...LOOK, glow: "Today", panels: "Flat", todo_rows: "Detailed" }
/** The page, its settings answered as the phone answers them (Pages.swift): what's chosen is what's told next. */
function page(look: Record<string, unknown> | null) {
  let kept = look
  const settings_set = ({ body }: { body: Record<string, unknown> }) => ((kept = body.value as typeof kept), { command_id: 0, result: body })
  const { asked } = onePage("2026-12-29", <Appearance />, { settings: () => ({ look: kept }), settings_set })
  return { sent: () => asked.filter((a) => a.name === "settings_set").map((a) => a.body.value as Record<string, unknown>) }
}
const group = (name: string) => screen.getByRole("group", { name })
const label = (card: HTMLElement) => card.lastElementChild?.textContent // under its small picture, which has words too
const choices = (name: string) => within(group(name)).getAllByRole("button").map(label)
const picked = (name: string) => within(group(name)).getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") === "true").map(label)
const pick = (name: string, choice: string) => userEvent.click(within(group(name)).getByRole("button", { name: choice }))

it("on the phone, it's this iPhone's look, and the Mac has its own", async () => {
  page(null)
  expect(await screen.findByText("How Friday looks on this iPhone. Your Mac has its own.")).toBeTruthy()
  expect(words()).not.toMatch(/wherever you open it|every window/)
})

it("on a computer, it's every window's, and never said to be the phone's too", async () => {
  phone.on = false
  page(null)
  expect(await screen.findByText("How Friday looks in every window.")).toBeTruthy()
  expect(words()).not.toMatch(/wherever you open it|iPhone/)
})

it("on the phone, offers what changes the iPhone, in its words, and no Now bar", async () => {
  page(MINE)
  await waitFor(() => expect(picked("Glow")).toEqual(["Today"]))
  expect(choices("Glow")).toEqual(["Off", "Today", "Today + more"])
  expect(choices("Floating panels")).toEqual(["Glass", "Flat", "Outline"])
  expect(picked("Floating panels")).toEqual(["Flat"])
  expect(choices("To-do rows")).toEqual(["Short", "With progress"])
  expect(picked("To-do rows")).toEqual(["With progress"])
  expect(screen.queryByRole("group", { name: "Now bar" })).toBeNull()
  expect(words()).not.toMatch(/Minimal|this window|Shove|sidebar/)
})

it("on the phone, each choice is sent whole, and shows as picked", async () => {
  const { sent } = page(LOOK)
  await waitFor(() => expect(picked("Theme")).toEqual(["Dark"]))
  expect(picked("Glow")).toEqual(["Off"])
  expect(picked("Floating panels")).toEqual(["Glass"])
  await pick("Glow", "Today + more")
  await pick("Floating panels", "Outline")
  await pick("To-do rows", "With progress")
  await waitFor(() => expect(sent().at(-1)).toEqual({ ...LOOK, glow: "More", panels: "Outline", todo_rows: "Detailed" }))
  expect(sent()).toHaveLength(3)
  expect([picked("Glow"), picked("Floating panels"), picked("To-do rows")]).toEqual([["Today + more"], ["Outline"], ["With progress"]])
})

it("on the phone, reset puts back what this page shows, and Undo brings yours back", async () => {
  const { sent } = page(MINE)
  await waitFor(() => expect(picked("Glow")).toEqual(["Today"]))
  await userEvent.click(screen.getByRole("button", { name: "Reset to default" }))
  await waitFor(() => expect(sent().at(-1)).toMatchObject({ theme: "Match system", glow: "Off", panels: "Glass", todo_rows: "Compact" }))
  expect([picked("Glow"), picked("Floating panels"), picked("To-do rows")]).toEqual([["Off"], ["Glass"], ["Short"]])
  await userEvent.click(await screen.findByRole("button", { name: "Undo" }))
  await waitFor(() => expect(sent().at(-1)).toEqual(MINE))
})

it("on a computer, as it was: its own panels and Now bar, kept in this window, and To-do rows on the To-do page", async () => {
  phone.on = false
  const { sent } = page(LOOK)
  await waitFor(() => expect(picked("Theme")).toEqual(["Dark"]))
  expect(choices("Floating panels")).toEqual(["Tonal", "Shadow", "Flat", "Outline"])
  expect(choices("Now bar")).toEqual(["Full bar", "Minimal"])
  expect(screen.queryByRole("group", { name: "To-do rows" })).toBeNull()
  await pick("Glow", "Today")
  await pick("Floating panels", "Flat")
  await pick("Calendar blocks", "Solid")
  await waitFor(() => expect(sent()).toEqual([{ ...LOOK, blocks: "Solid" }]))
})
