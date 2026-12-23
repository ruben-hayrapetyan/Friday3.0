// The look as it's changed and kept (theme/LookProvider.tsx), over a real Friday: a change refused says so, one drag of
// the ink slider is one change, and Reset touches what Appearance shows (23 Dec, the audit).
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, openFriday, sent } from "@/test/friday"
import { noAnswer, stub } from "@/test/stub"

const look = () => JSON.parse(window.localStorage.getItem("friday-look-v8") ?? "{}")
const kept = async () => (await friday.q<{ look: Record<string, unknown> | null }>("settings")).look
const looks = () => sent.filter((s) => s.name === "settings_set" && (s.body as { key: string }).key === "look")
const theme = () => within(screen.getByRole("group", { name: "Theme" }))
const rest = (ms: number) => new Promise((r) => setTimeout(r, ms))

describe("a look that can't be saved", () => {
  it("goes back, and Friday says why", async () => {
    await friday.c("settings_set", { key: "look", value: { theme: "Dark" } })
    const refused = stub("settings_set", () => new Response(JSON.stringify({ message: "look is set in friday.toml", field: "key" }), { status: 422, headers: { "content-type": "application/json" } }))
    try {
      const { user } = await openFriday("/settings/appearance")
      await waitFor(() => expect(theme().getByRole("button", { name: "Dark" }).getAttribute("aria-pressed")).toBe("true"))
      await user.click(theme().getByRole("button", { name: "Light" }))
      expect(await screen.findByText(/look is set in friday\.toml/i)).toBeTruthy()
      await waitFor(() => expect(theme().getByRole("button", { name: "Dark" }).getAttribute("aria-pressed")).toBe("true"))
    } finally {
      refused.restore()
    }
  })

  it("is asked for once, not again and again, when none was kept yet", async () => {
    const down = stub("settings_set", noAnswer)
    try {
      const { user } = await openFriday("/settings/appearance")
      await user.click(theme().getByRole("button", { name: "Light" }))
      await rest(700)
      expect(down.asked).toHaveLength(1)
      expect(look().theme).toBe("Light") // still what this window wears, moved into settings the next time it opens
    } finally {
      down.restore()
    }
  })

  it("a window's own look moves into settings once, when there's none", async () => {
    window.localStorage.setItem("friday-look-v8", JSON.stringify({ theme: "Dark", accentHue: 90 }))
    const down = stub("settings_set", noAnswer)
    try {
      await openFriday("/settings/appearance")
      await rest(700)
      expect(down.asked).toHaveLength(1)
    } finally {
      down.restore()
    }
  })
})

describe("dragging the ink slider", () => {
  it("paints as it goes and saves once, where you let go: one Undo takes it all back", async () => {
    await friday.c("settings_set", { key: "look", value: { theme: "Dark", accent_hue: 200 } })
    sent.length = 0
    await openFriday("/settings/appearance")
    const slider = screen.getByRole("slider", { name: "Accent hue" }) as HTMLInputElement
    await waitFor(() => expect(slider.value).toBe("200"))
    for (let hue = 201; hue <= 229; hue++) {
      fireEvent.change(slider, { target: { value: String(hue) } })
      expect(slider.value).toBe(String(hue))
      if (hue % 10 === 0) await rest(20)
    }
    expect(looks()).toHaveLength(0)
    await waitFor(() => expect(looks()).toHaveLength(1), { timeout: 3000 })
    expect(looks()[0].body).toMatchObject({ value: { accent_hue: 229, theme: "Dark" } })
    await waitFor(async () => expect((await kept())?.accent_hue).toBe(229))
    await rest(600)
    expect(looks()).toHaveLength(1)
    expect(slider.value).toBe("229")
  })

  it("another choice made right after takes the ink with it", async () => {
    const { user } = await openFriday("/settings/appearance")
    sent.length = 0
    fireEvent.change(screen.getByRole("slider", { name: "Accent hue" }), { target: { value: "140" } })
    await user.click(theme().getByRole("button", { name: "Light" }))
    await waitFor(async () => expect(await kept()).toMatchObject({ theme: "Light", accent_hue: 140 }))
    await rest(600)
    expect(looks()).toHaveLength(1)
  })
})

describe("Reset to default", () => {
  it("leaves the calendars you switched on under Show as they are: Appearance doesn't show them", async () => {
    window.localStorage.setItem("friday-look-v8", JSON.stringify({ accentHue: 90, chrome: "Flat", showing: ["Clubs"], showFiltered: true }))
    const { user } = await openFriday("/settings/appearance")
    await user.click(screen.getByRole("button", { name: "Reset to default" }))
    expect(look()).toMatchObject({ accentHue: 255, chrome: "Outline", showing: ["Clubs"], showFiltered: true })
  })
})
