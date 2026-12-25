// @vitest-environment happy-dom
// Settings' own page (24 Dec, the audit): in a half-screen window a setting's controls had about 170px beside its name,
// too little to read a time in, so there they go under it, as on a phone; and "Back to plan" keeps its name there.
import { cleanup, screen } from "@testing-library/react"
import { Navigate, Route, Routes } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { layoutFor } from "@/shell/layout"
import { onePage } from "@/test/onePage"
import { besideNames, SettingsPage } from "./SettingsPage"

const WIDE = window.innerWidth
const resize = (px: number) => ((window.innerWidth = px), window.dispatchEvent(new Event("resize")))
afterEach(() => (cleanup(), vi.restoreAllMocks(), resize(WIDE)))
const page = (status = {}, first = "tokens") =>
  onePage(
    "2026-11-12",
    <Routes>
      <Route path="/settings/:section" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to={`/settings/${first}`} />} />
    </Routes>,
    { tokens: [], status: { config_keys: [], ...status }, settings: {}, areas: [] },
  )

describe("a setting's controls", () => {
  it("are beside its name only with room to be used there", () => {
    // what's left for them: the page less its panel's margin, the list of sections, the gutters and the name's column
    const room = (width: number) => Math.min(780, layoutFor(width).main - 12 - 208 - 80) - 220 - 28
    for (let width = 320; width <= 2000; width += 10) {
      const layout = layoutFor(width)
      if (!layout.tight && besideNames(layout)) expect(room(width), `${width}px`).toBeGreaterThanOrEqual(340)
    }
    expect(besideNames(layoutFor(1440))).toBe(true)
    expect(besideNames(layoutFor(760))).toBe(false)
  })

  it("go under it in a half-screen window, and not in a wide one", async () => {
    resize(740)
    page()
    const field = (await screen.findByText("Make a token", { selector: "span" })).closest(".fr-stack")
    expect(field?.closest("[data-stacked]")).toBeTruthy()
    cleanup()
    resize(1440)
    page()
    expect((await screen.findByText("Make a token", { selector: "span" })).closest("[data-stacked]")).toBeNull()
  })
})

// 25 Dec: a computer's own Friday can be in step with your other devices once Friday's page is online for them to open
describe("Devices", () => {
  const listed = () => [...document.querySelectorAll('[data-tour="settings-nav"] a')].map((a) => a.textContent)
  it("is there once your devices have somewhere to join", async () => {
    page({ devices: true })
    await screen.findByText("Make a token", { selector: "span" })
    await vi.waitFor(() => expect(listed()).toContain("Devices"))
  })

  it("isn't before that, by its address either", async () => {
    page({ devices: false }, "devices")
    await vi.waitFor(() => expect(listed().length).toBeGreaterThan(10))
    await vi.waitFor(() => expect(document.querySelector('[aria-current="page"]')?.textContent).toBe("Integrations"))
    expect(listed()).not.toContain("Devices")
  })
})

it("Back to plan is named where only its arrow shows", async () => {
  resize(390)
  page()
  await screen.findByText("Make a token", { selector: "span" })
  const back = document.querySelector(".ph-arrow-left")?.closest("button") as HTMLElement
  expect(back.getAttribute("aria-label")).toBe("Back to plan")
  expect(back.getAttribute("title")).toBe("Back to plan")
})
