// The guide leaving as the tour ends (23 Dec, the audit): all the way off the side however wide the window, in the time
// they say it can take; and with reduced motion, gone at once, as between the stops. The 3D is a stand-in here: only
// where they are is looked at.
import { afterEach, describe, expect, it, vi } from "vitest"
import { Guide } from "./Guide"

afterEach(() => vi.unstubAllGlobals())

const METERS = 1.72 / 165 // a CSS pixel, as Guide has it
const FRAME = 1000 / 60
interface Leaver {
  leave: (right?: boolean) => number
  at: () => number
  loop: (time: number) => void
  onGone: (() => void) | null
}

function guideAt(px: number, width: number, reduced = false) {
  vi.stubGlobal("requestAnimationFrame", () => 0)
  const placed = { set: () => {} }
  const guide: Leaver = Object.assign(Object.create(Guide.prototype), {
    width, reduced, meters: METERS, x: (px - width / 2) * METERS, goal: 0, v: 0, yaw: 0, weight: 0, change: 1, talk: 0, floor: 0, last: 0, started: performance.now(), glanceAt: 1e9, noteAt: 1e9,
    hopAt: null, spinAt: null, wobbleAt: null, hopNext: null, sign: null, after: null, aim: null, arrived: true, wasMoving: false, gesture: "stand", before: null,
    hero: { root: { position: placed, rotation: placed }, update: () => {}, react: () => {} }, signs: { emit: () => {}, update: () => {} }, composer: { render: () => {} },
  })
  let gone = false
  guide.onGone = () => (gone = true)
  /** Seconds until they say they're off the side, or null past `most`. */
  const away = (most: number) => {
    for (let frame = 1; (frame * FRAME) / 1000 <= most; frame++) {
      guide.loop(frame * FRAME)
      if (gone) return (frame * FRAME) / 1000
    }
    return null
  }
  return { guide, away }
}

describe("the tour's guide, leaving", () => {
  for (const width of [1100, 1440, 1920, 2560, 3440, 5120])
    it(`is off the side of a ${width}px window in the time it says, from the far end of it`, () => {
      const { guide, away } = guideAt(90, width)
      const most = guide.leave(true)
      expect(away(most)).not.toBeNull()
      expect(guide.at()).toBeGreaterThan(width)
      expect(most).toBeLessThan(width / 300 + 1) // and that's no long wait for one that never says
    })

  it("goes off the nearer side when it's only closed", () => {
    const { guide, away } = guideAt(90, 1440)
    expect(away(guide.leave())).not.toBeNull()
    expect(guide.at()).toBeLessThan(0)
  })

  it("with reduced motion is gone on the next frame, without a step", () => {
    const { guide, away } = guideAt(90, 1440, true)
    guide.leave(true)
    expect(guide.at()).toBeGreaterThan(1440)
    expect(away(0.02)).not.toBeNull()
  })
})
