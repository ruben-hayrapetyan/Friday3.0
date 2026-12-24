// Readable text (3 Nov, measured against the CS 2112 UI lecture: "low contrast text is hard to read"; the grays for
// secondary words were 2.7:1 and 2.1:1 on the page, and text went down to 9px). Words are at least 11px; the grays
// they're written in are at least 4.5:1, on the page and on cards, in light and dark and in Setup.
import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"
import { contrast, mix, rgb } from "./contrast"
import { PIGMENTS, UNMARKED, WORK_PIGMENTS } from "@/lib/pigments"
import { accentHex, areaHex, DEFAULT_LOOK, DUE, type Look, NEUTRAL, NOW, PAPER, panels, WARN } from "./look"
import { AUTO_HUES } from "./LookProvider"
import { type Kind, skin } from "./skin"

// Read from disk: vitest hands CSS imports over empty.
const ROOT = join(__dirname, "..")
const sources = Object.fromEntries(
  (readdirSync(ROOT, { recursive: true }) as string[])
    .filter((f) => /\.(ts|tsx|css)$/.test(f) && !/\.test\./.test(f) && !f.endsWith("schema.ts"))
    .map((f) => [`../${f}`, readFileSync(join(ROOT, f), "utf8")]),
)
const SETUP = { bg: "#1b1a2b", text: "#f2ead8" } // dialogs/setup.css: Setup's own night palette
const LOOKS = { light: PAPER.light, dark: PAPER.dark, setup: [SETUP.bg, SETUP.bg, SETUP.text] } as const

describe("the contrast maths (glass box)", () => {
  it("black on white is 21, a color on itself is 1", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 5)
    expect(contrast("#777777", "#777777")).toBeCloseTo(1, 5)
  })
  it("is the same either way round", () => {
    expect(contrast("#336699", "#eeeeee")).toBeCloseTo(contrast("#eeeeee", "#336699"), 10)
  })
  it("matches WCAG's own worked value for #767676 on white (4.54)", () => {
    expect(contrast("#767676", "#ffffff")).toBeCloseTo(4.54, 2)
  })
  it("a mix's ends are its colors", () => {
    expect(mix("#e8ebe7", "#0f1113", 100).map((c) => Math.round(c * 255))).toEqual(rgb("#e8ebe7").map((c) => Math.round(c * 255)))
    expect(mix("#e8ebe7", "#0f1113", 0).map((c) => Math.round(c * 255))).toEqual(rgb("#0f1113").map((c) => Math.round(c * 255)))
  })
  it("more text in the mix is never less readable", () => {
    for (const [bg, , text] of Object.values(LOOKS)) {
      let last = 0
      for (let p = 0; p <= 100; p += 5) {
        const now = contrast(mix(text, bg, p), bg)
        expect(now).toBeGreaterThanOrEqual(last - 1e-9)
        last = now
      }
    }
  })
})

