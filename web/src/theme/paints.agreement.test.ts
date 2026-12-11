// The paints the iPhone app draws with are decided on the Mac by src/friday/core/paints.py, which copies these rules
// (hueOf, kindPaints): both are held to the same case, tests/phone/paints.json (11 Dec, the user: "why is it the case
// that in the app the oclors are not preserved from the actual friday to the app"). A change here fails this test until
// the Python and that file agree.
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"
import { areaHex } from "./look"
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
