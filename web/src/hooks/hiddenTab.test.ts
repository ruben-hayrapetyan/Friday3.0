// @vitest-environment happy-dom
// 24 Dec, the audit: every open tab held its live stream for as long as it lived, and a browser allows six connections to
// one address, so with six tabs of Friday open none of them could load or save. A tab hidden for a minute lets its go, and
// reads everything again when it's shown; the Mac app's window and the Linux one keep theirs.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, renderHook } from "@testing-library/react"
import { createElement, type ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { HIDDEN_MS, useServerEvents } from "@/api/events"

const open: FakeStream[] = []
class FakeStream {
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  constructor() {
    open.push(this)
  }
  addEventListener() {}
  close() {
    this.closed = true
  }
}

let hidden = false
const turn = (to: boolean) => ((hidden = to), document.dispatchEvent(new Event("visibilitychange")))
const streams = () => open.map((s) => (s.closed ? "closed" : "open"))

function page() {
  const client = new QueryClient()
  const hook = renderHook(() => useServerEvents(), { wrapper: ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children) })
  open.at(-1)?.onopen?.()
  return { client, hook }
}

describe("a tab's live stream", () => {
  beforeEach(() => {
    open.length = 0
    hidden = false
    vi.useFakeTimers()
    vi.stubGlobal("EventSource", FakeStream)
    vi.spyOn(document, "visibilityState", "get").mockImplementation(() => (hidden ? "hidden" : "visible"))
  })
  afterEach(() => {
    cleanup()
    delete (window as unknown as { webkit?: unknown }).webkit
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    vi.useRealTimers()
  })

  it("hidden for a minute: let go; shown again: opened, and everything asked again", () => {
    const { client } = page()
    turn(true)
    vi.advanceTimersByTime(HIDDEN_MS + 1000)
    expect(streams()).toEqual(["closed"])
    client.setQueryData(["plan"], { blocks: [] }, { updatedAt: Date.now() + 5000 })
    turn(false)
    expect(streams()).toEqual(["closed", "open"])
    open[1].onopen?.()
    expect(client.getQueryState(["plan"])?.isInvalidated).toBe(true)
  })

  it("looked away from for a moment: kept, and not opened twice", () => {
    page()
    turn(true)
    vi.advanceTimersByTime(5000)
    turn(false)
    vi.advanceTimersByTime(HIDDEN_MS * 2)
    expect(streams()).toEqual(["open"])
  })

  it("Friday's own window keeps its, hidden or not", () => {
    ;(window as unknown as { webkit: unknown }).webkit = { messageHandlers: { friday: { postMessage: () => {} } } }
    page()
    turn(true)
    vi.advanceTimersByTime(HIDDEN_MS * 3)
    expect(streams()).toEqual(["open"])
  })

  it("closed for good when the page goes", () => {
    const { hook } = page()
    hook.unmount()
    turn(true)
    vi.advanceTimersByTime(HIDDEN_MS * 2)
    turn(false)
    expect(streams()).toEqual(["closed"])
  })
})
