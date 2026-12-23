// Settings' sections as the audit of 23 Dec found them, other than the integration boxes (IntegrationBoxes.screen.test):
// what a section said that wasn't so, a change that couldn't be undone as the one it was, and what couldn't be reached
// or brought back. Alex's sample; the server's live updates are stood in for by asking again, as in Sections.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { friday, holdCommand, openFriday, sent, waitForSent } from "@/test/friday"
import { answer, answered, done, openIntegration, refused } from "./screen.test.helpers"

type Settings = Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
type Area = { id: number; name: string; color: string | null; archived: boolean }
const settings = () => friday.q<Settings>("settings")
const areas = () => friday.q<Area[]>("areas")
const look = () => JSON.parse(window.localStorage.getItem("friday-look-v8") ?? "{}")
const field = (name: string) => screen.getByText(name, { selector: "span" }).closest(".fr-stack") as HTMLElement
const sentAs = (name: string) => sent.filter((s) => s.name === name).map((s) => s.body)

const undo: (() => void)[] = []
afterEach(() => {
  while (undo.length) undo.pop()!()
})

describe("Schedule", () => {
  it("the daily limit's number follows its slider, and a pace's its dial", async () => {
    const { unmount } = await openFriday("/settings/schedule")
    const limit = await screen.findByRole("slider", { name: "Daily limit" })
    fireEvent.change(limit, { target: { value: "5.5" } })
    expect(within(field("Daily limit")).getByText("5.5 h")).toBeTruthy()
    unmount()
    await openFriday("/settings/advanced")
    const dial = (await screen.findAllByRole("slider", { name: / capacity$/ }))[0]
    fireEvent.change(dial, { target: { value: "0.7" } })
    expect(dial.closest("label")!.textContent).toBe("capacity 0.7")
  })
})
