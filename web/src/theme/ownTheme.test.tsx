// @vitest-environment happy-dom
// Friday's theme is its own, whatever the computer's is (23 Dec, the audit: a light Friday on a computer set to dark
// showed a preview's warning in pale amber on near-white, as `dark:` in a class followed the computer).
import { readdirSync, readFileSync } from "node:fs"
import { join } from "node:path"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Schemas } from "@/api/client"
import { ChangeList } from "@/components/ChangeList"
import { applyLook, DEFAULT_LOOK, isLight, loadLook } from "./look"

const SRC = join(__dirname, "..")
afterEach(() => (cleanup(), localStorage.clear(), vi.restoreAllMocks(), vi.unstubAllGlobals()))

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

// 24 Dec, the audit: the stylesheet knows only the computer's colors, so Friday set to Light on a dark computer opened
// dark for a moment, every time, until the page's own script had come
describe("the page before its script has come", () => {
  const html = readFileSync(join(SRC, "..", "index.html"), "utf8")
  const early = /<script>([\s\S]*?)<\/script>/.exec(html.split("</head>")[0])?.[1]
  const root = document.documentElement
  const worn = () => ({
    theme: root.dataset.theme,
    scheme: root.style.colorScheme,
    ...Object.fromEntries(["bg", "surface", "text"].map((name) => [name, root.style.getPropertyValue(`--color-${name}`)])),
  })
  const bare = () => (root.removeAttribute("style"), delete root.dataset.theme)
  const computer = (light: boolean) => vi.stubGlobal("matchMedia", (asked: string) => ({ matches: asked.includes("light") === light, addEventListener: () => {} }))

  it("wears the look kept here from the first moment, exactly as the script puts it on", () => {
    expect(early, "a plain script in index.html's head").toBeTruthy()
    for (const light of [true, false])
      for (const kept of [null, "{}", '{"theme":"Light"}', '{"theme":"Dark"}', '{"theme":"Match system","accentHue":90}', "null", "not json"]) {
        computer(light)
        localStorage.clear()
        if (kept !== null) localStorage.setItem("friday-look-v8", kept)
        bare()
        new Function(early as string)()
        const first = worn()
        bare()
        applyLook(loadLook())
        expect(first, `${kept} on a ${light ? "light" : "dark"} computer`).toEqual(worn())
      }
  })

  it("opens all the same where nothing can be kept (a private window)", () => {
    computer(false)
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("denied") }, clear: () => {} })
    bare()
    new Function(early as string)()
    expect(worn().theme).toBe("dark")
  })
})
