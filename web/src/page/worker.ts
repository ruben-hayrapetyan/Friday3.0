// Friday, running in the page's worker (change 1): the browser's Python, Friday's own code and your week, with no
// server and nothing sent anywhere. One tab at a time runs it, for all of them (tabs.ts).
import { keepFiles, KEPT, type Handle } from "./files"
import { changes, type Body, type ToFriday } from "./messages"
import { other } from "./other"
import { type Devices, inStep } from "./post"
import { openPython, type Python } from "./python"
import { oneForAll, wordsOf, type Answer, type Between, type Friday, type Tab } from "./tabs"

/** In how many seconds there's more of a full plan to do; none, when that waits for a change or an answer. */
type More = number | undefined
type Page = { devices: Devices; minute: () => void; planning: () => More; planned: (plan: unknown) => More; planner_gone: (why: string) => More; to_save: () => string; chosen: () => string; answer: (method: string, url: string, body: string | undefined, headers: unknown, later: (status: number, text: string) => void) => { toJs: () => [number, string]; destroy: () => void } }

declare const __BUILT__: number // when this version was made (in-page.ts)

const NOT_LOADED = "Friday didn't load all the way. Check your internet, then try again."
const NO_ROOM = "This window can't keep anything, so Friday can't keep your week here. A private window does that: open Friday in an ordinary one."

self.onmessage = ({ data }: MessageEvent<ToFriday>) => ask(data)
const ask = oneForAll({
  built: __BUILT__,
  page: (said) => self.postMessage(said),
  others: new BroadcastChannel("friday") as Between,
  turn: () => new Promise((mine) => void navigator.locks.request("friday", () => (mine(), new Promise(() => undefined)))),
  start,
})

async function start(tell: Parameters<Tab["start"]>[0]): Promise<Friday> {
  const files = await openFiles()
  const python = await openPython().catch((e) => {
    throw new Error(NOT_LOADED, { cause: e })
  })
  hereIs(python)
  const settle = keepFiles(python.FS, "/data", files)
  const begin = python.runPython("from friday.page.start import start; start") as (at: string, tell: (event: string, data: string) => void, planner: object) => Page
  const planner = other(
    () => new Worker(new URL("./planner.ts", import.meta.url), { type: "module" }),
    (plan) => (goOn(friday.planned(python.toPy(plan))), others.changed()),
    (why) => goOn(friday.planner_gone(why)),
  )
  const friday = begin(`/data/${KEPT[0]}`, (event, data) => tell({ event, data }), planner)
  let next: ReturnType<typeof setTimeout> | undefined
  function goOn(after: More): void {
    settle()
    clearTimeout(next)
    if (after !== undefined) next = setTimeout(() => goOn(friday.planning()), after * 1000)
  }
  const others = inStep(friday.devices, (of) => python.toPy(of), () => goOn(friday.planning()))
  const minute = () => (hereIs(python), friday.minute(), goOn(friday.planning()), others.changed())
  setTimeout(minute) // what's due by now, once the page has its first answers
  setInterval(minute, 60_000)
  return ({ id, method, url, headers, body }) => {
    if (url === "/api/backup") {
      try {
        return { id, status: 200, body: backup(python, friday, body) }
      } catch (e) {
        // no room for a second copy of a large week, say: Friday itself goes on
        return { id, status: 500, body: JSON.stringify({ message: `This browser couldn't copy your week (${wordsOf(e)}).` }) }
      }
    }
    if (url.startsWith("/api/devices")) {
      const said = others.ask(method, url, (body as string | null) ?? undefined)
      return said.then(([status, text]) => ({ id, status, body: text }))
    }
    let later: (said: Answer) => void = () => undefined
    const once = new Promise<Answer>((said) => (later = said))
    const said = friday.answer(method, url, (body as string | null) ?? undefined, python.toPy(headers), (status, text) => later({ id, status, body: text }))
    const [status, text] = said.toJs()
    said.destroy()
    settle() // on the disk before it's said to be done
    if (!status) return once // the other worker makes a plan for it first
    if (changes({ method, url })) setTimeout(() => (goOn(friday.planning()), others.changed())) // once you have your answer
    return { id, status, body: text }
  }
}

/** A copy of the week, to save as a file; or a file you chose, brought to where Friday looks for it. */
function backup({ FS }: Python, friday: Page, chosen: Body | null): Body {
  const at = chosen ? friday.chosen() : friday.to_save()
  if (chosen) {
    FS.writeFile(at, chosen as Uint8Array)
    return JSON.stringify({ file: at.slice(at.lastIndexOf("/") + 1) })
  }
  const copy = FS.readFile(at)
  FS.unlink(at)
  return copy
}

/** The device's time zone, where Friday looks for a computer's (core/time.device_zone): a link, which may point nowhere. */
function hereIs(python: Python): void {
  const at = "/etc/localtime"
  python.FS.mkdirTree("/etc")
  if (python.FS.analyzePath(at, true).exists) python.FS.unlink(at)
  python.FS.symlink(`/usr/share/zoneinfo/${Intl.DateTimeFormat().resolvedOptions().timeZone}`, at)
}

async function openFiles(): Promise<Record<string, Handle>> {
  try {
    const folder = await (await navigator.storage.getDirectory()).getDirectoryHandle("friday", { create: true })
    return Object.fromEntries(await Promise.all(KEPT.map(async (name) => [name, await opened(await folder.getFileHandle(name, { create: true }))] as const)))
  } catch (e) {
    throw new Error(NO_ROOM, { cause: e })
  }
}

/** The file, once the tab that had it has let go: one that was just closed or reloaded takes a moment. */
async function opened(file: FileSystemFileHandle, tries = 20): Promise<FileSystemSyncAccessHandle> {
  try {
    return await file.createSyncAccessHandle()
  } catch (e) {
    if (!tries) throw e
    await new Promise((later) => setTimeout(later, 100))
    return opened(file, tries - 1)
  }
}