describe("the grays (black box)", () => {
  for (const [look, [page, card, text]] of Object.entries(LOOKS)) {
    it(`${look}: every gray for words is at least 4.5:1 on the page and on cards`, () => {
      for (const shade of [100, 200, 300, 400, 500] as const) {
        const gray = mix(text, page, NEUTRAL[shade])
        expect(contrast(gray, page), `${shade} on the page`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(gray, card), `${shade} on a card`).toBeGreaterThanOrEqual(4.5)
      }
    })
    it(`${look}: 600, for icons and borders, is at least 3:1`, () => {
      expect(contrast(mix(text, page, NEUTRAL[600]), page)).toBeGreaterThanOrEqual(3)
      expect(contrast(mix(text, page, NEUTRAL[600]), card)).toBeGreaterThanOrEqual(3)
    })
  }
  it("the grays still step down, so there's a hierarchy", () => {
    const shares = [100, 200, 300, 400, 500, 600, 700, 800, 900].map((n) => NEUTRAL[n as keyof typeof NEUTRAL])
    expect(shares).toEqual([...shares].sort((a, b) => b - a))
  })
  it("Setup's own grays are the app's", () => {
    const css = sources["../dialogs/setup.css"]
    for (const shade of [200, 300, 400, 500, 600] as const) {
      expect(css).toContain(`--color-neutral-${shade}: color-mix(in oklch, ${SETUP.text} ${NEUTRAL[shade]}%, ${SETUP.bg});`)
    }
  })
  it("so are the walk's own words, on its page and its cards", () => {
    // 24 Dec, the audit: "or choose above", a bar's ends and the step's place were 3.8:1 on a box
    const css = sources["../dialogs/setup.css"]
    const paint = (name: string) => css.match(new RegExp(`--wk-${name}: (#[0-9a-f]{6});`))![1]
    // the lightest (ink-3) is what a pressed or hovered box turns, never under the faint words
    for (const [words, under] of [["muted", "ink"], ["muted", "ink-2"], ["muted", "ink-3"], ["faint", "ink"], ["faint", "ink-2"]]) expect(contrast(paint(words), paint(under)), `${words} on ${under}`).toBeGreaterThanOrEqual(4.5)
  })
})

