// @vitest-environment happy-dom
// How a quick-add line reads as you type: only the line as it is now, never an answer for what it was a moment ago
// (the audit, 12 Nov: a slow answer for "essay fri" came after the box was emptied and showed its due on nothing).
import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { before, readFields, useAsk, useParsed } from "./QuickAdd"

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

/** Each parse answered when the test says, by the text it was asked about. */
function server() {
  const waiting = new Map<string, (r: Response) => void>()
  vi.stubGlobal("fetch", vi.fn((url: string) => new Promise<Response>((answer) => waiting.set(new URL(url, "http://x").searchParams.get("text") ?? "", answer))))
  return (text: string) => waiting.get(text)?.(new Response(JSON.stringify({ fields: { title: text }, spans: [] })))
}

describe("a quick-add line's reading", () => {
  it("drops an answer for what the line was once it has changed", async () => {
    vi.useFakeTimers()
    const answer = server()
    const { result, rerender } = renderHook(({ text }) => useParsed(text), { initialProps: { text: "essay fri" } })
    await act(async () => void vi.advanceTimersByTime(150)) // asked about "essay fri"
    rerender({ text: "" }) // added, and the box emptied
    await act(async () => void answer("essay fri"))
    expect(result.current).toBeNull()
    rerender({ text: "laundry" })
    await act(async () => void vi.advanceTimersByTime(150))
    await act(async () => void answer("laundry"))
    expect(result.current?.fields).toEqual({ title: "laundry" })
  })

  // 23 Dec, the audit: "call mom sat 3pm" was asked its due, and its time was nowhere in the box
  it("keeps the time a line gives, the grammar's or the AI's", () => {
    expect(readFields({ title: "call mom", preset: "Event", start_local: "2026-12-26T15:00", end_local: "2026-12-26T16:00" })).toMatchObject({ start: "2026-12-26T15:00", due: null })
    expect(readFields({ title: "call mom", when: "fixed", start: "2026-12-26T15:00" }).start).toBe("2026-12-26T15:00")
    expect(readFields({ title: "essay", due_local: "2026-12-26T23:59" }).start).toBeNull()
  })

  it("goes back in the box before what's being typed there", () => {
    expect(before("essay due fri ", "")).toBe("essay due fri ")
    expect(before("essay due fri ", " milk")).toBe("essay due fri milk")
  })
})

// 23 Dec, the audit: the AI's error for one line stood under the next one you typed, and the wait had no seconds and no
// way to stop it
describe("a line the AI is asked to read", () => {
  function ai() {
    const waiting = new Map<string, (r: Response) => void>()
    vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise<Response>((answer, no) => {
      waiting.set(JSON.parse(String(init.body)).text, answer)
      init.signal?.addEventListener("abort", () => no(new DOMException("Stopped", "AbortError")))
    })))
    return waiting
  }
  const refused = () => new Response(JSON.stringify({ message: "Your AI is out of credit" }), { status: 502 })
  const read = (title: string) => new Response(JSON.stringify({ command_id: null, result: { title } }))

  it("has its error under that line alone, and it's gone when asked again", async () => {
    const waiting = ai()
    const { result, rerender } = renderHook(({ text }) => useAsk(text), { initialProps: { text: "zxq" } })
    act(() => void result.current.ask())
    await act(async () => void waiting.get("zxq")?.(refused()))
    expect(result.current.error).toBe("Your AI is out of credit")
    rerender({ text: "buy milk" })
    expect(result.current.error).toBeNull()
    rerender({ text: "zxq" })
    act(() => void result.current.ask())
    expect(result.current.error).toBeNull()
  })

  it("failing once the line has changed, says nothing under the new one, which can be asked itself", async () => {
    const waiting = ai()
    const { result, rerender } = renderHook(({ text }) => useAsk(text), { initialProps: { text: "zxq" } })
    act(() => void result.current.ask())
    rerender({ text: "blorp" })
    expect(result.current.busy).toBe(false)
    await act(async () => void waiting.get("zxq")?.(refused()))
    expect(result.current.error).toBeNull()
    act(() => void result.current.ask())
    expect(result.current.busy).toBe(true)
    await act(async () => void waiting.get("blorp")?.(read("Blorp")))
    expect(result.current).toMatchObject({ busy: false, fields: { title: "Blorp" }, error: null })
  })

  it("counts its seconds, and stops when told, with nothing read and nothing wrong", async () => {
    vi.useFakeTimers()
    const waiting = ai()
    const { result } = renderHook(() => useAsk("zxq"))
    act(() => void result.current.ask())
    await act(async () => void vi.advanceTimersByTime(3000))
    expect(result.current).toMatchObject({ busy: true, seconds: 3 })
    await act(async () => result.current.stop())
    expect(result.current).toMatchObject({ busy: false, fields: null, error: null })
    await act(async () => void waiting.get("zxq")?.(read("late")))
    expect(result.current.fields).toBeNull()
  })
})
