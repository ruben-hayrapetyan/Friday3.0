// @vitest-environment happy-dom
// "You can close this and keep working; Friday carries on": an update that finishes downloading while the window is
// closed goes in then (23 Dec, an audit). The page asked how it was going only while it could be seen, so the update
// waited for the next time you opened Friday, to restart in front of you, and was lost if you logged out first.
import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, expect, it, vi } from "vitest"

const answers = { state: "downloading", asked: 0 }
vi.mock("@/api/client", async (original) => ({
  ...(await original<typeof import("@/api/client")>()),
  query: vi.fn(async () => (answers.asked++, { state: answers.state, staged: answers.state === "ready" ? "/u/9/Friday.app" : null, restart: "now" })),
}))
const { useUpdates } = await import("./updates")

afterEach(() => focusManager.setFocused(undefined))

it("hears that a download is done with the window closed, and then asks no more", async () => {
  const client = new QueryClient()
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>
  const { result } = renderHook(() => useUpdates(), { wrapper })
  await waitFor(() => expect(result.current.data?.state).toBe("downloading"))
  act(() => focusManager.setFocused(false)) // hidden, as react-query hears it
  answers.state = "ready"
  await waitFor(() => expect(result.current.data?.state).toBe("ready"), { timeout: 4000 })
  const asked = answers.asked
  await new Promise((r) => setTimeout(r, 1500))
  expect(answers.asked).toBe(asked)
})
