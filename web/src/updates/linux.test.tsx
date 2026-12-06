// @vitest-environment happy-dom
// Friday for Linux's updates on the page (H251–H254): with no Mac app around the page, a downloaded
// update is handed to the server once (`update_install`, server/linux_app.py), and once the new version answers in
// the old one's place the page loads afresh, so it's that version's page too. The Mac's way is held unchanged: the
// page tells the Mac app (webkit), never the server, and never reloads itself.
import { act, renderHook, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"

const said = { host: "linux" as "linux" | null, build: "b1" }
vi.mock("@/api/client", async (original) => ({
  ...(await original<typeof import("@/api/client")>()),
  query: vi.fn(async (name: string) => (name === "status" ? { host: said.host, server_build: said.build } : {})),
}))

const { useNewPageForNewServer, useSwapWhenReady } = await import("./updates")
type Status = Parameters<typeof useSwapWhenReady>[0] & object

const ready = (staged: string, restart: "now" | "quit" = "now"): Status =>
  ({ checks: true, have: "0.7.7", state: "ready", progress: 1, versions: [], popup: false, whats_new: [], restart, staged }) as Status

function wrapperFor() {
  const client = new QueryClient()
  return {
    client,
    wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  }
}

/** Until the page has the server's answer as `said` says it now. */
async function answered(client: QueryClient) {
  await act(async () => void (await client.refetchQueries({ queryKey: ["status"] })))
  await waitFor(() => expect(client.getQueryData<{ server_build: string }>(["status"])?.server_build).toBe(said.build))
}

describe("a downloaded update on Friday for Linux", () => {
  beforeEach(() => {
    said.host = "linux"
    said.build = "b1"
  })

  it("is handed to the server once for each version downloaded, never to a Mac app", async () => {
    const install = vi.fn()
    const posted = vi.fn()
    ;(window as unknown as { webkit: unknown }).webkit = { messageHandlers: { friday: { postMessage: posted } } }
    const { client, wrapper } = wrapperFor()
    const { rerender } = renderHook(({ s }) => useSwapWhenReady(s, install), { wrapper, initialProps: { s: ready("/u/0.7.8/friday-0.7.8") } })
    await answered(client)
    await waitFor(() => expect(install).toHaveBeenCalledTimes(1))
    rerender({ s: ready("/u/0.7.8/friday-0.7.8") })
    await answered(client)
    expect(install).toHaveBeenCalledTimes(1)
    rerender({ s: ready("/u/0.7.9/friday-0.7.9") })
    await waitFor(() => expect(install).toHaveBeenCalledTimes(2))
    expect(posted).not.toHaveBeenCalled()
  })

  it("loads the page afresh once a new version answers, not before and not twice for one", async () => {
    const reload = vi.fn()
    const { client, wrapper } = wrapperFor()
    renderHook(() => useNewPageForNewServer(reload), { wrapper })
    await answered(client)
    await answered(client)
    expect(reload).not.toHaveBeenCalled()
    said.build = "b2"
    await answered(client)
    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1))
    await answered(client)
    expect(reload).toHaveBeenCalledTimes(1)
  })
})

describe("the Mac's way, unchanged", () => {
  beforeEach(() => {
    said.host = null
    said.build = "b1"
  })

  it("never asks the server to install, outside the Mac app or in it", async () => {
    const install = vi.fn()
    const { client, wrapper } = wrapperFor()
    renderHook(() => useSwapWhenReady(ready("/Users/x/Library/Caches/Friday/updates/0.7.8/Friday.app"), install), { wrapper })
    await answered(client)
    await answered(client)
    expect(install).not.toHaveBeenCalled()
  })

  it("never reloads the page when the server's build changes", async () => {
    const reload = vi.fn()
    const { client, wrapper } = wrapperFor()
    renderHook(() => useNewPageForNewServer(reload), { wrapper })
    await answered(client)
    said.build = "b2"
    await answered(client)
    await answered(client)
    expect(reload).not.toHaveBeenCalled()
  })
})
