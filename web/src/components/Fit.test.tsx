// @vitest-environment happy-dom
// Do I have time for this? Only for the change as it is now: a check of what it was a moment ago that failed late
// doesn't stand under the new one (the audit, 12 Nov).
import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { useFit } from "./Fit"

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

/** Each check answered when the test says, by the title it was asked about. */
function server() {
  const waiting = new Map<string, (r: Response) => void>()
  vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise<Response>((answer) => waiting.set(JSON.parse(String(init.body)).input.title, answer))))
  return waiting
}

describe("the check for a change", () => {
  it("doesn't say the check of what the change was failed, once it has changed", async () => {
    vi.useFakeTimers()
    const waiting = server()
    const { result, rerender } = renderHook(({ title }) => useFit("add", { title, when: "fixed" }), { initialProps: { title: "Poker" } })
    await act(async () => void vi.advanceTimersByTime(450)) // "Poker" asked about
    rerender({ title: "Poker night" })
    await act(async () => void waiting.get("Poker")?.(new Response(JSON.stringify({ message: "Friday is busy" }), { status: 500 })))
    expect(result.current.error).toBeNull()
    await act(async () => void vi.advanceTimersByTime(450))
    await act(async () => void waiting.get("Poker night")?.(new Response(JSON.stringify({ verdict: "fits", said: "You have time", exact: false }))))
    expect(result.current.error).toBeNull()
    expect(result.current.fit?.verdict).toBe("fits")
  })
})

// 23 Dec, the audit: the change edited while Check exactly ran, the exact answer for what it was took the new one's
// place: "Checking whether you have time…" until you edited it again, and the new change said to be the one planned
describe("a check of what the change was, answered late", () => {
  const said = (said: string, exact: boolean) => new Response(JSON.stringify({ verdict: "fits", said, exact }))
  async function editedWhilePlanning() {
    vi.useFakeTimers()
    const waiting = server()
    const view = renderHook(({ title }) => useFit("add", { title }), { initialProps: { title: "Poker" } })
    await act(async () => void vi.advanceTimersByTime(450))
    await act(async () => void waiting.get("Poker")?.(said("quick Poker", false)))
    act(() => void view.result.current.exact())
    expect(view.result.current.busy).toBe(true)
    const exact = waiting.get("Poker")!
    view.rerender({ title: "Poker night" })
    await act(async () => void vi.advanceTimersByTime(450))
    await act(async () => void waiting.get("Poker night")?.(said("quick Poker night", false)))
    return { ...view, waiting, exact }
  }

  it("is dropped: the new change keeps its own answer, and isn't the one being planned", async () => {
    const { result, exact } = await editedWhilePlanning()
    expect(result.current.busy).toBe(false) // Check exactly is there to press for this one
    await act(async () => void exact(said("exact Poker", true)))
    expect(result.current.fit?.said).toBe("quick Poker night")
    expect(result.current.busy).toBe(false)
  })

  it("doesn't end the check of the new change, asked for meanwhile", async () => {
    const { result, waiting, exact } = await editedWhilePlanning()
    act(() => void result.current.exact())
    await act(async () => void exact(said("exact Poker", true)))
    expect(result.current.busy).toBe(true)
    await act(async () => void waiting.get("Poker night")?.(said("exact Poker night", true)))
    expect(result.current.busy).toBe(false)
    expect(result.current.fit?.said).toBe("exact Poker night")
  })

  it("is dropped when it's the quick one too, and never takes an exact answer's place", async () => {
    vi.useFakeTimers()
    const asked: { title: string; exact: boolean; answer: (r: Response) => void }[] = []
    vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise<Response>((answer) => {
      const { input, exact } = JSON.parse(String(init.body))
      asked.push({ title: input.title, exact, answer })
    })))
    const { result, rerender } = renderHook(({ title }) => useFit("add", { title }), { initialProps: { title: "A" } })
    await act(async () => void vi.advanceTimersByTime(450)) // the quick check of A, slow
    rerender({ title: "B" })
    await act(async () => void vi.advanceTimersByTime(450))
    act(() => void result.current.exact())
    await act(async () => void asked[2].answer(said("exact B", true)))
    await act(async () => void asked[1].answer(said("quick B", false)))
    await act(async () => void asked[0].answer(said("quick A", false)))
    expect(result.current.fit?.said).toBe("exact B")
  })
})
