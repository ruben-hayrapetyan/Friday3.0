// @vitest-environment happy-dom
// Every setting by name, as JSON: what you've typed in one is still there after a look at another (23 Dec, the audit).
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"
import { errorWords } from "@/api/client"
import { useSettings } from "@/hooks/queries"
import { onePage, refused } from "@/test/onePage"
import { Advanced } from "./SettingsRules"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

/** As Settings draws it: over what Friday keeps. */
function Settings() {
  const settings = useSettings().data
  return settings ? <Advanced settings={settings as never} today="2026-12-23" /> : null
}

const SETTINGS = { rules: [{ name: "lunch" }], pace: { default: "Normal" }, clock: "12h" }
const box = () => screen.getByRole("textbox") as HTMLTextAreaElement
const key = (name: string) => screen.getByRole("button", { name: new RegExp(`^${name}( \\(not saved\\))?$`) })

it("keeps what you typed in one while you look at another, unreadable or not, and says which", async () => {
  onePage("2026-12-23", <Advanced settings={SETTINGS as never} today="2026-12-23" />, { status: {} })
  const user = userEvent.setup()
  fireEvent.change(box(), { target: { value: '[{"name": "dinner"}]' } })
  await user.click(key("pace"))
  expect(JSON.parse(box().value)).toEqual({ default: "Normal" })
  fireEvent.change(box(), { target: { value: '{"default": ' } }) // half typed
  await user.click(key("clock"))
  expect(box().value).toBe('"12h"')
  expect(["rules", "pace", "clock"].map((k) => key(k).textContent)).toEqual(["rules (not saved)", "pace (not saved)", "clock"])
  await user.click(key("rules"))
  expect(box().value).toBe('[{"name": "dinner"}]')
  await user.click(key("pace"))
  expect(box().value).toBe('{"default": ')
})

it("typed back to what it was, or put back with Reset, it isn't unsaved any more", async () => {
  onePage("2026-12-23", <Advanced settings={SETTINGS as never} today="2026-12-23" />, { status: {} })
  const user = userEvent.setup()
  fireEvent.change(box(), { target: { value: "[]" } })
  expect(key("rules").textContent).toBe("rules (not saved)")
  fireEvent.change(box(), { target: { value: '[ {"name":"lunch"} ]' } })
  expect(key("rules").textContent).toBe("rules")
  fireEvent.change(box(), { target: { value: "[]" } })
  await user.click(screen.getByRole("button", { name: "Reset" }))
  expect(JSON.parse(box().value)).toEqual([{ name: "lunch" }])
  expect(key("rules").textContent).toBe("rules")
  fireEvent.change(box(), { target: { value: "[" } }) // nor is one that can't be read stuck there
  await user.click(screen.getByRole("button", { name: "Reset" }))
  expect(JSON.parse(box().value)).toEqual([{ name: "lunch" }])
})

// 24 Dec, the audit: the server fills a rule in (weight, reason, enabled), so one just saved still read "(not saved)"
it("saved, it reads as saved, as Friday keeps it", async () => {
  const kept = { name: "dinner", weight: 1, reason: null, enabled: true }
  let answer!: (x: unknown) => void
  const page = onePage("2026-12-23", <Settings />, { status: {}, settings_set: () => new Promise((go) => (answer = go)) })
  page.client.setQueryData(["settings"], SETTINGS)
  const user = userEvent.setup()
  await screen.findByRole("textbox")
  fireEvent.change(box(), { target: { value: '[{"name": "dinner"}]' } })
  await user.click(screen.getByRole("button", { name: "Save" }))
  await act(async () => answer({ command_id: 1, result: {}, generation: 1 }))
  act(() => void page.client.setQueryData(["settings"], { ...SETTINGS, rules: [kept] }))
  await waitFor(() => expect(key("rules").textContent).toBe("rules"))
  expect(JSON.parse(box().value)).toEqual([kept])
})

it("what you typed on while it was saved, or that was refused, stays to save", async () => {
  let answer!: (x: unknown) => void
  const page = onePage("2026-12-23", <Settings />, { status: {}, settings_set: () => new Promise((go) => (answer = go)) })
  page.client.setQueryData(["settings"], SETTINGS)
  const user = userEvent.setup()
  await screen.findByRole("textbox")
  fireEvent.change(box(), { target: { value: '[{"name": "dinner"}]' } })
  await user.click(screen.getByRole("button", { name: "Save" }))
  fireEvent.change(box(), { target: { value: '[{"name": "supper"}]' } })
  await act(async () => answer({ command_id: 1, result: {}, generation: 1 }))
  expect(box().value).toBe('[{"name": "supper"}]')
  await user.click(screen.getByRole("button", { name: "Save" }))
  await act(async () => answer(refused("rules: 0: no such rule")))
  expect(box().value).toBe('[{"name": "supper"}]')
  expect(key("rules").textContent).toBe("rules (not saved)")
})

it("a refused preview's words are the setting's and the value's they're about, and Friday's own", async () => {
  let down = false
  onePage("2026-12-23", <Advanced settings={SETTINGS as never} today="2026-12-23" />, { status: {}, settings_set: () => (down ? Promise.reject(new TypeError("Load failed")) : refused("No rule type called x")) })
  const user = userEvent.setup()
  const preview = () => user.click(screen.getByRole("button", { name: "Preview" }))
  fireEvent.change(box(), { target: { value: '[{"type": "x"}]' } })
  await preview()
  expect(await screen.findByText(/No rule type called x/)).toBeTruthy()
  await user.click(key("pace"))
  expect(screen.queryByText(/No rule type called x/)).toBeNull()
  await user.click(key("rules"))
  expect(screen.getByText(/No rule type called x/)).toBeTruthy() // back on it, still so
  fireEvent.change(box(), { target: { value: '[{"name": "x"}]' } })
  expect(screen.queryByText(/No rule type called x/)).toBeNull()
  down = true
  await preview()
  expect(await screen.findByText(errorWords(new TypeError("Load failed")))).toBeTruthy()
  expect(screen.queryByText("Load failed")).toBeNull()
})
