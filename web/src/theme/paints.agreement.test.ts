// The paints the iPhone app draws with are decided on the Mac by src/friday/core/paints.py, which copies these rules
// (hueOf, kindPaints): both are held to the same case, tests/phone/paints.json (11 Dec, the user: "why is it the case
// that in the app the oclors are not preserved from the actual friday to the app"). A change here fails this test until
// the Python and that file agree.
import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"
import { areaHex, DUE, NOW } from "./look"
import { hueOf, kindPaints } from "./LookProvider"

type Case = { name: string; areas: [string, string | null][]; categories: (string | null)[]; calendar_colors: Record<string, string>; tags: Record<string, string | number>; kinds: Record<string, string> }
const shared = JSON.parse(readFileSync(join(__dirname, "..", "..", "..", "tests", "phone", "paints.json"), "utf8")) as { cases: Case[]; hex_hues: Record<string, number>; area_hexes: Record<string, [string, string]> }
const { cases, hex_hues: hexHues, area_hexes: areaHexes } = shared

describe("the paints the phone is sent", () => {
  for (const c of cases) {
    it(`are the web's own: ${c.name}`, () => {
      const tags = Object.fromEntries(c.areas.map(([name, color], i) => [name, hueOf(color, i)]))
      const taken = new Set([...c.categories, ...Object.values(c.calendar_colors)].filter((p): p is string => !!p))
      expect(tags).toEqual(c.tags)
      expect(kindPaints(taken)).toEqual(c.kinds)
    })
  }
  it("read a hex color's hue as the web does: dark channels, pinks by 360, one rounded up to 360", () => {
    expect(Object.fromEntries(Object.keys(hexHues).map((hex) => [hex, hueOf(hex, 0)]))).toEqual(hexHues)
  })
  it("mix a hue's color, and the neutral gray's, as the iPhone app must (its Shade.oklch reads this too)", () => {
    const mixed = Object.fromEntries(Object.keys(areaHexes).map((k) => [k, [areaHex(k === "n" ? "n" : Number(k), true), areaHex(k === "n" ? "n" : Number(k), false)]]))
    expect(mixed).toEqual(areaHexes)
  })
})

// 24 Dec, the user's answer: red words are a little darker on the light page, on the phone as on the Mac's
describe("the phone's reds", () => {
  const PHONE = join(__dirname, "..", "..", "..", "iPhone")
  const swift = (readdirSync(PHONE, { recursive: true }) as string[]).filter((f) => /^(Sources|Glances)\/.*\.swift$/.test(f)).map((f) => [f, readFileSync(join(PHONE, f), "utf8")] as const)
  const look = swift.find(([f]) => f === "Sources/Look.swift")?.[1] ?? ""
  const paper = (name: string) => /paper\(0x([0-9a-f]{6}), 0x([0-9a-f]{6})\)/.exec(look.split(`static let ${name} = `)[1] ?? "")?.slice(1).map((hex) => `#${hex}`)
  it("are the web's: one for words, one for the now line and marks", () => {
    expect(paper("due")).toEqual([DUE.light, DUE.dark])
    expect(paper("now")).toEqual([NOW.light, NOW.dark])
  })
  it("its words wear the words' red, its marks the marks'", () => {
    const lines = swift.flatMap(([f, text]) => text.split("\n").map((line, i, all) => ({ at: `${f}:${i + 1}`, line, before: all[i - 1] ?? "" })))
    const words = lines.filter(({ line, before }) => /(?:foregroundStyle|foregroundColor)\([^)]*Look\.now|color: [^)]*Look\.now/.test(line) && !/^\s*Image\(/.test(before))
    expect(words.map((w) => w.at)).toEqual([])
    const marks = lines.filter(({ line }) => /(?:fill|stroke|background)\([^)]*Look\.due/.test(line))
    expect(marks.map((m) => m.at)).toEqual([])
    expect(lines.filter(({ line }) => line.includes("Look.due")).length).toBeGreaterThanOrEqual(8)
  })
})
