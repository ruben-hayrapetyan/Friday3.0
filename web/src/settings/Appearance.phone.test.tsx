// @vitest-environment happy-dom
// Settings → Appearance behind the iPhone's eye (29 Dec, the user: "the iphone visual customization should be seperate from
// the macs"): it says whose look it is, there and on the computer. That it's kept on the phone: iPhone/Tests/main.swift.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { Appearance } from "./Appearance"

const { phone } = vi.hoisted(() => ({ phone: { on: true } }))
vi.mock("@/api/wire", async (original) => ({
  ...(await original<object>()),
  get IN_THE_APP() {
    return phone.on
  },
}))
afterEach(() => (cleanup(), (phone.on = true)))
const words = () => document.body.textContent ?? ""

it("on the phone, it's this iPhone's look, and the Mac has its own", async () => {
  onePage("2026-12-29", <Appearance />, { settings: {} })
  expect(await screen.findByText("How Friday looks on this iPhone. Your Mac has its own.")).toBeTruthy()
  expect(words()).not.toMatch(/wherever you open it|every window/)
})

it("on a computer, it's every window's, and never said to be the phone's too", async () => {
  phone.on = false
  onePage("2026-12-29", <Appearance />, { settings: {} })
  expect(await screen.findByText("How Friday looks in every window.")).toBeTruthy()
  expect(words()).not.toMatch(/wherever you open it|iPhone/)
})
