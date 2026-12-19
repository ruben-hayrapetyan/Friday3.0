// Meals & sleep: a meal, a nap or a night kept from another zone says so (19 Dec, the user: "while the main calendar
// might be right the insights popups seem to be wrong": Friday had moved from New York to Vienna). Its times are that
// zone's clock, as it was lived; the calendar draws its moment where you are. Friday's answers are marked as New
// York's here, as a Friday that moved since would send them.
import { cleanup, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { addDays } from "@/lib/time"
import { friday, openFriday } from "@/test/friday"

const day = async (offset: number) => addDays((await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })).today, offset)

describe("Meals & sleep: what's kept from another zone", () => {
  it("says which zone a meal, a nap and a night were in", async () => {
    const back = await day(-2)
    await friday.c("settings_set", { key: "meal_tracking", value: { on: true } })
    await friday.c("settings_set", { key: "sleep_tracking", value: { on: true } })
    await friday.c("meal_log", { kind: "lunch", start: `${back}T12:30`, end: `${back}T13:00` })
    await friday.c("nap_log", { start: `${back}T15:00`, end: `${back}T15:20` })
    await friday.c("sleep_mark", { kind: "bed", at: `${back}T23:30` })
    await friday.c("sleep_mark", { kind: "up", at: `${await day(-1)}T07:30` })
    const real = window.fetch
    const elsewhere = (body: Record<string, unknown>) => {
      for (const d of (body.days as { date: string; meals: Record<string, unknown>[] }[] | undefined) ?? []) if (d.date === back) d.meals.forEach((m) => (m.zone = "America/New_York"))
      for (const n of (body.nights as Record<string, unknown>[] | undefined) ?? []) if (n.date === back) n.zone = "America/New_York"
      for (const n of (body.naps as Record<string, unknown>[] | undefined) ?? []) if (n.date === back) n.zone = "America/New_York"
      return body
    }
    window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
      const answer = await real(input, init)
      if (!/\/api\/q\/(meals|sleep)\b/.test(url)) return answer
      return new Response(JSON.stringify(elsewhere(await answer.json())), { status: answer.status, headers: { "content-type": "application/json" } })
    }) as typeof fetch
    globalThis.fetch = window.fetch
    try {
      await openFriday("/body") // Sleep & meals' sleep tab
      expect(await screen.findByText(/3pm–3:20pm \(New York time\)/, {}, { timeout: 10_000 })).toBeTruthy()
      expect(await screen.findByText("New York time")).toBeTruthy() // under the night's date
      cleanup()
      await openFriday("/insights?tab=meals")
      expect(await screen.findByText(/12:30pm–1pm \(New York time\)/, {}, { timeout: 10_000 })).toBeTruthy()
    } finally {
      window.fetch = real
      globalThis.fetch = real
    }
  })
})
