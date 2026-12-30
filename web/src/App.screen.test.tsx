// Friday's server is on this computer: no network, or a read that fails while the server restarts, is no reason to
// stop reading or to take the page away (23 Dec, the audit).
import { QueryClient } from "@tanstack/react-query"
import { act, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { CouldNotStart, FROM_THE_BUILD, setWire, THE_SERVER } from "@/api/wire"
import { Friday } from "./App"
import { READS } from "./api/wire"
import { friday, openFriday } from "@/test/friday"

const real = () => globalThis.fetch
let put: typeof fetch | null = null

/** Every read of `name` goes through `answer` instead of the server; put back after each test. */
function reads(name: string, answer: () => Promise<Response>): { asked: () => number } {
  const before = real()
  put ??= before
  let asked = 0
  const held = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url
    if (!url.includes(`/api/q/${name}`)) return before(input, init)
    asked++
    return answer()
  }) as typeof fetch
  globalThis.fetch = held
  window.fetch = held
  return { asked: () => asked }
}
const gone = async (): Promise<Response> => {
  throw new TypeError("Failed to fetch")
}
function back() {
  if (put) globalThis.fetch = window.fetch = put
  put = null
}

afterEach(() => {
  back()
  setWire(THE_SERVER)
  window.dispatchEvent(new Event("online"))
})

describe("with no network (web-shell#0: Friday's server is on this computer, so nothing waits for Wi-Fi)", () => {
  it("what changed is read again, and a page not opened before opens", async () => {
    const { client, user } = await openFriday("/todo")
    await waitFor(() => expect(client.getQueryData(["items"])).toBeTruthy())
    act(() => void window.dispatchEvent(new Event("offline")))
    const made = await friday.c<{ result: { item: { id: number } } }>("add", { title: "Added on the plane", duration_min: 30 })
    await act(() => client.invalidateQueries({ queryKey: ["items"] }))
    await waitFor(() => expect(client.getQueryData<{ id: number }[]>(["items"])?.some((i) => i.id === made.result.item.id)).toBe(true))
    await user.click(screen.getAllByRole("link", { name: /Rules/ })[0])
    await waitFor(() => expect(client.getQueryState(["rules"])?.status ?? "none").toBe("success"))
  })

  it("the app reads the same way as these tests do", () => {
    expect(READS.networkMode).toBe("always")
  })
})

describe("while the server doesn't answer", () => {
  it("the page stays, with what you were typing, and says it's reconnecting until it's back", async () => {
    // One status read that failed (its retry too) replaced the whole app with "Can't reach fridayd": the event being
    // written, an open dialog and Setup's answers were gone when the server came back
    const { client, user } = await openFriday("/")
    await user.keyboard("{Meta>}k{/Meta}")
    const box = within(await screen.findByRole("dialog", { name: "Search" })).getByRole("textbox", { name: "Search" })
    await user.type(box, "half a thought")
    reads("status", gone)
    await act(() => client.refetchQueries({ queryKey: ["status"] }))
    expect(client.getQueryState(["status"])?.status).toBe("error")
    expect((box as HTMLInputElement).isConnected).toBe(true)
    expect((box as HTMLInputElement).value).toBe("half a thought")
    expect(await screen.findByText("Reconnecting to Friday…")).toBeTruthy()
    back()
    await waitFor(() => expect(screen.queryByText("Reconnecting to Friday…")).toBeNull()) // asked again by itself
    expect((box as HTMLInputElement).value).toBe("half a thought")
  })

  it("never having answered, it says so in plain words, with Try again, and opens once it does", async () => {
    const status = reads("status", gone)
    render(<Friday client={new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } })} />)
    expect(await screen.findByText("Friday isn't answering. It may be starting again.")).toBeTruthy()
    expect(document.body.textContent).not.toContain("fridayd")
    const before = status.asked()
    act(() => screen.getByRole("button", { name: "Try again" }).click())
    await waitFor(() => expect(status.asked()).toBeGreaterThan(before))
    expect(screen.getByText("Friday isn't answering. It may be starting again.")).toBeTruthy() // no blank between tries
    back()
    await screen.findByRole("button", { name: "Settings" }, { timeout: 20_000 }) // asked again by itself
  })

  it("not set up yet, it says it's getting ready, and opens by itself once it is", async () => {
    // Opened while it was still installing, Friday for Linux told you to run `fridayd init`, which a download doesn't have
    let ready = false
    const now = await friday.q<object>("status")
    reads("status", async () => new Response(JSON.stringify({ ...now, ready }), { headers: { "content-type": "application/json" } }))
    render(<Friday client={new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } })} />)
    expect(await screen.findByText("Friday is getting ready…")).toBeTruthy()
    expect(document.body.textContent).not.toContain("fridayd")
    ready = true
    await screen.findByRole("button", { name: "Settings" }, { timeout: 20_000 })
  })
})

describe("the first time in a page of its own, before Friday is loaded (change 1)", () => {
  /** A page opened on what Friday says to everyone's first visit (first.json), the Friday in it `loaded` or `broken` later. */
  async function firstTime() {
    const client = new QueryClient({ defaultOptions: { queries: { ...READS, retry: false } } })
    const said = async (name: string) => client.setQueryData([name], await friday.q<object>(name), { updatedAt: FROM_THE_BUILD })
    await Promise.all(["status", "settings"].map(said))
    const terms = await friday.q<object>("terms")
    client.setQueryData(["terms"], { ...terms, accepted: null, needed: true }, { updatedAt: FROM_THE_BUILD })
    let loaded = () => {}
    let broken = (_: Error) => {}
    const load = new Promise<void>((ok, no) => ([loaded, broken] = [ok, no]))
    let accepted = false
    setWire({
      events: () => ({ onopen: null, onerror: null, addEventListener: () => undefined, close: () => undefined }), // nothing to tell yet
      ask: async (url, init) => {
        await load
        if (url.includes("/api/c/terms_accept")) accepted = true
        // answered in the order asked: what it had said of the terms before you pressed Accept comes back late
        if (url.includes("/api/q/terms")) return new Response(JSON.stringify({ ...terms, accepted: null, needed: !accepted }), { headers: { "content-type": "application/json" } })
        return THE_SERVER.ask(url, init)
      },
    })
    render(<Friday client={client} />)
    return { client, loaded: () => loaded(), broken: (e: Error) => broken(e) }
  }

  it("the terms are there at once, and accepted once is accepted for good", async () => {
    const { loaded, client } = await firstTime()
    const asksAgain: boolean[] = []
    screen.getByText(/^Before you start, read Friday's terms/)
    act(() => screen.getByRole("button", { name: "Accept" }).click())
    await waitFor(() => expect(screen.queryByRole("button", { name: "Accept" })).toBeNull())
    const stop = client.getQueryCache().subscribe(() => asksAgain.push(client.getQueryData<{ needed: boolean }>(["terms"])!.needed))
    loaded()
    await waitFor(() => expect(client.getQueryState(["terms"])?.dataUpdatedAt).toBeGreaterThan(0))
    await waitFor(() => expect(client.isFetching()).toBe(0), { timeout: 10_000 })
    stop()
    expect(asksAgain).not.toContain(true)
  })

  it("a Friday that couldn't be loaded says so, whatever was on the screen", async () => {
    const { broken } = await firstTime()
    broken(new CouldNotStart("Friday didn't load all the way."))
    expect(await screen.findByText("Friday didn't load all the way.")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy()
  })
})
