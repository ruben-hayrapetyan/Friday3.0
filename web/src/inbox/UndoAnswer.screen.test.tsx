// 23 Nov, found debugging 0.6.6: an accepted suggestion undone from the toast (or ⌘Z) is waiting again on the server,
// but the Inbox kept it "Accepted" across visits and the count left it out. Now the server's list wins once it has the answer.
import { screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { friday, openFriday, waitForSent } from "@/test/friday"

type Inbox = { suggestions: { id: number }[] }

const list = () => screen.getByRole("list", { name: "Waiting for you" })
const row = (text: string) => {
  const found = within(list())
    .getAllByRole("listitem")
    .find((r) => r.textContent?.includes(text))
  if (!found) throw new Error(`no row ${text}`)
  return found
}
const findRow = (text: string) => waitFor(() => row(text), { timeout: 10_000 })
const countNow = () => Number(screen.getByText(/^\d+ to deal with$/).textContent?.match(/\d+/)?.[0])

describe("an answer undone", () => {
  it("an accept undone from its toast is waiting again after leaving the Inbox and coming back", async () => {
    const view = await openFriday("/")
    await waitFor(() => expect(view.client.getQueryData(["status"])).toBeTruthy(), { timeout: 20_000 })
    const { user } = view
    const go = async (name: RegExp) => user.click(screen.queryAllByRole("link", { name })[0])
    await go(/^Inbox/)
    await screen.findByRole("list", { name: "Waiting for you" })
    await user.click(await findRow("PHYS 1112 practice prelim"))
    await waitFor(() => expect(view.client.isFetching()).toBe(0), { timeout: 15_000 })
    const before = countNow()
    await user.click(await screen.findByRole("button", { name: /^Accept/ }))
    expect((await waitForSent("suggestion_accept")).body).toMatchObject({ id: 151 })
    await waitFor(async () => expect((await friday.q<Inbox>("inbox")).suggestions.map((s) => s.id)).not.toContain(151))
    // the toast's Undo (the same as Cmd-Z)
    const toasts = screen.getByRole("status")
    await user.click(await within(toasts).findByRole("button", { name: "Undo" }, { timeout: 10_000 }))
    await waitForSent("undo")
    await waitFor(async () => expect((await friday.q<Inbox>("inbox")).suggestions.map((s) => s.id)).toContain(151))
    // away and back
    await go(/^To-do/)
    await waitFor(() => expect(screen.queryByRole("list", { name: "Waiting for you" })).toBeNull())
    await go(/^Inbox/)
    await screen.findByRole("list", { name: "Waiting for you" })
    await waitFor(() => expect(view.client.isFetching()).toBe(0), { timeout: 15_000 })
    // it's waiting on the server: it should be answerable and counted again
    await waitFor(() => expect(row("PHYS 1112 practice prelim").textContent).not.toContain("Accepted"), { timeout: 10_000 })
    expect(countNow()).toBe(before)
    await user.click(row("PHYS 1112 practice prelim"))
    expect(await screen.findByRole("button", { name: /^Accept/ })).toBeTruthy()
  })
})
