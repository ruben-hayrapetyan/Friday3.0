// The look as it's changed and kept (theme/LookProvider.tsx), over a real Friday: a change refused says so, one drag of
// the ink slider is one change, and Reset touches what Appearance shows (23 Dec, the audit).
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, openFriday, sent } from "@/test/friday"
import { later, noAnswer, stub } from "@/test/stub"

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

// 24 Dec, the audit: with none kept yet (a new Friday), ⌘Z after choosing Light said "Undone" and the page stayed light
describe("the first change ever made, undone", () => {
  const undo = async (user: Awaited<ReturnType<typeof openFriday>>["user"]) => {
    ;(document.activeElement as HTMLElement | null)?.blur()
    await user.keyboard("{Meta>}z{/Meta}")
  }
  const pressed = (name: string) => theme().getByRole("button", { name }).getAttribute("aria-pressed")

  it("goes back to the look before it, and isn't sent again", async () => {
    const { user } = await openFriday("/settings/appearance")
    expect(pressed("Match system")).toBe("true")
    await user.click(theme().getByRole("button", { name: "Light" }))
    await waitFor(async () => expect((await kept())?.theme).toBe("Light"))
    await undo(user)
    await waitFor(async () => expect(await kept()).toBeNull())
    await waitFor(() => expect(pressed("Match system")).toBe("true"))
    expect(look().theme).not.toBe("Light") // nor the next time it opens
    sent.length = 0
    await rest(600)
    expect(looks()).toHaveLength(0)
    expect(pressed("Match system")).toBe("true")
  })

  it("and the ink dragged as the first change goes back to where the drag began", async () => {
    await openFriday("/settings/appearance").then(async ({ user }) => {
      const slider = screen.getByRole("slider", { name: "Accent hue" }) as HTMLInputElement
      const was = slider.value
      for (const hue of ["120", "130", "140"]) fireEvent.change(slider, { target: { value: hue } })
      await waitFor(async () => expect((await kept())?.accent_hue).toBe(140), { timeout: 3000 })
      await undo(user)
      await waitFor(() => expect(slider.value).toBe(was))
    })
  })

  // 24 Dec, the whole check: dragged as the settings came, "before" was the drag's own first step, and Undo stopped there
  it("nor at the drag's first step, when your settings come only once it has begun", async () => {
    const settings = later<undefined>()
    const held = stub("settings", () => settings.promise)
    try {
      const { user } = await openFriday("/settings/appearance")
      const slider = (await screen.findByRole("slider", { name: "Accent hue" })) as HTMLInputElement
      const was = slider.value
      fireEvent.change(slider, { target: { value: "120" } })
      settings.give(undefined) // the real answer: no look kept
      await rest(200)
      fireEvent.change(slider, { target: { value: "140" } })
      await waitFor(async () => expect((await kept())?.accent_hue).toBe(140), { timeout: 3000 })
      await undo(user)
      await waitFor(async () => expect(await kept()).toBeNull())
      await waitFor(() => expect(slider.value).toBe(was))
    } finally {
      held.restore()
    }
  })

  it("and with more changed since, only the last goes back (⌘Z is one step)", async () => {
    const { user } = await openFriday("/settings/appearance")
    await user.click(theme().getByRole("button", { name: "Light" }))
    await waitFor(async () => expect((await kept())?.theme).toBe("Light"))
    await user.click(theme().getByRole("button", { name: "Dark" }))
    await waitFor(async () => expect((await kept())?.theme).toBe("Dark"))
    await undo(user)
    await waitFor(() => expect(pressed("Light")).toBe("true"))
    await undo(user)
    expect(await screen.findByText("Nothing to undo")).toBeTruthy()
    expect([pressed("Light"), (await kept())?.theme]).toEqual(["true", "Light"])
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
