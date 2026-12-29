// How Friday looks (Settings → Appearance): theme, ink, block style, glow, panel chrome, Now bar and heading face. Kept
// with your settings but for this window's own (SHARED below), and in localStorage to open with; applied as CSS variables
// on <html>.
//
// The look is personal's paper and ink (from UI/Sources/Design/Theme.swift): a cool desk with
// pages on it, color spent on content and never on chrome, one red kept for now and overdue. The accent is the ink
// the chrome is written in; the hue picker changes that ink. v22's options stay, adapted: glow is dark-only and off.

import { IN_THE_APP } from "@/api/wire"
import { keep } from "@/lib/windowKeeps"

export interface Look {
  theme: "Dark" | "Light" | "Match system"
  accentHue: number
  blocks: "Soft" | "Solid"
  glow: "Off" | "Today" | "More"
  headFont: "Serif" | "Archivo" | "Inter"
  headWeight: "Bold" | "Black"
  chrome: "Tonal" | "Shadow" | "Flat" | "Outline" | "Glass" // Glass: the iPhone's, iOS's own; there Flat and Outline are the others
  dockStyle: "Bar" | "Minimal"
  hours: "Waking" | "All day" // the day and week grid: wake to bedtime with sleep bands, or all 24 hours
  deadlines: "Chips" | "Lanes" // a day's dues as a red count in its header (plan/DueCount.tsx), or a row of them under the dates (plan/DueRow.tsx)
  todoRows: "Compact" | "Detailed" // the to-do list: personal's one-line rows, or two lines with progress bars
  showing: string[] // calendars with title-row buttons that you switched on; off until you do
  showFiltered: boolean // what the categories' filter matches (office hours), shown; off until you switch it on
}

export const DEFAULT_LOOK: Look = {
  theme: "Match system",
  accentHue: 255, // personal's fresh iron-gall navy
  blocks: "Soft",
  glow: "Off",
  headFont: "Serif",
  headWeight: "Bold",
  chrome: "Outline",
  dockStyle: "Bar",
  hours: "Waking",
  deadlines: "Chips",
  todoRows: "Compact",
  showing: [],
  showFiltered: false,
}

const KEY = "friday-look-v8"

/** The part of the look kept with your settings (`look`), so every window looks the same: each field's name there. The
 * rest (panels, glow, the Now bar, calendar buttons) is this window's own. A new iPhone starts out looking so, then has
 * a look of its own (29 Dec, the user: "the iphone visual customization should be seperate from the macs"), its glow and
 * panels with it (PHONES): what's drawn with them is the app, not this page. */
const SHARED = {
  theme: "theme",
  accentHue: "accent_hue",
  blocks: "blocks",
  headFont: "head_font",
  headWeight: "head_weight",
  hours: "hours",
  deadlines: "deadlines",
  todoRows: "todo_rows",
} as const satisfies Partial<Record<keyof Look, string>>
const PHONES = { ...SHARED, glow: "glow", chrome: "panels" } as const satisfies Partial<Record<keyof Look, string>>
type Fields<M extends Partial<Record<keyof Look, string>>> = { [K in keyof M & keyof Look as M[K] & string]: Look[K] }
export type SharedLook = Fields<typeof SHARED> & Partial<Fields<typeof PHONES>>
const kept = () => Object.entries(IN_THE_APP ? PHONES : SHARED) as [keyof Look, keyof SharedLook][]

/** The look Reset goes back to. */
export const defaultLook = (): Look => (IN_THE_APP ? { ...DEFAULT_LOOK, chrome: "Glass" } : DEFAULT_LOOK)

/** The look as your settings keep it. */
export function sharedOf(look: Look): SharedLook {
  return Object.fromEntries(kept().map(([mine, theirs]) => [theirs, look[mine]])) as SharedLook
}

/** Your settings' look over this window's: a computer's window keeps its own panels and glow. */
export function wearing(look: Look, shared: SharedLook): Look {
  const worn = Object.fromEntries(kept().map(([mine, theirs]) => [mine, shared[theirs] ?? look[mine]]))
  return { ...look, ...worn }
}

/** Whether this window kept a look of its own before (one to move into your settings when they have none). */
export function keptHere(): boolean {
  try {
    return localStorage.getItem(KEY) !== null
  } catch {
    return false
  }
}

// Paper and ink, light and dark (Theme.swift): desk, leaf, ink.
/** The grays, as a share of the text color over the page (3 Nov, the lecture's "low contrast text is hard to read"):
 * 500 and lighter are text, at least 4.5:1 on the page and on cards in light and dark; 600 is at least 3:1, for icons,
 * borders and stripes, never words; 700 and darker are lines and washes. theme/readable.test.ts holds this. */
