// The app's Friday when it has no server: one in a worker of the page's own (worker.ts).
import type { Wire } from "../api/wire"
import { linkTo, type Port } from "./link"

export function inPage(): Wire {
  const worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" })
  const wire = linkTo(worker as Port)
  worker.onerror = (e) => (worker as Port).onmessage?.({ data: { failed: e.message || "Friday couldn't be loaded" } } as MessageEvent)
  return wire
}
