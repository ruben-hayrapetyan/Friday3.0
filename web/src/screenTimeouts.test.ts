// A screen test's own time limit is longer than any wait inside it (8 Dec, found in the gate: "says why a step has no
// time" waited up to 30 seconds for the replan inside a test that had 30 seconds in all, so on a busy debian it was
// stopped before its wait could end, twice). A wait as long as the test holding it can never be waited out; five tests
// had one. Each `it(…)` in a *.screen.test.tsx: the longest `timeout:` in it is under the test's limit (its own, given
// after the body, or vite.config.ts's testTimeout).
import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it } from "vitest"

const ROOT = join(__dirname)
const DEFAULT = Number(/testTimeout: ([0-9_]+)/.exec(readFileSync(join(ROOT, "..", "vite.config.ts"), "utf8"))![1].replace(/_/g, ""))
const files = (readdirSync(ROOT, { recursive: true }) as string[]).filter((f) => f.endsWith(".screen.test.tsx"))
const number = (s: string) => Number(s.replace(/_/g, ""))

/** Each test in a file: its name, its limit and its longest wait. */
export function waitsIn(source: string, fallback = DEFAULT): { name: string; limit: number; longest: number }[] {
  const out = []
  const test = /^(\s*)it\((["`])(.+?)\2, async \(\) => \{\n([\s\S]*?)^\1\}(?:, ([0-9_]+))?\)/gm
  for (const m of source.matchAll(test)) {
    const waits = [...m[4].matchAll(/timeout: ([0-9_]+)/g)].map((w) => number(w[1]))
    out.push({ name: m[3], limit: m[5] ? number(m[5]) : fallback, longest: Math.max(0, ...waits) })
  }
  return out
}

describe("screen tests' time limits", () => {
  it("reads a test's own limit, the default, and its longest wait", () => {
    const own = `  it("a", async () => {\n    await waitFor(() => 1, { timeout: 75_000 })\n  }, 90_000)\n`
    const plain = `  it("b", async () => {\n    await waitFor(() => 1, { timeout: 30_000, interval: 500 })\n  })\n`
    expect(waitsIn(own + plain, 30_000)).toEqual([{ name: "a", limit: 90_000, longest: 75_000 }, { name: "b", limit: 30_000, longest: 30_000 }])
  })

  it("never has a wait as long as the test holding it", () => {
    expect(files.length).toBeGreaterThan(20)
    const found = files.flatMap((f) =>
      waitsIn(readFileSync(join(ROOT, f), "utf8")).filter((t) => t.longest >= t.limit).map((t) => `${f}: ${t.name} (${t.longest} of ${t.limit})`),
    )
    expect(found).toEqual([])
  })
})
