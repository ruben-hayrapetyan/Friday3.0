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
const page = () =>
  onePage(
    "2026-11-12",
    <Routes>
      <Route path="/settings/:section" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to="/settings/tokens" />} />
    </Routes>,
    { tokens: [], status: { config_keys: [] }, settings: {}, areas: [] },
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

it("Back to plan is named where only its arrow shows", async () => {
  resize(390)
  page()
  await screen.findByText("Make a token", { selector: "span" })
  const back = document.querySelector(".ph-arrow-left")?.closest("button") as HTMLElement
  expect(back.getAttribute("aria-label")).toBe("Back to plan")
  expect(back.getAttribute("title")).toBe("Back to plan")
})
