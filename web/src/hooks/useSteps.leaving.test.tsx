// @vitest-environment happy-dom
// A length set with − and + is saved, wherever you go next (23 Dec, the audit: it was sent only 0.6 to 0.7 seconds after
// the last tap, by the box it was set in; closed before that, the number you had seen was dropped without a word).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, render, renderHook, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { EstimateNudge } from "@/components/EstimateNudge"
import { useSteps } from "./useSteps"

beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }))
afterEach(() => (cleanup(), vi.useRealTimers(), vi.unstubAllGlobals()))
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

describe("a value stepped with − and +", () => {
  it("is saved when its box closes before the taps are saved, once", async () => {
    const save = vi.fn()
    const { result, unmount } = renderHook(() => useSteps(60, save, 600))
    act(() => result.current.set(75))
    await wait(100)
    unmount()
    expect(save.mock.calls).toEqual([[75]])
    await wait(2000)
    expect(save).toHaveBeenCalledTimes(1)
  })

  it("isn't sent again on closing once it was saved, nor when nothing was set", async () => {
    const save = vi.fn()
    const { result, unmount } = renderHook(() => useSteps(60, save, 600))
    act(() => result.current.set(75))
    await wait(700)
    unmount()
    expect(save.mock.calls).toEqual([[75]])
    renderHook(() => useSteps(60, save, 600)).unmount()
    expect(save).toHaveBeenCalledTimes(1)
  })

  it("is saved by what saved it when you tapped, not by what's on screen since", async () => {
    const first = vi.fn()
    const second = vi.fn()
    const { result, rerender } = renderHook(({ save }) => useSteps(60, save, 600), { initialProps: { save: first } })
    act(() => result.current.set(75))
    rerender({ save: second })
    await wait(700)
    expect(first.mock.calls).toEqual([[75]])
    expect(second).not.toHaveBeenCalled()
  })
})

describe("the estimate under what you're timing", () => {
  it("goes to the task it was set on when the timer moves to another at once", async () => {
    const sent: unknown[] = []
    vi.stubGlobal("fetch", vi.fn(async (_: string, init?: RequestInit) => (sent.push(JSON.parse(String(init?.body))), new Response(JSON.stringify({ command_id: 1, result: { item: { title: "Essay", duration_min: 75 } } })))))
    const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } })
    const item = (id: number, title: string, duration_min: number) => client.setQueryData(["item", id], { item: { id, title, amount: "fixed", duration_min, done_min: 0 } })
    item(1, "Essay", 60)
    item(2, "Reading", 30)
    const nudge = (id: number) => <QueryClientProvider client={client}><EstimateNudge itemId={id} /></QueryClientProvider>
    const { rerender } = render(nudge(1))
    act(() => screen.getByRole("button", { name: "15 minutes more" }).click())
    expect(screen.getByTestId("estimate-text").textContent).toContain("1h 15m expected")
    rerender(nudge(2))
    expect(screen.getByTestId("estimate-text").textContent).toContain("30m expected") // Reading's own, not Essay's tap
    await wait(1000)
    expect(sent).toEqual([{ id: 1, duration_min: 75 }])
  })
})
