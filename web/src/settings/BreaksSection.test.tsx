// @vitest-environment happy-dom
// Settings → Breaks says "None coming up" only once your breaks are read (24 Dec, the audit).
import { cleanup, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { never, onePage, refused } from "@/test/onePage"
import { BreaksSection } from "./BreaksSection"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const page = (vacations: unknown) => onePage("2026-11-12", <BreaksSection />, { vacations, settings: {}, areas: [] })

it("says nothing of them while they're read", async () => {
  page(never)
  await screen.findByText("Your breaks")
  expect(screen.queryByText(/None coming up/)).toBeNull()
})

it("says they couldn't be read", async () => {
  page(() => refused("the disk is full", 500))
  expect((await screen.findByRole("alert")).textContent).toMatch(/^Couldn’t read your breaks: /)
  expect(screen.queryByText(/None coming up/)).toBeNull()
})

it("says there are none, when there are none", async () => {
  page({ vacations: [] })
  expect(await screen.findByText(/None coming up/)).toBeTruthy()
})
