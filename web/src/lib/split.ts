// Where a split between the calendar's hours and a list beside them sits, kept per split (20 Dec, the user: the line
// between a break day's hours and its list "should be a slider that saves position ... and the position of that
// slider shouldn't affect other sliders' positions wether it is activly being shown or not"). Each split has its own
// key, read and written only by it; the to-do drawer's width (shell/ShellContext.tsx) is its own as well.
import { useCallback, useState } from "react"

/** A split: its key, where it starts, the list's least width (px), and the most of the width the list may take. */
export interface SplitSpec {
  key: string
  fallback: number // the list's share of the width, 0 to 1
  min: number
  maxShare: number
}

const storeKey = (spec: SplitSpec) => `friday-split-${spec.key}`

/** The list's share where it was left, or where it starts: something saved wrong is the start again. */
export function loadSplit(spec: SplitSpec): number {
  try {
    const saved = Number(localStorage.getItem(storeKey(spec)) ?? "")
    return saved > 0 && saved < 1 ? saved : spec.fallback
  } catch {
    return spec.fallback
  }
}

export function saveSplit(spec: SplitSpec, share: number): void {
  try {
    localStorage.setItem(storeKey(spec), String(Math.round(share * 1000) / 1000))
  } catch {
    // private mode: the place lasts this visit
  }
}

export function forgetSplit(spec: SplitSpec): void {
  try {
    localStorage.removeItem(storeKey(spec))
  } catch {
    // nothing kept to forget
  }
}

/** The list's width in pixels out of `total`: never under its least, and the hours always keep their share. */
export function laneWidth(spec: SplitSpec, share: number, total: number): number {
  return Math.round(Math.min(Math.max(spec.min, share * total), total * spec.maxShare))
}

/** A split's share, and setting it (kept at once) or putting it back where it starts. */
export function useSplit(spec: SplitSpec): { share: number; set: (share: number) => void; reset: () => void } {
  const [share, setShare] = useState(() => loadSplit(spec))
  const set = useCallback(
    (next: number) => {
      const kept = Math.min(0.95, Math.max(0.05, next))
      setShare(kept)
      saveSplit(spec, kept)
    },
    [spec],
  )
  const reset = useCallback(() => {
    forgetSplit(spec)
    setShare(spec.fallback)
  }, [spec])
  return { share, set, reset }
}
