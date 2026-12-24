// @vitest-environment happy-dom
// How the calendar's boxes are painted and said (24 Dec, the audit): with Solid blocks, a task that runs by itself was
// the page's own color on the bare page and a missed one lost its outline; "Skip?" was near-white on yellow; a quarter
// hour in a previewed way, or being drafted, had its title cut to a sliver; and a screen reader heard a locked, a
// pinned and a finished block alike.
import { cleanup, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Block, Item } from "@/api/client"
import { PIGMENTS, UNMARKED } from "@/lib/pigments"
import type { Placed } from "@/lib/time"
import { given } from "@/test/given"
import { onePage } from "@/test/onePage"
import { contrast, mixSrgb } from "@/theme/contrast"
import { DEFAULT_LOOK, type Look, PAPER } from "@/theme/look"
import { BlockBox, DraftBox, FixedBox, GhostBox } from "./Pieces"

const DAY = "2026-12-22"
afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.restoreAllMocks()
})
const wear = (look: Partial<Look>) => localStorage.setItem("friday-look-v8", JSON.stringify({ ...DEFAULT_LOOK, ...look }))
const placed = <T,>(item: T, minutes: number) => ({ item, top: 0, height: minutes, column: 0, columns: 1 }) as unknown as Placed<T>
const block = (extra: Partial<Block> = {}) => ({ key: `T5@${DAY}T14:00`, item_id: 5, title: "Laundry", start: `${DAY}T14:00`, end: `${DAY}T15:00`, area: "Home", cost: {}, ...extra }) as Block
const draw = (b: Block, props: Partial<Parameters<typeof BlockBox>[0]> = {}) => {
  onePage(DAY, <BlockBox p={placed(b, 60)} isCur={false} selected={false} done={false} today={DAY} onOpen={() => {}} onGrab={() => {}} onResize={() => {}} {...props} />)
  return document.querySelector("[data-block-key]") as HTMLElement
}

describe("blocks drawn without a fill, whatever the block style", () => {
  const styleOf = (look: Partial<Look>, b: Block, missed = false) => {
    wear(look)
    const el = draw(b, missed ? { look: "missed" } : {})
    const [box, title, time] = [el, el.querySelector("[data-title-lines]"), el.querySelector(".tnum")].map(given)
    const spine = [...el.children].map(given).find((s) => s.width === 3)?.background
    cleanup()
    return { fill: String(box.background), edge: String(box.border), title: title.color ?? box.color, time: time.color, spine: String(spine) }
  }
  const looks = (["Light", "Dark"] as const).map((theme) => (["Soft", "Solid"] as const).map((blocks) => ({ theme, blocks }) as Partial<Look>))
  it("one that runs by itself has its stripes, edge and spine in its paint, and words that read on the page", () => {
    for (const [soft, solid] of looks.map((two) => two.map((look) => styleOf(look, block({ background: true } as Partial<Block>))))) {
      expect(solid).toEqual(soft)
      expect(solid.fill).toMatch(/^repeating-linear-gradient/)
      expect(solid.edge).toMatch(/^1px dashed/)
      for (const painted of [solid.fill, solid.edge, solid.spine]) expect(painted).not.toMatch(/in srgb, transparent|^transparent/)
      expect(solid.title).toBe("var(--color-text)")
      expect(solid.time).toMatch(/^var\(--color-neutral-[1-5]00\)$/) // a gray for words (theme/readable.test.ts)
    }
  })
  it("a missed one keeps its dashed outline", () => {
    for (const [soft, solid] of looks.map((two) => two.map((look) => styleOf(look, block(), true)))) {
      expect(solid).toEqual(soft)
      expect(solid.fill).toBe("transparent")
      expect(solid.edge).toMatch(/^1px dashed/)
      expect(solid.edge).not.toMatch(/in srgb, transparent/)
      expect(solid.title).toBe("var(--color-neutral-500)")
    }
  })
})

