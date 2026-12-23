// The time typed over an event's on the calendar (23 Dec, the audit): one that runs over days keeps them.
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { addDays } from "@/lib/time"
import { friday, openFriday, sent, waitForSent } from "@/test/friday"

async function conference(title: string) {
  const { today } = await friday.q<{ today: string }>("calendar", { start: "2026-01-01", days: "1" })
  const from = addDays(today, 1)
  const made = await friday.c<{ result: { item: { id: number } } }>("add", { title, when: "fixed", start: `${from}T09:00`, end: `${addDays(from, 2)}T17:00` })
  const view = await openFriday("/")
  const time = await waitFor(() => {
    const at = screen.getAllByTitle("Double-click to change the time").find((el) => el.textContent?.includes("9am–5pm") && el.closest("[role=button]")?.textContent?.includes(title))
    expect(at).toBeTruthy()
    return at as HTMLElement
  })
  return { ...view, id: made.result.item.id, from, time }
}

describe("the time of an event that runs over days", () => {
  it("Return on it as it was changes nothing", async () => {
    const { user, time } = await conference("Conference")
    fireEvent.doubleClick(time)
    const box = (await screen.findByRole("textbox", { name: "Time" })) as HTMLInputElement
    expect(box.value).toBe("9am–5pm")
    await user.keyboard("{Enter}")
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Time" })).toBeNull())
    await new Promise((r) => setTimeout(r, 300))
    expect(sent.filter((s) => s.name === "edit")).toEqual([])
  })

  it("a new start keeps its last day", async () => {
    const { user, time, id, from } = await conference("Symposium")
    fireEvent.doubleClick(time)
    const box = await screen.findByRole("textbox", { name: "Time" })
    await user.clear(box)
    await user.type(box, "10am–5pm{Enter}")
    expect((await waitForSent("edit")).body).toMatchObject({ id, start: `${from}T10:00`, end: `${addDays(from, 2)}T17:00` })
  })
})