describe("every screen (the whole app's source)", () => {
  const lines = Object.entries(sources).flatMap(([path, text]) => text.split("\n").map((line, i) => ({ at: `${path}:${i + 1}`, line })))
  it("reads every file", () => {
    expect(Object.keys(sources)).toContain("../plan/Pieces.tsx")
    expect(Object.keys(sources).length).toBeGreaterThan(100)
  })
  it("no text is under 11px", () => {
    const small = lines.filter(({ line }) => {
      // the shorthand's size too (23 Dec, the audit: a heading in Setup at `font: 600 10.5px`)
      const sizes = [...line.matchAll(/fontSize: ?([\d.]+)\b|font-size: ?([\d.]+)px|\bfont: ?["`]?[^;"`]*?([\d.]+)px/g)].map((m) => Number(m[1] ?? m[2] ?? m[3]))
      return sizes.some((s) => s < 11)
    })
    expect(small.map((s) => s.at)).toEqual([])
  })
  it("no words are in the grays for icons and lines", () => {
    // `color:` (not background or border) in 600 or darker, other than on an icon
    const faint = lines.filter(({ line }) => /[^-]color: ?"var\(--color-neutral-[6-9]00\)"/.test(line) && !/<Icon|ph ph-/.test(line))
    expect(faint.map((f) => f.at)).toEqual([])
  })
})

// 23 Dec, the audit: a block's time was its own paint on a wash of that paint (2.8:1 on Ultramarine in the dark), and
// Solid blocks on paper had near-white words on mid-tone paint (2.6:1 on meals' Ochre).
type Rgb = [number, number, number]
type Painted = { color: Rgb; alpha: number }

/** A color as skin.ts writes it, worked out as the browser would: a hex, a theme color, or one mixed in sRGB. */
function painted(css: string, light: boolean): Painted {
  const [page, card, text] = light ? PAPER.light : PAPER.dark
  if (css === "transparent") return { color: [0, 0, 0], alpha: 0 }
  if (css.startsWith("#")) return { color: rgb(css), alpha: 1 }
  const named = /^var\(--([\w-]+)\)$/.exec(css)?.[1]
  if (named) {
    const gray = /^color-neutral-(\d+)$/.exec(named)?.[1]
    if (gray) return { color: mix(text, page, NEUTRAL[Number(gray) as keyof typeof NEUTRAL]) as Rgb, alpha: 1 }
    const theme: Record<string, string> = { "color-bg": page, "color-surface": card, "color-text": text, "fr-ink": light ? card : page, "color-accent": accentHex(255, light) }
    return { color: rgb(theme[named]), alpha: 1 }
  }
  const mixed = /^color-mix\(in srgb, (.+) (\d+)%, (.+)\)$/.exec(css)
  if (!mixed) throw new Error(`can't read the color ${css}`)
  const [a, b, share] = [painted(mixed[1], light), painted(mixed[3], light), Number(mixed[2]) / 100]
  const alpha = a.alpha * share + b.alpha * (1 - share)
  return { color: a.color.map((x, i) => (x * a.alpha * share + b.color[i] * b.alpha * (1 - share)) / (alpha || 1)) as Rgb, alpha }
}
const over = (top: Painted, under: Rgb) => top.color.map((x, i) => x * top.alpha + under[i] * (1 - top.alpha)) as Rgb

describe("words on a block", () => {
  const paints = (light: boolean): [string, string][] => [
    ...[...PIGMENTS, ...WORK_PIGMENTS].map((p): [string, string] => [p.name, light ? p.light : p.dark]),
    ...[...AUTO_HUES, ...Array.from({ length: 24 }, (_, i) => i * 15)].map((h): [string, string] => [`hue ${h}`, areaHex(h, light)]),
    ["a tag's gray", areaHex("n", light)],
    ["the unmarked slate", UNMARKED],
    ["Friday's ink", "var(--color-accent)"],
  ]
  for (const light of [true, false])
    for (const blocks of ["Soft", "Solid"] as const)
      it(`${light ? "light" : "dark"}, ${blocks}: the title and the time are at least 4.5:1 in every paint`, () => {
        const page = rgb((light ? PAPER.light : PAPER.dark)[0])
        const faint = paints(light).flatMap(([name, col]) =>
          (["planned", "preferred", "locked"] as Kind[]).flatMap((kind) => {
            const s = skin(kind, col, { ...DEFAULT_LOOK, blocks }, light)
            const bg = over(painted(s.bg, light), page)
            return [["title", s.fg], ["time", s.sub]].flatMap(([what, ink]) => {
              const reads = contrast(over(painted(ink, light), bg), bg)
              return reads < 4.5 ? [`${name}, ${kind}: ${what} ${reads.toFixed(2)}`] : []
            })
          }),
        )
        expect(faint).toEqual([])
      })
  it("the preview in Appearance is painted by the same rules, with no copy of them", () => {
    expect(sources["../settings/Appearance.tsx"]).not.toMatch(/--fr-ink|color-mix\(in srgb, \$\{col\}/)
  })
})

describe("red words on a red wash, on a card (a day's deadlines, a due or late tag)", () => {
  // 23 Dec, the audit: 4.2:1 on paper, 3.6 open
  const css = sources["../theme/friday.css"]
  const rule = (selector: string) => css.slice(css.indexOf(`\n${selector}`)).split("}")[0]
  const washes = { "a day's count": rule(".fr-due-count {"), "the count, open": rule(".fr-due-count:hover,"), "a due tag": rule(".fr-tag.due {") }
  for (const [name, text] of Object.entries(washes))
    it(`${name} is at least 4.5:1 in light and dark`, () => {
      const share = Number(/background: color-mix\(in srgb, var\(--fr-now\) (\d+)%/.exec(text)?.[1])
      expect(share).toBeGreaterThan(0)
      for (const light of [true, false]) {
        const [red, card] = [rgb(light ? NOW.light : NOW.dark), rgb((light ? PAPER.light : PAPER.dark)[1])]
        expect(contrast(rgb(light ? DUE.light : DUE.dark), over({ color: red, alpha: share / 100 }, card))).toBeGreaterThanOrEqual(4.5)
      }
    })
  it("work that will be late wears that tag, not a wash of its own", () => {
    const late = sources["../todo/TodoPage.tsx"].split("function LateTag")[1].split("\n}")[0]
    expect(late).toContain("fr-tag due")
    expect(late).not.toContain("--fr-now")
  })
})

// 24 Dec, the user's answer: the light page's red words were the now line's red, under 4.5:1 on the page's red washes (3.7
// on the header's "2 things will be late"). Words are a little darker; the now line, bars and marks keep their red.
describe("red words, and red marks", () => {
  const lines = Object.entries(sources).filter(([path]) => !path.endsWith("setup.css")).flatMap(([path, text]) => text.split("\n").map((line, i) => ({ at: `${path}:${i + 1}`, line })))
  it("the light page's words are darker, its marks and the dark as they were", () => {
    expect([DUE, NOW]).toEqual([{ light: "#a8281f", dark: "#ee6a5e" }, { light: "#c7332a", dark: "#ee6a5e" }])
  })
  it("words are at least 4.5:1 on every red wash, on the page and on a card", () => {
    const washes = Object.entries(sources).flatMap(([path, text]) => [...text.matchAll(/color-mix\(in srgb, var\(--fr-now\) (\d+)%, (?:transparent|var\(--color-(?:bg|surface)\))/g)].map((m) => ({ path, share: Number(m[1]) })))
    const under = washes.filter((w) => w.share < 20) // more than that is a line, never under words
    expect(under.map((w) => w.path)).toEqual(expect.arrayContaining(["../theme/friday.css", "../plan/PlanPage.tsx", "../projects/Timeline.tsx"]))
    const faint = [{ path: "no wash", share: 0 }, ...under].flatMap((w) =>
      (["light", "dark"] as const).flatMap((look) =>
        PAPER[look].slice(0, 2).flatMap((page) => {
          const reads = contrast(rgb(DUE[look]), over({ color: rgb(NOW[look]) as Rgb, alpha: w.share / 100 }, rgb(page) as Rgb))
          return reads < 4.5 ? [`${w.path} ${w.share}% on ${page}: ${reads.toFixed(2)}`] : []
        }),
      ),
    )
    expect(faint).toEqual([])
  })
  it("no mark is in the words' red: a bar, a dot, a ring, a line", () => {
    const marks = lines.filter(({ line }) => /(?:background(?:-color)?|boxShadow|box-shadow|outline|border\w*|border-[\w-]+|textDecorationColor|fill|stroke): ?[^;,}]*?--fr-due(?![\w-])/.test(line) || /(?:0 0 0 1px|inset [\w ]+) var\(--fr-due\)/.test(line) || /<Icon\b[^>]*--fr-due(?![\w-])/.test(line))
    expect(marks.map((m) => m.at)).toEqual([])
  })
  it("no words are in the marks' red", () => {
    const words = lines.filter(({ line }) => /(?:^|[^-\w])(?:color|ink): ?[^;,}]*?--fr-now\b/.test(line.replace(/<Icon\b[^>]*>/g, "")) || /const color = [^;]*--fr-now/.test(line))
    expect(words.map((w) => w.at)).toEqual([])
  })
})

// 24 Dec, the audit: "review first" and the amber notes were 3.8:1 on the light page, under the 4.5 every word keeps
describe("amber words on an amber wash, on the page and on a card", () => {
  const washes = Object.entries(sources).flatMap(([path, text]) =>
    [...text.matchAll(/color-mix\(in (?:srgb|oklab), var\(--fr-(mark|warn)\) (\d+)%/g)].map((m) => ({ path, paint: m[1], share: Number(m[2]) })),
  )
  const under = washes.filter((w) => w.share < 25) // more than that is a line or a fill, never under words
  it("finds them", () => {
    expect(under.length).toBeGreaterThanOrEqual(8)
    expect(under.map((w) => w.path)).toEqual(expect.arrayContaining(["../theme/friday.css", "../plan/PlanPage.tsx", "../todo/TodoPage.tsx"]))
  })
  for (const light of [true, false])
    it(`${light ? "light" : "dark"}: at least 4.5:1, and with no wash`, () => {
      const [page, card] = light ? PAPER.light : PAPER.dark
      const warn = rgb(light ? WARN.light : WARN.dark)
      const mark = rgb(light ? "#b08423" : "#d8a94a")
      const faint = [{ path: "no wash", paint: "mark", share: 0 }, ...under].flatMap((w) =>
        [page, card].flatMap((under) => {
          const reads = contrast(warn, over({ color: w.paint === "warn" ? warn : mark, alpha: w.share / 100 }, rgb(under)))
          return reads < 4.5 ? [`${w.path} ${w.share}% on ${under}: ${reads.toFixed(2)}`] : []
        }),
      )
      expect(faint).toEqual([])
    })
})

// 24 Dec, the audit: in the dark, on panels lifted off the page (Tonal, Flat), the notes on a block's card were 4.1:1
// and 3.8:1, and late in red 4.2:1: the grays were worked out for the page and cards alone
describe("words on a floating panel, whichever way it's drawn", () => {
  const css = sources["../theme/friday.css"]
  const lifted = css.slice(css.indexOf('\n[data-panels="lifted"] .fr-float')).split("}")[0]
  const share = (name: string) => Number(new RegExp(`--${name}: color-mix\\(in \\w+, var\\(--(?:color-text|fr-now)\\) (\\d+)%`).exec(lifted)?.[1])
  for (const light of [true, false])
    for (const chrome of ["Outline", "Shadow", "Tonal", "Flat"] as Look["chrome"][])
      it(`${light ? "light" : "dark"}, ${chrome}: grays at least 4.5:1 (600, for icons, 3:1), and red`, () => {
        const [page, , text] = light ? PAPER.light : PAPER.dark
        const p = panels({ ...DEFAULT_LOOK, chrome }, light)
        const panel = painted(p.bg, light).color
        const gray = (n: keyof typeof NEUTRAL) => mix(text, page, p.lifted && n >= 400 && n <= 600 ? share(`color-neutral-${n}`) : NEUTRAL[n]) as Rgb
        for (const n of [100, 200, 300, 400, 500] as const) expect(contrast(gray(n), panel), `${n}`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(gray(600), panel)).toBeGreaterThanOrEqual(3)
        expect([100, 200, 300, 400, 500, 600].map((n) => contrast(gray(n as keyof typeof NEUTRAL), panel))).toEqual([100, 200, 300, 400, 500, 600].map((n) => contrast(gray(n as keyof typeof NEUTRAL), panel)).sort((a, b) => b - a))
        const red = rgb(light ? NOW.light : NOW.dark) as Rgb
        const words = p.lifted ? over({ color: red, alpha: share("fr-due") / 100 }, rgb(text) as Rgb) : (rgb(light ? DUE.light : DUE.dark) as Rgb)
        expect(contrast(words, panel), "red").toBeGreaterThanOrEqual(4.5)
        if (p.lifted) expect(contrast(words, over({ color: red, alpha: 0.08 }, panel)), "a due tag").toBeGreaterThanOrEqual(4.5)
        expect(contrast(rgb(light ? WARN.light : WARN.dark), panel), "amber").toBeGreaterThanOrEqual(4.5)
      })
  it("only where the panel is lighter than a card, so the others look as they did", () => {
    const way = (chrome: Look["chrome"], light: boolean) => panels({ ...DEFAULT_LOOK, chrome }, light).lifted
    expect([way("Tonal", false), way("Flat", false)]).toEqual([true, true])
    expect([way("Outline", false), way("Shadow", false), way("Tonal", true), way("Flat", true)]).toEqual([false, false, false, false])
  })
})

describe("before the page is drawn", () => {
  // 23 Dec, the audit: on paper the page opened dark blue for a moment
  it("the look is put on first, then the page", () => {
    const main = sources["../main.tsx"]
    expect(main).toContain("applyLook(loadLook())")
    expect(main.indexOf("applyLook(loadLook())")).toBeLessThan(main.indexOf("createRoot(document"))
  })
  it("the stylesheet's own page is paper on a light system, in the look's colors", () => {
    const light = /@media \(prefers-color-scheme: light\) \{\s*:root \{([^}]*)\}/.exec(sources["../theme/nocturne.css"])?.[1] ?? ""
    for (const [name, value] of [["bg", PAPER.light[0]], ["surface", PAPER.light[1]], ["text", PAPER.light[2]]]) expect(light).toContain(`--color-${name}: ${value};`)
  })
})
