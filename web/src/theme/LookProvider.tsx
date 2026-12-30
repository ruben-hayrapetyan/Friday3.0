// The look in effect, for every component: change it from Settings, read area colors anywhere.

import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react"
import { IN_THE_APP } from "@/api/wire"
import { useAreas, useSettings } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { PIGMENTS, pigment } from "@/lib/pigments"
import { applyLook, areaHex, defaultLook, isLight, keptHere, loadLook, type Look, saveLook, type SharedLook, sharedOf, wearing } from "./look"
import { type Kind, type Marks, type Skin, skin } from "./skin"

interface LookContext {
  look: Look
  light: boolean
  setLook: (change: Partial<Look> | null) => void // null resets to the default
  color: (area: string | null | undefined, preset?: string | null) => string
  skinOf: (kind: Kind, area: string | null | undefined, x?: Marks, preset?: string | null) => Skin
}

const Ctx = createContext<LookContext | null>(null)

export function LookProvider({ children }: { children: ReactNode }) {
  const [look, setState] = useState(loadLook)
  const [light, setLight] = useState(() => isLight(look))
  useEffect(() => {
    applyLook(look)
    setLight(isLight(look))
    if (look.theme !== "Match system") return
    const media = matchMedia("(prefers-color-scheme: light)")
    const follow = () => {
      applyLook(look)
      setLight(isLight(look))
    }
    media.addEventListener("change", follow)
    return () => media.removeEventListener("change", follow)
  }, [look])
  const keep = useKeptLook(look, setState)
  const setLook = useCallback(
    (change: Partial<Look> | null) => {
      setState((old) => {
        const next = change === null ? resetOf(old) : { ...old, ...change }
        saveLook(next)
        return next
      })
      keep(change)
    },
    [keep],
  )
  const hues = useAreaHues()
  const taken = useEventPaints()
  const value = useMemo<LookContext>(() => {
    const kinds = kindPaints(taken)
    // A tag's own paint, else (work with no tag) its kind's, else the neutral gray of meals and routines.
    const color = (area: string | null | undefined, preset?: string | null) => {
      const tagged = area ? hues.get(area) : undefined
      if (tagged !== undefined) return paintOf(tagged, light)
      return pigment(preset ? kinds[preset] : null, light) ?? areaHex("n", light)
    }
    // Work with neither a tag nor a kind with a paint wears the ink Friday writes in, not gray.
    const paint = (kind: Kind, area: string | null | undefined, preset?: string | null) =>
      area || kind === "routine" || kind === "fixed" || (preset && kinds[preset]) ? color(area, preset) : "var(--color-accent)"
    return { look, light, setLook, color, skinOf: (kind, area, x, preset) => skin(kind, paint(kind, area, preset), look, light, x) }
  }, [look, light, setLook, hues, taken])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

const INK_RESTS_MS = 400

/** The look kept with your settings (`look`), worn here once they've come, and kept there as it changes here; saved
 * quietly, as a view is (no toast, the plan isn't asked to change). A look this window kept before moves there once,
 * when they have none. Returns: keep a change made here. */
function useKeptLook(look: Look, setState: (f: (old: Look) => Look) => void): (change: Partial<Look> | null) => void {
  const settings = useSettings().data as { look?: SharedLook | null } | undefined
  const save = useCommand("settings_set", {
    quiet: true,
    optimistic: (client, input) => client.setQueryData(["settings"], (was: Record<string, unknown> | undefined) => (was ? { ...was, [input.key]: input.value } : was)),
  })
  const current = useRef(look)
  current.current = look
  // Dragged, the ink is painted at each step and saved once it rests (23 Dec, the audit: thirty saves, and Undo took
  // back one step of them). Until then what's kept is from before it, and isn't put back on.
  const resting = useRef<ReturnType<typeof setTimeout> | null>(null)
  // This window's own look is moved into settings once: a save that failed puts "none kept" back, and that had sent it
  // again, and again, as fast as the server could refuse.
  const moved = useRef(false)
  // The look from before the first change ever saved, when settings had none: what Undo of that change goes back to (24
  // Dec, the audit: it said "Undone" and the page stayed as it was)
  const before = useRef<Look | null>(null)
  const saved = useRef(false) // it went through: "none kept" after that is its Undo, not a refusal
  const [refused, setRefused] = useState(0) // a look that couldn't be saved comes off: what's kept is put back on
  const kept = settings?.look
  const loaded = !!settings
  // Settings keep no look yet, or haven't come to say so: a drag begun just before they came took its own first step for
  // the look before it, and Undo went back to that (24 Dec)
  const none = useRef(true)
  none.current = !kept
  useEffect(() => {
    if (!loaded || resting.current) return
    if (kept) {
      setState((old) => {
        const worn = wearing(old, kept)
        if (JSON.stringify(worn) === JSON.stringify(old)) return old
        saveLook(worn)
        return worn
      })
    } else if (kept === null && saved.current && before.current) {
      const back = sharedOf(before.current)
      setState((old) => {
        const worn = wearing(old, back)
        saveLook(worn)
        return worn
      })
      before.current = null
      saved.current = false
    } else if (kept === null && keptHere() && !moved.current) {
      moved.current = true
      save({ key: "look", value: sharedOf(current.current) })
    }
  }, [loaded, JSON.stringify(kept), refused]) // eslint-disable-line react-hooks/exhaustive-deps
  return useCallback(
    (change: Partial<Look> | null) => {
      const next = change === null ? resetOf(current.current) : { ...current.current, ...change } // reset: the default, everywhere
      const shared = sharedOf(next)
      const waits = resting.current !== null
      if (!waits && change !== null && JSON.stringify(shared) === JSON.stringify(sharedOf(current.current))) return
      moved.current = true
      if (none.current) before.current ??= current.current
      if (resting.current) clearTimeout(resting.current)
      resting.current = null
      const now = async () => {
        resting.current = null
        if (await save({ key: "look", value: shared })) return void (saved.current = true)
        if (none.current) before.current = null
        setRefused((n) => n + 1)
      }
      if (change && Object.keys(change).every((k) => k === "accentHue")) resting.current = setTimeout(() => void now(), INK_RESTS_MS)
      else void now()
    },
    [save],
  )
}

/** The default look; what Appearance doesn't show stays: the calendars you switched on under Show, and how the To-do
 * page's rows are drawn, but on the iPhone, where it does show those (23 Dec, the audit: a reset took the calendars'
 * events off the Plan page). */
const resetOf = (look: Look): Look => {
  const usual = defaultLook()
  return { ...usual, showing: look.showing, showFiltered: look.showFiltered, todoRows: IN_THE_APP ? usual.todoRows : look.todoRows }
}

export function useLook(): LookContext {
  const value = useContext(Ctx)
  if (!value) throw new Error("useLook outside LookProvider")
  return value
}

// Chroma's paints, in the order tags are dealt them: each far from the one before, so neighbors never look alike.
// Vermilion is left out: red is kept for now and overdue.
export const AUTO_PAINTS = ["blue", "orange", "green", "violet", "yellow", "pink", "sapgreen", "purple", "graphite"]
// Work with no tag wears its kind's paint (soft, as an event's): everything towards finishing schoolwork is one green,
// meals are yellow, errands Manganese Blue (a paint no event wears), and the rest each have a paint of their own.
export const SCHOOLWORK = ["Assignment", "Reading", "Exam prep", "Project"]
export const KIND_PAINT: Record<string, string> = {
  ...Object.fromEntries(SCHOOLWORK.map((kind) => [kind, "green"])),
  Routine: "yellow",
  Errand: "manganese",
  Task: "manganese", // a personal to-do, as an errand is (C97)
  "Work task": "blue", // C97, your choice (b): an event paint, moved off any your events wear, as habits' is
  "Side project": "violet",
  Habit: "purple",
  Maybe: "graphite",
}
// Where a kind goes when an event category or calendar wears its paint, nearest the look first.
const SPARE_PAINTS = ["violet", "graphite", "purple", "pink", "orange", "blue", "sapgreen"]
// The kinds whose paint gives way; schoolwork's green and meals' yellow are yours (colors) and stay, and
// errands' is one no event wears.
const MOVABLE = ["Side project", "Habit", "Maybe", "Work task"]

/** Each kind's paint, moved off paints your events wear (`taken`: their categories' and calendars' pigments) where a
 * spare one is left: "Professional meetings" in Ultramarine sends habits to another paint. Two kinds never share
 * one they were moved to. */
export function kindPaints(taken: Set<string>): Record<string, string> {
  const paints = { ...KIND_PAINT }
  const used = new Set(Object.entries(paints).filter(([k]) => !MOVABLE.includes(k)).map(([, p]) => p))
  for (const kind of MOVABLE) {
    const own = paints[kind]
    const free = (p: string) => !taken.has(p) && !used.has(p)
    paints[kind] = free(own) ? own : (SPARE_PAINTS.find(free) ?? own)
    used.add(paints[kind])
  }
  return paints
}

/** The pigments your events wear by category or by a calendar's chosen color. */
function useEventPaints(): Set<string> {
  const settings = useSettings().data as { categories?: { categories?: { color?: string }[] }; calendar_look?: { colors?: Record<string, string> } } | undefined
  return useMemo(
    () =>
      new Set(
        [...(settings?.categories?.categories ?? []).map((c) => c.color), ...Object.values(settings?.calendar_look?.colors ?? {})].filter(
          (p): p is string => !!p,
        ),
      ),
    [settings],
  )
}
// Kept for older tags given a hue: the swatches now offer Chroma's paints.
export const AUTO_HUES = [265, 60, 155, 0, 290, 200, 30, 120, 330, 230, 90, 180]

type Paint = number | "n" | string // a hue, the neutral gray, or a pigment's id

/** Each tag's paint: a pigment it was given, a hue (a number, or "n" for gray), an old hex color's hue, or the next
 * of Chroma's paints in the order the tags were made. */
function useAreaHues(): Map<string, Paint> {
  const areas = useAreas().data ?? []
  return useMemo(() => new Map(areas.map((a, i) => [a.name, hueOf(a.color, i)])), [areas])
}

export function hueOf(color: string | null | undefined, index: number): Paint {
  if (color === "n") return "n"
  if (color && PIGMENTS.some((p) => p.id === color)) return color
  if (color && /^\d{1,3}$/.test(color)) return Number(color) % 360
  if (color && /^#[0-9a-f]{6}$/i.test(color)) return hexHue(color)
  return AUTO_PAINTS[index % AUTO_PAINTS.length]
}

/** A paint as a color: a pigment's, else a hue's. */
export function paintOf(paint: Paint, light: boolean): string {
  return typeof paint === "string" && paint !== "n" ? (pigment(paint, light) ?? areaHex("n", light)) : areaHex(paint as number | "n", light)
}

/** The OKLCH hue of a hex color. */
function hexHue(hex: string): number {
  const lin = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  const [r, g, b] = lin
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
  return Math.round(((Math.atan2(bb, a) * 180) / Math.PI + 360) % 360)
}
