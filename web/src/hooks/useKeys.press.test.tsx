// @vitest-environment happy-dom
// One press of a key is one action, however long it's held (23 Dec, the audit: holding Space started and stopped the
// timer over and over); only the keys that step go on stepping. And ⌘K closes the Search it opened.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, renderHook } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { useKeys } from "./useKeys"

afterEach(() => (cleanup(), (document.body.innerHTML = "")))

function listening() {
  const client = new QueryClient()
  client.setQueryData(["settings"], {})
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>
  const did: string[] = []
  const say = (name: string) => () => void did.push(name)
  vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")))
  renderHook(() => useKeys({ timer: say("timer"), shove: say("shove"), undo: say("undo"), palette: say("palette"), later: say("later"), earlier: say("earlier"), next: say("next"), previous: say("previous") }), { wrapper })
  const press = (key: string, more: KeyboardEventInit = {}) => {
    const e = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more })
    window.dispatchEvent(e)
    return e
  }
  return { did, press }
}

describe("a key held down", () => {
  it.each([[" "], ["s"]])("%j acts once, and still keeps the page from scrolling", (key) => {
    const { did, press } = listening()
    press(key)
    expect(press(key, { repeat: true }).defaultPrevented).toBe(true)
    press(key, { repeat: true })
    expect(did).toHaveLength(1)
    press(key) // pressed again
    expect(did).toHaveLength(2)
  })

  it("⌘Z undoes one change", () => {
    const { did, press } = listening()
    press("z", { metaKey: true })
    press("z", { metaKey: true, repeat: true })
    expect(did).toEqual(["undo"])
  })

  it.each([["ArrowDown", "later"], ["ArrowUp", "earlier"], ["]", "next"], ["[", "previous"]])("%s goes on stepping", (key, action) => {
    const { did, press } = listening()
    press(key)
    press(key, { repeat: true })
    press(key, { repeat: true })
    expect(did).toEqual([action, action, action])
  })
})

describe("⌘K with something open over the page", () => {
  it("reaches Search when Search is all that's open, and nothing else", () => {
    const { did, press } = listening()
    document.body.innerHTML = '<div role="dialog" aria-modal="true" aria-label="Search" data-search></div>'
    press("k", { metaKey: true })
    expect(did).toEqual(["palette"])
    document.body.innerHTML += '<div role="dialog" aria-modal="true" aria-label="Setup"></div>'
    press("k", { metaKey: true })
    expect(did).toEqual(["palette"])
  })
})
