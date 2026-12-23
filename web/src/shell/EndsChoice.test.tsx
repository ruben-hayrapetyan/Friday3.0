// @vitest-environment happy-dom
// Where a repeat can end: never before it has begun (23 Dec, the audit: "Before your next break" for one starting after
// that break ended it before its first day, so it happened once).
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { onePage } from "@/test/onePage"
import { type End, EndsChoice } from "./EndsChoice"

afterEach(() => (cleanup(), vi.restoreAllMocks()))
const day = (d: string) => `2026-${d}`
const breaks = { vacations: [{ id: 2, name: "Winter break", start: day("12-19"), end: day("12-31") }, { id: 1, name: "Thanksgiving", start: day("11-25"), end: day("11-29") }] }

async function choices(props: { first?: string; next?: string | null }) {
  const picked: End[] = []
  const page = onePage(day("11-12"), <EndsChoice end={{ last: null, times: null }} today={day("11-12")} onPick={(e) => picked.push(e)} {...props} />, { vacations: breaks, settings: {} })
  const user = userEvent.setup()
  await user.click(screen.getByRole("button", { name: "Ends" }))
  await screen.findByRole("option", { name: /^Never/ })
  await vi.waitFor(() => expect(page.client.isFetching()).toBe(0)) // your breaks are in
  return { user, picked, option: (name: RegExp) => screen.queryByRole("option", { name }) }
}

describe("before your next break", () => {
  it("is the first break after it starts", async () => {
    const { user, picked, option } = await choices({ first: `${day("12-01")}T10:00` })
    await vi.waitFor(() => expect(option(/Before your next break/)?.textContent).toContain("Winter break"))
    await user.click(option(/Before your next break/)!)
    expect(picked).toEqual([{ last: day("12-18"), times: null }])
  })

  it("is the coming one for something already on", async () => {
    const { user, picked, option } = await choices({ first: `${day("11-16")}T10:00` })
    await user.click((await screen.findByRole("option", { name: /Before your next break/ }))!)
    expect(picked).toEqual([{ last: day("11-24"), times: null }])
    expect(option(/End of this month/)).toBeNull() // the list closed
  })

  it("isn't offered when no break comes after its start, nor on the day it starts", async () => {
    const { option } = await choices({ first: `${day("12-19")}T10:00` })
    expect(option(/Before your next break/)).toBeNull()
  })

  it("goes by a saved repeat's next time, and so does the end of this month", async () => {
    const { option } = await choices({ next: `${day("12-01")}T10:00` })
    await vi.waitFor(() => expect(option(/Before your next break/)?.textContent).toContain("Winter break"))
    expect(option(/End of this month/)).toBeNull()
  })
})
