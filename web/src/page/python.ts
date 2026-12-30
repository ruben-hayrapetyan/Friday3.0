// The browser's Python with Friday's code in it: for the worker that runs Friday (worker.ts), and the one that makes its
// full plans (planner.ts).
import type { FileSystem } from "./files"
import { type Search, searchIn } from "./search"

/** The browser's Python (web/get-pyodide.sh), as much of it as is used. */
export type Python = {
  FS: FileSystem & { symlink: (to: string, at: string) => void; unlink: (at: string) => void; readFile: (at: string) => Uint8Array<ArrayBuffer>; writeFile: (at: string, bytes: Uint8Array) => void; analyzePath: (at: string, itself: boolean) => { exists: boolean } }
  loadPackage: (names: string[], how: { messageCallback: () => void }) => Promise<unknown>
  unpackArchive: (bytes: ArrayBuffer, kind: "zip", how: { extractDir: string }) => void
  runPython: (code: string) => unknown
  toPy: (of: object) => unknown
  registerJsModule: (name: string, module: Search) => void
}
const LIBRARIES = ["numpy", "pydantic", "python-dateutil", "tzdata"]

/** Python, with Friday's code where it's looked for, and its search; `more`: libraries besides those Friday itself needs. */
export async function openPython(...more: string[]): Promise<Python> {
  const at = `${self.location.origin}/pyodide/`
  const code = fetched("/friday.zip")
  const search = fetched("/friday_search.wasm").then((bytes) => WebAssembly.instantiate(bytes))
  const { loadPyodide } = (await import(/* @vite-ignore */ `${at}pyodide.mjs`)) as { loadPyodide: (how: object) => Promise<Python> }
  const python = await loadPyodide({ indexURL: at, env: { HOME: "/home/friday", FRIDAY_CONFIG: "/nowhere" } })
  await python.loadPackage([...LIBRARIES, ...more], { messageCallback: () => undefined })
  python.unpackArchive(await code, "zip", { extractDir: "/friday" })
  python.runPython('import sys; sys.path.insert(0, "/friday")')
  python.registerJsModule("friday_search", searchIn((await search).instance.exports))
  return python
}

/** One of the page's own files, whole. */
export async function fetched(at: string): Promise<ArrayBuffer> {
  const file = await fetch(at)
  if (!file.ok) throw new Error(`${at}: ${file.status}`)
  return file.arrayBuffer()
}
