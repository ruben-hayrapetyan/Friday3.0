// @vitest-environment happy-dom
// Friday's theme is its own, whatever the computer's is (23 Dec, the audit: a light Friday on a computer set to dark
// showed a preview's warning in pale amber on near-white, as `dark:` in a class followed the computer).
import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, expect, it } from "vitest"
import type { Schemas } from "@/api/client"
import { ChangeList } from "@/components/ChangeList"
import { applyLook, DEFAULT_LOOK, isLight } from "./look"

const SRC = join(__dirname, "..")
afterEach(cleanup)

it("marks the page with the theme Friday wears, and changes it with the look", () => {
  for (const theme of ["Dark", "Light", "Dark"] as const) {
    const look = { ...DEFAULT_LOOK, theme }
    applyLook(look)
    expect(document.documentElement.dataset.theme).toBe(isLight(look) ? "light" : "dark")
    expect(document.documentElement.dataset.theme).toBe(document.documentElement.style.colorScheme)
  }
})

it("`dark:` in a class goes by that mark", () => {
  expect(readFileSync(join(SRC, "index.css"), "utf8")).toMatch(/@custom-variant dark \(&:where\(\[data-theme="dark"\], \[data-theme="dark"\] \*\)\);/)
})

it("a preview's warning wears Friday's own warning color", () => {
  const changes = { moved: [], placed: [], unplaced: [], notices: ["Two events overlap"] } as unknown as Schemas["ChangeOut"]
  render(<ChangeList changes={changes} today="2026-11-12" />)
  expect(screen.getByText("Two events overlap").getAttribute("style")).toContain("var(--fr-warn)")
})

it("no page picks a color of Tailwind's own, which knows nothing of the look", () => {
  const files = (readdirSync(SRC, { recursive: true }) as string[]).filter((f) => f.endsWith(".tsx") && !f.includes(".test."))
  const own = /\b(text|bg|border)-(amber|red|green|blue|yellow|orange|gray|zinc|slate|stone)-\d{2,3}\b/
  expect(files.filter((f) => own.test(readFileSync(join(SRC, f), "utf8")))).toEqual([])
})