describe("a block's state, for a screen reader", () => {
  const heard = (extra: Partial<Block>, props: Partial<Parameters<typeof BlockBox>[0]> = {}) => {
    const el = draw(block({ title: "Essay", ...extra }), props)
    const words = [...el.querySelectorAll(".sr-only")].map((w) => w.textContent).join(" ")
    cleanup()
    return words
  }
  it("says locked, pinned or done, and nothing of a plain one", () => {
    expect(heard({ pinned: "locked" })).toBe("Locked")
    expect(heard({ pinned: "preferred" })).toBe("Pinned")
    expect(heard({}, { done: true })).toBe("Done")
    expect(heard({})).toBe("")
  })
  it("in a quarter hour too", () => {
    expect(heard({ pinned: "locked", end: `${DAY}T14:15` })).toBe("Locked")
  })
})

describe("the \"Skip?\" on an optional event", () => {
  const badge = (color: string | null) => {
    const event = { id: 20, title: "Gym", start: `${DAY}T14:00`, end: `${DAY}T15:00`, status: "todo", tags: [], gives_way_to: "Essay", color } as unknown as Item & { start: string; end: string }
    onePage(DAY, <FixedBox p={placed(event, 60)} onOpen={() => {}} />)
    const { color: words, background } = given(screen.getByText("Skip?"))
    cleanup()
    return { words: String(words), background: String(background) }
  }
  const [page, card, ink] = PAPER.light
  const hex = (css: string): string => {
    const theme: Record<string, string> = { "var(--color-bg)": page, "var(--fr-ink)": card, "var(--color-text)": ink }
    const mixed = /^color-mix\(in srgb, (#\w+) (\d+)%, var\(--color-text\)\)$/.exec(css)
    return theme[css] ?? (mixed ? `#${mixSrgb(mixed[1], ink, Number(mixed[2])).map((c) => Math.round(c * 255).toString(16).padStart(2, "0")).join("")}` : css)
  }
  it("reads in the light theme on every color an event can have, and with none", () => {
    wear({ theme: "Light" } as Partial<Look>)
    const faint = [...PIGMENTS.map((p) => p.id), null].flatMap((color) => {
      const { words, background } = badge(color)
      const reads = contrast(hex(words), hex(background))
      return reads < 4.5 ? [`${color ?? UNMARKED}: ${reads.toFixed(2)}`] : []
    })
    expect(faint).toEqual([])
  })
})

describe("a quarter hour drawn dashed", () => {
  const boxes = (minutes: number) => {
    const b = block({ title: "A long title for a very short time", end: `${DAY}T14:${minutes}` })
    onePage(
      DAY,
      <>
        <GhostBox p={placed(b, minutes)} />
        <DraftBox p={placed(b, minutes)} title={b.title} />
        <BlockBox p={placed({ ...b, title: "Drawn" }, minutes)} isCur={false} selected={false} done={false} today={DAY} onOpen={() => {}} onGrab={() => {}} onResize={() => {}} />
      </>,
    )
    const type = (el: HTMLElement) => ({ padding: el.style.padding, size: el.style.fontSize, line: el.style.lineHeight })
    const out = { dashed: screen.getAllByText(b.title).map((el) => ({ ...type(el), wrap: el.style.whiteSpace, cut: el.style.textOverflow })), block: type(document.querySelector("[data-block-key]") as HTMLElement) }
    cleanup()
    return out
  }
  it("has its words in one line, sized and placed as a block's of that length", () => {
    const { dashed, block } = boxes(15)
    for (const box of dashed) expect(box).toEqual({ ...block, wrap: "nowrap", cut: "ellipsis" })
  })
  it("an hour's as a block's of an hour, a draft's long title wrapping as before", () => {
    const { dashed, block } = boxes(59)
    for (const { padding, size, line } of dashed) expect({ padding, size, line }).toEqual(block)
    expect(dashed[1].wrap).toBe("")
  })
})
