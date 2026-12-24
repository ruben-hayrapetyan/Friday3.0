// @vitest-environment happy-dom
// The tour, ended and taken again: the guide's leaving can't end the tour taken after it (the audit, 12 Nov: the tour
// ended four seconds after the last one did, whatever was showing then), and isn't cut short on a wide window (23 Dec).
// The guide is a stand-in: no WebGL here.
import { act, cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter, useLocation } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { ShellProvider, useShell } from "./ShellContext"
import { Tour } from "./Tour"

const takes = vi.hoisted(() => ({ ms: 300 })) // the guide's way off the side
vi.mock("@/dialogs/walk/Guide", () => ({
  Guide: class {
    onGone: (() => void) | null = null
    resize() {}
    cue() {}
    dispose() {}
    leave() {
      if (takes.ms < Infinity) setTimeout(() => this.onGone?.(), takes.ms) // it walks off, then says it's gone
      return Math.min(takes.ms, 6000) / 1000 + 1 // at most this long
    }
  },
}))

afterEach(() => {
  takes.ms = 300
  cleanup()
  vi.useRealTimers()
})

function Page() {
  const { tour, setTour } = useShell()
  return (
    <>
      <output>{useLocation().pathname}</output>
      <button onClick={() => setTour(true)}>Take the tour</button>
      {tour && <Tour />}
    </>
  )
}

async function tourEnded() {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
  window.innerWidth = 3440
  const { container } = render(
    <MemoryRouter>
      <ShellProvider today="2026-11-12">
        <Page />
      </ShellProvider>
    </MemoryRouter>,
  )
  act(() => screen.getByRole("button", { name: "Take the tour" }).click())
  await act(async () => void (await vi.dynamicImportSettled()))
  act(() => screen.getByRole("button", { name: "End the tour" }).click())
  const at = () => container.querySelector("output")?.textContent
  const after = async (ms: number) => (await act(async () => void vi.advanceTimersByTime(ms)), !!container.querySelector(".gd-strip"))
  return { after, at }
}

describe("the guide's way off the window", () => {
  it("isn't cut short, however far it is", async () => {
    takes.ms = 6000 // 23 Dec, the audit: four seconds in, they vanished half way across a wide window
    const { after } = await tourEnded()
    expect(await after(5500)).toBe(true)
    expect(await after(600)).toBe(false)
  })

  it("ends the tour all the same when it never says it's gone", async () => {
    takes.ms = Infinity
    const { after } = await tourEnded()
    expect(await after(6500)).toBe(true)
    expect(await after(600)).toBe(false)
  })
})

describe("the tour, ended", () => {
  // 24 Dec, the audit: while the guide walked off, → opened the tour's next page, its card already gone
  it("has no keys any more while the guide walks off", async () => {
    const { after, at } = await tourEnded()
    expect(at()).toBe("/")
    act(() => void window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" })))
    expect(at()).toBe("/")
    expect(await after(400)).toBe(false) // and it's gone as it would be
  })


  it("doesn't end the tour taken again soon after", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
    window.innerWidth = 1440
    render(
      <MemoryRouter>
        <ShellProvider today="2026-11-12">
          <Page />
        </ShellProvider>
      </MemoryRouter>,
    )
    const tour = () => screen.queryByRole("dialog", { name: /^Tour of Friday/ })
    act(() => screen.getByRole("button", { name: "Take the tour" }).click())
    await act(async () => void (await vi.dynamicImportSettled())) // the guide is in
    act(() => screen.getByRole("button", { name: "End the tour" }).click())
    await act(async () => void vi.advanceTimersByTime(400)) // the guide has gone, and the tour with it
    expect(tour()).toBeNull()
    act(() => screen.getByRole("button", { name: "Take the tour" }).click())
    expect(tour()).not.toBeNull()
    await act(async () => void vi.advanceTimersByTime(4000))
    expect(tour()).not.toBeNull()
  })
})
