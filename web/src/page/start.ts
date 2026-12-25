// The app's Friday when it has no server: one in a worker of the page's own (worker.ts).
import type { Wire } from "../api/wire"
import { KEPT } from "./files"
import { linkTo, type Port } from "./link"

export function inPage(): Wire {
  const worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" })
  const wire = linkTo(worker as Port)
  worker.onerror = (e) => (worker as Port).onmessage?.({ data: { failed: e.message || "Friday couldn't be loaded" } } as MessageEvent)
  return wire
}

/** What Friday says to everyone the first time (scripts/first-answers.mjs), when nothing is kept here yet: shown while it
 * loads, and each answer replaced by its own. */
export async function firstAnswers(): Promise<Record<string, unknown>> {
  if (await kept()) return {}
  const said = await fetch("/first.json").catch(() => null)
  return said?.ok ? ((await said.json()) as Record<string, unknown>) : {}
}

async function kept(): Promise<boolean> {
  try {
    const folder = await (await navigator.storage.getDirectory()).getDirectoryHandle("friday")
    return (await (await folder.getFileHandle(KEPT[0])).getFile()).size > 0
  } catch {
    return false // no such folder, or no room for one, which the worker says
  }
}
