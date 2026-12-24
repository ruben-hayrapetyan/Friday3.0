// How a block is painted (the design's `theme().skin`): by kind, in its area's color, soft or solid, with the
// current block and the selected one ringed.

import { contrast, mixSrgb } from "./contrast"
import { type Look, PAPER } from "./look"

export type Kind = "planned" | "preferred" | "locked" | "tentative" | "routine" | "fixed" | "shove" | "done" | "ghost"

export interface Skin {
  bg: string
  bd: string
  fg: string
  sub: string
  stripe: string
  op: number
  shadow: string
}

/** A block on the calendar as it is now: going on, selected, or drawn on the bare page rather than on a fill (a missed
 * one's outline, the stripes of one that runs by itself). */
export interface Marks {
  isCur?: boolean
  sel?: boolean
  bare?: boolean
}

const FLAT_KINDS: Kind[] = ["fixed", "routine", "shove", "ghost", "tentative", "done"]

export function skin(kind: Kind, col: string, look: Look, light: boolean, x: Marks = {}): Skin {
  const mix = (p: number) => `color-mix(in srgb, ${col} ${p}%, var(--color-bg))`
  const s = base(kind, col, mix)
  if (kind === "locked") s.bd = `1px solid ${col}`
  // Solid's words are for its fill, and it has no stripe: without the fill they were the page's own color on the page
  // (24 Dec, the audit), so a bare block is painted as with soft ones.
  if (!FLAT_KINDS.includes(kind) && look.blocks === "Solid" && !x.bare) {
    Object.assign(s, solid(col, light), { stripe: "transparent" })
  }
  if (light) {
    if (s.fg === col) s.fg = `color-mix(in srgb, ${col} 50%, var(--color-text))`
    if (s.sub === col) s.sub = "var(--color-neutral-400)"
  }
  const glow = look.glow === "More"
  if (x.isCur) s.shadow = glow ? `0 0 0 1px ${col}, 0 0 24px 2px ${mix(55)}` : `0 0 0 2px var(--color-bg), 0 0 0 3px ${col}`
  if (x.sel) {
    s.shadow = glow
      ? "0 0 0 2px var(--color-accent), 0 0 24px color-mix(in srgb, var(--color-accent) 45%, transparent)"
      : "0 0 0 2px var(--color-bg), 0 0 0 4px var(--color-accent)"
  }
  return s
}

const READS = 4.5 // to 1, as every word (UI-PRINCIPLES 4; readable.test.ts holds every paint to it)

/** A box filled with its paint, its title and time both in whichever of paper and ink reads on it; on paper a paint
 * neither reads on (Verdigris, Payne's Gray) is a little deeper (23 Dec, the audit: near-white on every paint was
 * 2.6:1 on meals' Ochre). The dark page's paints are all light enough for its own dark. */
export function solid(col: string, light: boolean): Pick<Skin, "bg" | "fg" | "sub"> {
  const words = (bg: string, ink: string) => ({ bg, fg: ink, sub: ink })
  const [, paper, ink] = PAPER.light
  if (!light || !col.startsWith("#") || contrast(paper, col) >= READS) return words(col, "var(--fr-ink)")
  if (contrast(ink, col) >= READS) return words(col, "var(--color-text)")
  const share = [92, 84, 76, 68].find((p) => contrast(paper, mixSrgb(col, ink, p)) >= READS) ?? 60
  return words(`color-mix(in srgb, ${col} ${share}%, var(--color-text))`, "var(--fr-ink)")
}

function base(kind: Kind, col: string, mix: (p: number) => string): Skin {
  const s = { op: 1, shadow: "none" }
  switch (kind) {
    case "fixed":
      return { ...s, bg: "color-mix(in srgb, var(--color-text) 7%, var(--color-bg))", bd: "0", fg: "var(--color-neutral-200)", sub: "var(--color-neutral-500)", stripe: "var(--color-neutral-600)" }
    case "routine":
      return { ...s, bg: "color-mix(in srgb, var(--color-text) 3%, transparent)", bd: "0", fg: "var(--color-neutral-400)", sub: "var(--color-neutral-500)", stripe: "transparent" }
    case "shove":
      return {
        ...s,
        // Striped, as time set aside: it reads as yours at a glance, not as one more event.
        bg: "repeating-linear-gradient(135deg, color-mix(in srgb, var(--color-accent) 16%, var(--color-surface)) 0 6px, color-mix(in srgb, var(--color-accent) 8%, var(--color-surface)) 6px 12px)",
        bd: "1px dashed color-mix(in srgb, var(--color-accent) 50%, transparent)",
        fg: "var(--color-accent-200)",
        sub: "var(--color-accent-300)",
        stripe: "var(--color-accent)",
      }
    case "ghost":
      return { ...s, bg: mix(8), bd: `1px dashed ${col}`, fg: col, sub: col, op: 0.85, stripe: "transparent" }
    case "tentative":
      return { ...s, bg: "transparent", bd: `1px dashed ${mix(60)}`, fg: "var(--color-neutral-300)", sub: "var(--color-neutral-500)", stripe: "transparent" }
    case "done":
      return { ...s, bg: mix(10), bd: "0", fg: "var(--color-neutral-400)", sub: "var(--color-neutral-500)", stripe: mix(40) }
    default:
      return { ...s, bg: mix(24), bd: "0", fg: "var(--color-text)", sub: "var(--color-neutral-300)", stripe: col }
  }
}
