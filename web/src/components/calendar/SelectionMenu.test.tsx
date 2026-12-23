// @vitest-environment happy-dom
// "Show what fits" for a time selected on the calendar (23 Dec, the audit): what fits then, not now; all of it on the
// screen; and a check that failed says so.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { ShellProvider } from "@/shell/ShellContext"
import { SelectionMenu } from "./SelectionMenu"

afterEach(() => (cleanup(), vi.unstubAllGlobals(), vi.restoreAllMocks()))

const swaps = (n: number) => Array.from({ length: n }, (_, i) => ({ item_id: i + 1, title: `Task ${i + 1}`, minutes: 60 }))
function menu(answer: () => Response | Promise<Response>, y = 100) {
  const asked: URL[] = []
  vi.stubGlobal("fetch", async (url: RequestInfo | URL) => (asked.push(new URL(String(url), "http://x")), answer()))
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <ShellProvider today="2026-12-23">
        <SelectionMenu selection={{ start: "2026-12-25T15:00", end: "2026-12-25T16:00", x: 40, y } as never} today="2026-12-23" onShove={() => {}} onClose={() => {}} />
      </ShellProvider>
    </QueryClientProvider>,
  )
  return { asked, box: container.firstElementChild as HTMLElement }
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })
const show = () => fireEvent.click(screen.getByRole("button", { name: "Show what fits" }))

describe("what fits in a selected time", () => {
  it("is asked for that time", async () => {
    const { asked } = menu(() => json(swaps(2)))
    show()
    await screen.findByText("Task 1")
    const fits = asked.find((u) => u.pathname.endsWith("/fits"))!
    expect(Object.fromEntries(fits.searchParams)).toEqual({ minutes: "60", start: "2026-12-25T15:00" })
  })

  it("stays on the screen, however long, and scrolls", async () => {
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (this: HTMLElement) {
      return 60 + 35 * this.querySelectorAll("button").length
    })
    const { box } = menu(() => json(swaps(9)), window.innerHeight - 30)
    const bottom = () => Number.parseFloat(box.style.top) + box.offsetHeight
    expect(bottom()).toBeLessThanOrEqual(window.innerHeight)
    show()
    await screen.findByText("Task 9")
    expect(bottom()).toBeLessThanOrEqual(window.innerHeight)
    expect(box.style.overflowY).toBe("auto")
    expect(box.style.maxHeight).toMatch(/100vh/)
  })

  it("near the top opens where you let go", async () => {
    expect(menu(() => json([])).box.style.top).toBe("100px")
  })

  it("says nothing fits only when Friday answered so", async () => {
    menu(() => json([]))
    show()
    expect(await screen.findByText("Nothing fits without something going late.")).toBeTruthy()
    cleanup()
    menu(() => json({ message: "The plan isn't ready yet." }, 500))
    show()
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Couldn’t check what fits: The plan isn't ready yet."))
    expect(screen.queryByText(/Nothing fits/)).toBeNull()
  })
})
