// @vitest-environment happy-dom
// Every setting by name, as JSON: what you've typed in one is still there after a look at another (23 Dec, the audit).
import { cleanup, fireEvent, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Advanced } from "./SettingsRules"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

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