export const NEUTRAL = { 100: 92, 200: 84, 300: 74, 400: 66, 500: 60, 600: 46, 700: 22, 800: 15, 900: 10 } as const

export const PAPER = { light: ["#eceee9", "#fbfbf8", "#1a1d1c"], dark: ["#0f1113", "#1a1d20", "#e8ebe7"] } as const
// The reserved red (now and overdue) and the gold mark (attention), per appearance.
export const NOW = { light: "#c7332a", dark: "#ee6a5e" } // the now line, bars and marks
// The red words are written in: a little darker on paper, or they were 3.7 to 1 on the page's own red washes ("2 things
// will be late"; 24 Dec, the user's answer). The iPhone app's are the same (Look.swift).
export const DUE = { light: "#a8281f", dark: NOW.dark }
const MARK = { light: "#b08423", dark: "#d8a94a" }
// The amber words are written in ("review first", a note that a rule bends): the mark itself is too pale on paper. As
// dark as it takes to be read on its own wash there too (24 Dec, the audit: 3.8 to 1 on the light page's tags).
export const WARN = { light: "#7a5810", dark: MARK.dark }

export const FACES = {
  serif: "ui-serif, 'New York', 'Source Serif 4', Georgia, serif",
  sans: "system-ui, -apple-system, 'SF Pro Text', 'Inter', 'Segoe UI', sans-serif",
  mono: "ui-monospace, 'SF Mono', Menlo, 'JetBrains Mono', monospace",
}

export function loadLook(): Look {
  try {
    return { ...defaultLook(), ...JSON.parse(localStorage.getItem(KEY) ?? "{}") }
  } catch {
    return defaultLook()
  }
}

export function saveLook(look: Look): void {
  keep(KEY, JSON.stringify(look))
}

export function isLight(look: Look): boolean {
  return look.theme === "Light" || (look.theme === "Match system" && matchMedia("(prefers-color-scheme: light)").matches)
}

/** OKLCH to sRGB hex, clipped. */
export function oklch(L: number, C: number, h: number): string {
  const a = C * Math.cos((h * Math.PI) / 180)
  const b = C * Math.sin((h * Math.PI) / 180)
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  const rgb = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
  const hex = (x: number) => {
    const c = Math.max(0, Math.min(1, x))
    const g = c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055
    return Math.round(g * 255)
      .toString(16)
      .padStart(2, "0")
  }
  return `#${rgb.map(hex).join("")}`
}

/** The ink of a hue: dark and quiet on paper, light on the dark page. */
export const accentHex = (hue: number, light: boolean) => (light ? oklch(0.34, 0.075, hue) : oklch(0.76, 0.075, hue))

/** An area's color from its hue ("n" is the neutral gray): a pigment, mid-tone so it reads on paper. */
export function areaHex(hue: number | "n", light: boolean): string {
  if (hue === "n") return light ? oklch(0.66, 0.015, 150) : oklch(0.68, 0.015, 150)
  return light ? oklch(0.64, 0.12, hue) : oklch(0.76, 0.1, hue)
}

/** A break's ink (breaks/): readable as text on the page and on cards, and washed for its band and days. */
export const BREAK = { light: "#2c6a61", dark: "#86c7bd" }

const set = (name: string, value: string) => document.documentElement.style.setProperty(name, value)

export function applyLook(look: Look): void {
  const light = isLight(look)
  const [bg, surface, text] = light ? PAPER.light : PAPER.dark
  const accent = accentHex(look.accentHue, light)
  set("--color-bg", bg)
  set("--color-surface", surface)
  set("--color-text", text)
  set("--color-accent", accent)
  for (const [n, p] of Object.entries(NEUTRAL)) set(`--color-neutral-${n}`, `color-mix(in oklch, ${text} ${p}%, ${bg})`)
  const ramp: Record<number, [string, number]> = {
    100: [text, 70], 200: [text, 50], 300: [text, 30], 400: [text, 14], 500: [accent, 0],
    600: [bg, 20], 700: [bg, 40], 800: [bg, 62], 900: [bg, 78],
  } // prettier-ignore
  for (const [n, [mix, p]] of Object.entries(ramp)) set(`--color-accent-${n}`, `color-mix(in oklch, ${mix} ${p}%, ${accent})`)
  set("--color-divider", `color-mix(in srgb, ${text} ${light ? 10 : 12}%, transparent)`)
  set("--fr-ink", light ? surface : bg) // text on a filled accent
  set("--fr-now", light ? NOW.light : NOW.dark)
  set("--fr-due", light ? DUE.light : DUE.dark) // words alone: a bar, a dot or a ring is --fr-now
  set("--fr-mark", light ? MARK.light : MARK.dark)
  set("--fr-warn", light ? WARN.light : WARN.dark)
  set("--fr-knob", light ? surface : bg)
  set("--fr-fresh", light ? "#1d3557" : "#8aaedc") // personal's iron-gall navy: short term
  set("--fr-aged", light ? "#7c4a32" : "#cc9270") // and its sepia: long term
  set("--fr-break", light ? BREAK.light : BREAK.dark) // a break's days (breaks/): a soft teal, never a status
  set("--fr-hairline", `color-mix(in srgb, ${text} 7%, transparent)`)
  set("--fr-rule", `color-mix(in srgb, ${text} 12%, transparent)`)
  const root = document.documentElement.style
  if (light) {
    set("--shadow-lg", "0 10px 28px rgba(26,29,28,0.12)")
    set("--shadow-sm", "0 1px 2px rgba(26,29,28,0.08)")
  } else {
    set("--shadow-lg", "0 14px 36px rgba(0,0,0,0.5)")
    set("--shadow-sm", "0 1px 2px rgba(0,0,0,0.4)")
  }
  document.body.style.background = bg
  root.background = bg
  root.colorScheme = light ? "light" : "dark"
  document.documentElement.dataset.theme = light ? "light" : "dark" // what `dark:` in a class goes by (index.css)
  set("--fr-backdrop", "var(--color-bg)")
  applyChrome(look, light)
  applyGlowAndType(look, light)
}

