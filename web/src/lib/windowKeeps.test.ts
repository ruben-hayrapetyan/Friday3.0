// 24 Dec, the user's answer ("The Mac window's look … Keep a copy so they don't"): what a window keeps for itself (glow,
// the Now bar, the drawer's width, the splits) is kept by the browser at Friday's address, so when another program took
// Friday's port, as it can around an update, the window opened at a new address with none of it. The Mac app keeps a
// copy (Mac/Sources/WindowKeeps.swift) and has it put back there; here, that the copy is always told.

import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { setMoreTimePresets } from "./ui"
import { forgetSplit, saveSplit } from "./split"
import { keep, tellWindow } from "./windowKeeps"
import { DEFAULT_LOOK, saveLook } from "@/theme/look"

const said = vi.fn()
const store = new Map<string, string>()
const storage = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
  key: (i: number) => [...store.keys()][i] ?? null,
  get length() {
    return store.size
  },
}
beforeEach(() => {
  store.clear()
  said.mockClear()
  vi.stubGlobal("localStorage", storage)
  vi.stubGlobal("window", { localStorage: storage, webkit: { messageHandlers: { friday: { postMessage: said } } } })
})
afterEach(() => vi.unstubAllGlobals())
const last = () => (said.mock.calls.at(-1)?.[0] as { window: Record<string, string> } | undefined)?.window

test("each of them is told to the Mac app as it changes, with all the others", () => {
  saveLook({ ...DEFAULT_LOOK, glow: "Today", dockStyle: "Minimal" })
  expect(JSON.parse(last()?.["friday-look-v8"] ?? "{}")).toMatchObject({ glow: "Today", dockStyle: "Minimal" })
  keep("friday-drawer-width", "512")
  saveSplit({ key: "break", fallback: 0.4, min: 200, maxShare: 0.6 }, 0.31)
  setMoreTimePresets([5, 10])
  keep("friday-drawer-view", "Tag")
  expect(Object.keys(last() ?? {}).sort()).toEqual(["friday-drawer-view", "friday-drawer-width", "friday-look-v8", "friday-split-break", "friday-ui"])
  expect(last()).toMatchObject({ "friday-drawer-width": "512", "friday-split-break": "0.31" })
})

test("one put back where it starts leaves the copy too", () => {
  const spec = { key: "break", fallback: 0.4, min: 200, maxShare: 0.6 }
  saveSplit(spec, 0.31)
  forgetSplit(spec)
  expect(store.has("friday-split-break")).toBe(false)
  expect(last()).toEqual({})
})

test("opened, the window tells what it already has, and nothing that isn't its look: no key, no half-done Setup", () => {
  store.set("friday-look-v8", "{}")
  store.set("friday.googleTasksKey", "a-secret-of-yours-0123456789")
  store.set("friday-setup", "{}")
  store.set("someone-elses", "x")
  tellWindow()
  expect(last()).toEqual({ "friday-look-v8": "{}" })
})

test("in a browser, or with storage blocked, nothing breaks", () => {
  vi.stubGlobal("window", { localStorage: storage })
  keep("friday-drawer-width", "400")
  tellWindow()
  expect(store.get("friday-drawer-width")).toBe("400")
  vi.stubGlobal("localStorage", { setItem: () => { throw new Error("blocked") }, get length(): number { throw new Error("blocked") } }) // prettier-ignore
  expect(() => (keep("friday-drawer-width", "401"), tellWindow())).not.toThrow()
  expect(said).not.toHaveBeenCalled()
})

test("nothing writes one of them past this: a new one kept the old way would be lost again", () => {
  const src = join(process.cwd(), "src")
  const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => (f === "node_modules" ? [] : statSync(join(dir, f)).isDirectory() ? files(join(dir, f)) : [join(dir, f)]))
  const writes = files(src).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f) && !f.endsWith("windowKeeps.ts") && /localStorage\s*\.\s*(set|remove)Item/.test(readFileSync(f, "utf8")))
  // Each of these isn't the window's look: your clock is kept with your settings, the brief is once a day, and so on.
  const others = ["SettingsPage.tsx", "RepeatImport.tsx", "finding.ts", "todoView.ts", "clock.ts", "setupKept.ts", "Dialogs.tsx", "FirstMinute.tsx"]
  expect(writes.map((f) => f.split("/").at(-1)).filter((f) => !others.includes(f as string))).toEqual([])
})
