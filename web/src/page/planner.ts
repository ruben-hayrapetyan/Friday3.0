// The page's second worker, which makes full plans (change 1, 25 Dec): some seconds of work each, so the page's Friday
// answers meanwhile (worker.ts has it begun, by other.ts). It has the libraries and the search only planning needs, and
// nothing of yours but the week it's sent.
import { fetched, openPython } from "./python"
import { searchIn } from "./search"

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
  const search = WebAssembly.instantiate(await fetched("/friday_search.wasm"))
  const python = await openPython("scipy")
  python.registerJsModule("friday_search", searchIn((await search).instance.exports))
  const solved = python.runPython("from friday.page.start import planner; planner()") as Solved
  return { python, solved }
}
