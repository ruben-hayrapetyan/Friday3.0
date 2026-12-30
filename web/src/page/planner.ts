// The page's second worker, which makes full plans (change 1, 25 Dec): some seconds of work each, so the page's Friday
// answers meanwhile (worker.ts has it begun, by other.ts). It has the library only planning needs, and
// nothing of yours but the week it's sent.
import { openPython } from "./python"

type Solved = (job: unknown) => { toJs: () => Uint8Array<ArrayBuffer>; destroy: () => void }

const opened = open()

self.onmessage = ({ data }: MessageEvent<Uint8Array>) => {
  // a promise that fails is nobody's business to a browser; an error is told to whoever began this worker
  plan(data).catch((e) => setTimeout(() => { throw e }))
}

async function plan(data: Uint8Array): Promise<void> {
  const { python, solved } = await opened
  const answer = solved(python.toPy(data))
  const plan = answer.toJs()
  answer.destroy()
  self.postMessage(plan, { transfer: [plan.buffer] })
}

async function open() {
  const python = await openPython("scipy")
  const solved = python.runPython("from friday.page.start import planner; planner()") as Solved
  return { python, solved }
}
