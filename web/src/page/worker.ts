// Friday, running in the page's worker (change 1): the browser's Python, Friday's own code and your week, with no
// server and nothing sent anywhere. One tab at a time runs it, for all of them (tabs.ts).
import { keepFiles, KEPT, type FileSystem, type Handle } from "./files"
import type { Body, ToFriday } from "./messages"
import { oneForAll, wordsOf, type Answer, type Between, type Tab } from "./tabs"

/** The browser's Python (web/get-pyodide.sh), as much of it as is used. */
type Python = {
  FS: FileSystem & { symlink: (to: string, at: string) => void; unlink: (at: string) => void; readFile: (at: string) => Uint8Array<ArrayBuffer>; writeFile: (at: string, bytes: Uint8Array) => void; analyzePath: (at: string, itself: boolean) => { exists: boolean } }
  loadPackage: (names: string[], how: { messageCallback: () => void }) => Promise<unknown>
  unpackArchive: (bytes: ArrayBuffer, kind: "zip", how: { extractDir: string }) => void
  runPython: (code: string) => unknown
  toPy: (of: object) => unknown
}
type Page = { minute: () => void; to_save: () => string; chosen: () => string; answer: (method: string, url: string, body: string | undefined, headers: unknown) => { toJs: () => [number, string]; destroy: () => void } }

declare const __BUILT__: number // when this version was made (in-page.ts)

const LIBRARIES = ["numpy", "pydantic", "python-dateutil", "tzdata"]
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

async function start(tell: Parameters<Tab["start"]>[0]): Promise<(asked: ToFriday) => Answer> {
  const files = await openFiles()
  const [python, code] = await Promise.all([openPython(), openCode()]).catch((e) => {
    throw new Error(NOT_LOADED, { cause: e })
  })
  python.unpackArchive(code, "zip", { extractDir: "/friday" })
  hereIs(python)
  const settle = keepFiles(python.FS, "/data", files)
  const begin = python.runPython('import sys; sys.path.insert(0, "/friday")\nfrom friday.page.start import start; start') as (at: string, tell: (event: string, data: string) => void) => Page
  const friday = begin(`/data/${KEPT[0]}`, (event, data) => tell({ event, data }))
  const minute = () => (hereIs(python), friday.minute(), settle())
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
    const said = friday.answer(method, url, (body as string | null) ?? undefined, python.toPy(headers))
    const [status, text] = said.toJs()
    said.destroy()
    settle() // on the disk before it's said to be done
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

async function openPython(): Promise<Python> {
  const at = `${self.location.origin}/pyodide/`
  const { loadPyodide } = (await import(/* @vite-ignore */ `${at}pyodide.mjs`)) as { loadPyodide: (how: object) => Promise<Python> }
  const python = await loadPyodide({ indexURL: at, env: { HOME: "/home/friday", FRIDAY_CONFIG: "/nowhere" } })
  await python.loadPackage(LIBRARIES, { messageCallback: () => undefined })
  return python
}

async function openCode(): Promise<ArrayBuffer> {
  const code = await fetch("/friday.zip")
  if (!code.ok) throw new Error(`friday.zip: ${code.status}`)
  return code.arrayBuffer()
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
