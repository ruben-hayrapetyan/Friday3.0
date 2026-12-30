// The app's Friday when it has no server: one in a worker of the page's own (worker.ts).
import type { Wire } from "../api/wire"
import { KEPT } from "./files"
import { linkTo, type Port } from "./link"

const ADDS = /^\/api\/c\/(add|plate_save|backup_restore)\b/

/** Asks the browser not to clear your week when it runs low on room, once there's something in it. Firefox puts that to
 * you, so there it's asked the once; the others decide by how much you use Friday, so it's worth asking again. */
function askToKeep(first: boolean): void {
  if (first || "userAgentData" in navigator) void navigator.storage.persist?.()
}

export function inPage(): Wire {
  const wire = begun()
  let asked = false
  void kept().then((there) => there && ((asked = true), askToKeep(false)))
  return {
    ...wire,
    ask: async (url, init) => {
      const said = await wire.ask(url, init)
      if (!asked && said.ok && ADDS.test(url)) (asked = true), askToKeep(true)
      return said
    },
  }
}

function begun(): Wire {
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
