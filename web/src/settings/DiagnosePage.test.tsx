// @vitest-environment happy-dom
// Settings → Advanced → Diagnose (24 Dec, the audit): a report copied before the list was in said "Nothing." went wrong,
// and a list that couldn't be read looked like an empty one.
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"
import { onePage, refused } from "@/test/onePage"
import { Diagnose } from "./Diagnose"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const WRONG = { at: "2026-11-12T09:00", where: "Apple Reminders", what: "couldn't be read", detail: "FieldError" }

it("copies what went wrong as it is now, though the list on the page isn't in yet", async () => {
  const user = userEvent.setup() // its own clipboard
  let first = true
  onePage("2026-11-12", <Diagnose />, {
    problems: () => (first ? ((first = false), new Promise(() => {})) : [WRONG]),
    diagnose: [],
  })
  await user.click(screen.getByRole("button", { name: /Copy for a bug report/ }))
  await screen.findByText(/^Copied/)
  expect(await navigator.clipboard.readText()).toContain("Apple Reminders: couldn't be read")
})

it("copies nothing, and says why, when what went wrong can't be read", async () => {
  const user = userEvent.setup()
  await navigator.clipboard.writeText("before")
  onePage("2026-11-12", <Diagnose />, { problems: () => refused("the disk is full", 500), diagnose: [] })
  expect((await screen.findByRole("alert")).textContent).toMatch(/^Couldn’t read what went wrong: /)
  expect(screen.queryByText(/^Nothing has gone wrong/)).toBeNull()
  await user.click(screen.getByRole("button", { name: /Copy for a bug report/ }))
  expect(await screen.findByText(/disk is full/, { selector: ":not([role=alert])" })).toBeTruthy()
  expect(await navigator.clipboard.readText()).toBe("before")
})
