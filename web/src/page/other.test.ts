// The page's other worker, as Friday has it begun and sent plans to make (other.ts), with made-up ones; a real one plans
// a week in a real Chrome (e2e/in-page.mjs).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { IDLE, other, type OtherWorker } from "./other"

function here() {
  const made: (OtherWorker & { ended: boolean; says: (plan: number) => void })[] = []
  const answered = vi.fn()
  const gone = vi.fn()
  const planner = other(
    () => {
      const worker = { ended: false, postMessage: vi.fn(), terminate: () => void (worker.ended = true), onmessage: null, onerror: null, onmessageerror: null, says: (plan: number) => worker.onmessage?.call(worker as unknown as Worker, { data: new Uint8Array([plan]) } as MessageEvent) } as (typeof made)[number]
      made.push(worker)
      return worker
    },
    answered,
    gone,
  )
  const solve = (n: number) => planner.solve({ toJs: () => new Uint8Array([n]) })
  return { made, answered, gone, planner, solve }
}

/** What a browser says of a worker that failed (not every Node has ErrorEvent: debian's hasn't). */
const failed = (message = "") => ({ message }) as ErrorEvent

describe("the worker that makes full plans", () => {
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => void vi.useRealTimers())

  it("isn't there until there's a plan to make", () => {
    const { made, planner, solve, answered } = here()
    planner.begin()
    expect(made).toHaveLength(0)
    solve(1)
    expect(made).toHaveLength(1)
    expect(made[0].postMessage).toHaveBeenCalledWith(new Uint8Array([1]))
    made[0].says(7)
    expect(answered).toHaveBeenCalledWith(new Uint8Array([7]))
    solve(2)
    expect(made, "the same one makes the next").toHaveLength(1)
  })

  it("is ended and begun again for newer work, and what the old one still says is dropped", () => {
    const { made, planner, solve, answered, gone } = here()
    solve(1)
    planner.begin()
    expect(made.map((w) => w.ended)).toEqual([true, false])
    made[0].says(1)
    made[0].onerror?.call(made[0] as unknown as Worker, failed())
    expect(answered).not.toHaveBeenCalled()
    expect(gone).not.toHaveBeenCalled()
    solve(2)
    made[1].says(2)
    expect(answered).toHaveBeenCalledTimes(1)
  })

  it("says so when it ends by itself, and there's another for the next plan", () => {
    const { made, solve, gone } = here()
    solve(1)
    made[0].onerror?.call(made[0] as unknown as Worker, failed("out of memory"))
    expect(gone.mock.calls).toEqual([["out of memory"]])
    solve(1)
    expect(made).toHaveLength(2)
  })

  it("is let go of after a while with nothing to plan, never while it plans", () => {
    const { made, solve } = here()
    solve(1)
    vi.advanceTimersByTime(2 * IDLE)
    expect(made[0].ended, "still at it").toBe(false)
    made[0].says(1)
    vi.advanceTimersByTime(IDLE - 1)
    solve(2)
    vi.advanceTimersByTime(IDLE)
    expect(made[0].ended, "used again in time").toBe(false)
    made[0].says(2)
    vi.advanceTimersByTime(IDLE)
    expect(made[0].ended).toBe(true)
    solve(3)
    expect(made).toHaveLength(2)
  })
})