/** How a floating panel is drawn, and whether it's lighter than a card: in the dark, Tonal and Flat lift it off the page,
 * so its grays and its red are a little stronger there (friday.css, 24 Dec, the audit: notes on a block's card read
 * 3.8 to 1). */
export function panels(look: Look, light: boolean): { bg: string; shadow: string; lifted: boolean } {
  const outline: [string, string] = ["var(--color-surface)", "var(--shadow-lg), 0 0 0 1px color-mix(in srgb, var(--color-text) 10%, transparent)"]
  const chrome: Record<Look["chrome"], [string, string]> = {
    Outline: outline,
    Glass: outline, // the glass is the iPhone app's own; this page's lists are as they were
    Shadow: [
      "var(--color-surface)",
      light ? "0 10px 30px rgba(26,29,28,0.16), 0 2px 6px rgba(26,29,28,0.08)" : "0 14px 36px rgba(0,0,0,0.55), 0 2px 8px rgba(0,0,0,0.35)",
    ],
    Tonal: [
      light ? "var(--color-surface)" : "color-mix(in srgb, var(--color-text) 7%, var(--color-surface))",
      light ? "0 8px 24px rgba(26,29,28,0.10)" : "0 10px 28px rgba(0,0,0,0.38)",
    ],
    Flat: [light ? "color-mix(in srgb, var(--color-text) 4%, var(--color-surface))" : "color-mix(in srgb, var(--color-text) 10%, var(--color-surface))", "none"],
  }
  const worn = chrome[look.chrome] ? look.chrome : "Tonal"
  const [bg, shadow] = chrome[worn]
  return { bg, shadow, lifted: !light && (worn === "Tonal" || worn === "Flat") }
}

function applyChrome(look: Look, light: boolean): void {
  const { bg, shadow, lifted } = panels(look, light)
  set("--fr-float-bg", bg)
  set("--fr-float-sh", shadow)
  document.documentElement.dataset.panels = lifted ? "lifted" : "plain"
  set("--fr-chip-bg", `color-mix(in srgb, var(--color-text) ${look.chrome === "Outline" ? 6 : 8}%, transparent)`)
}

function applyGlowAndType(look: Look, light: boolean): void {
  const glows: Record<Look["glow"], string[]> = { Off: [], Today: ["--g-today"], More: ["--g-today", "--g-now", "--g-dock", "--g-accent"] }
  const glowing = glows[look.glow] ?? []
  for (const k of ["--g-now", "--g-today", "--g-dock", "--g-logo", "--g-accent"]) set(k, glowing.includes(k) && !light ? "1" : "0")
  // Three faces, one job each: serif headings (what you are looking at), sans for what people wrote, mono for what
  // Friday prints. Apple's own faces where the browser offers them, bundled ones elsewhere.
  const heads = { Serif: FACES.serif, Archivo: "'Archivo', sans-serif", Inter: "'Inter', sans-serif" }
  set("--fr-head", heads[look.headFont] ?? heads.Serif)
  set("--fr-body", FACES.sans)
  set("--fr-mono", FACES.mono)
  const serif = (look.headFont ?? "Serif") === "Serif"
  set("--fr-head-w", look.headWeight === "Bold" ? (serif ? "600" : "700") : serif ? "700" : look.headFont === "Archivo" ? "900" : "800")
  set("--fr-head-ls", serif ? "-0.005em" : look.headFont === "Archivo" ? "-0.045em" : "-0.03em")
}
