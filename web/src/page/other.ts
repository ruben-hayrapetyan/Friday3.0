// The page's other worker (planner.ts), as Friday's Python has it (src/friday/page/planner.py Other): there once there's a
// plan to make, and let go of when there's been none for a while, as it takes as much memory as Friday itself does.

export type OtherWorker = Pick<Worker, "postMessage" | "terminate" | "onmessage" | "onerror" | "onmessageerror">

/** What Python hands over: bytes of its own, to be copied out. */
type Bytes = { toJs: () => Uint8Array }

export const IDLE = 5 * 60_000

export function other(make: () => OtherWorker, answered: (plan: Uint8Array) => void, gone: (why: string) => void) {
  let worker: OtherWorker | null = null
  let idle: ReturnType<typeof setTimeout> | undefined

  function end(): void {
    clearTimeout(idle)
    worker?.terminate()
    worker = null
  }

  function there(): OtherWorker {
    if (worker) return worker
    const made = make()
    const mine = (does: () => void) => () => void (worker === made && does()) // not one that was ended meanwhile
    made.onmessage = ({ data }) => mine(() => ((idle = setTimeout(end, IDLE)), answered(data as Uint8Array)))()
    made.onerror = (e) => mine(() => (end(), gone(e.message || "it didn't load")))()
    made.onmessageerror = mine(() => (end(), gone("its answer couldn't be read")))
    return (worker = made)
  }

  return {
    /** Another in the place of the one there is, whatever that was doing. */
    begin(): void {
      if (!worker) return
      end()
      there() // it's wanted at once: one that's busy is only ended for newer work
    },
    solve(job: Bytes): void {
      clearTimeout(idle)
      there().postMessage(job.toJs())
    },
  }
}
