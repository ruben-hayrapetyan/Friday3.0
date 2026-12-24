// @vitest-environment happy-dom
// The walk itself, stepped a frame at a time with nothing drawn (24 Dec, the audit): pressing on quickly, or changing
// your mind while they're on their way, never makes the picture jump, and indoors it doesn't snow.
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest"

vi.mock("three", async (real) => {
  /** The renderer, drawing nothing: there's no WebGL here. */
  class WebGLRenderer {
    domElement: unknown
    shadowMap = {}
    info = {}
    capabilities = {}
    constructor(options: { canvas: unknown }) {
      this.domElement = options.canvas
    }
    getPixelRatio = () => 1
    getSize = (v: { set: (x: number, y: number) => unknown }) => v.set(100, 100)
  }
  for (const name of ["setPixelRatio", "setSize", "setClearColor", "compile", "dispose", "forceContextLoss", "setRenderTarget", "render", "clear"]) (WebGLRenderer.prototype as unknown as Record<string, unknown>)[name] = () => {}
  class PMREMGenerator {
    fromScene = () => ({ texture: null, dispose: () => {} })
    dispose = () => {}
  }
  return { ...(await real<object>()), WebGLRenderer, PMREMGenerator }
})

const ANSWERS = { wake: "07:30", bedtime: "23:30", weekend_wake: "09:00", weekend_bedtime: "00:30", normal_hours: 6, most_hours: 9, focus_hours: 1.5, evening_free: 2, evening_from: "19:00", weekend_free: 4, finish_early_days: 1, brief: true, calendars: [], school: true }
type Answers = typeof ANSWERS
interface Room {
  min: { x: number; y: number }
  max: { x: number; y: number }
}
interface Inside {
  options: { still: boolean }
  composer: { render: () => void }
  loop: (time: number) => void
  go: (step: string, a: Answers, back?: boolean) => void
  update: (a: Answers) => void
  resize: (w: number, h: number) => void
  dispose: () => void
  iris: number
  minutes: number
  trip: unknown
  script: { bed: { duvet: { fold: number } } } | null
  act: { site: { room: Room | null; group: { traverse: (each: (o: Note) => void) => void } }; bed?: { duvet: { fold: number }; closed: number; waist: number } }
  sites: Map<string, Inside["act"]["site"]>
  snow: { points: { position: { x: number; y: number; z: number }; geometry: { attributes: { position: { array: Float32Array } } } } }
}
interface Note {
  userData: { live?: boolean }
  position: { x: number; y: number; z: number }
}

const FRAME = 1 / 30
let w: Inside
let time = 0

beforeAll(async () => {
  const nothing = new Proxy({}, { get: (_, key) => (key === "createImageData" ? (x: number, y: number) => ({ data: new Uint8ClampedArray(x * y * 4) }) : key === "measureText" ? () => ({ width: 10 }) : () => {}), set: () => true })
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(nothing as never)
  vi.stubGlobal("requestAnimationFrame", () => 0)
  vi.stubGlobal("cancelAnimationFrame", () => {})
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2027-01-15T12:00:00") }) // winter: it snows (walk/season.ts reads the date once)
  const { World } = await import("./World")
  w = new World(document.createElement("canvas"), { still: false }) as unknown as Inside
  w.composer.render = () => {}
  w.resize(1080, 675)
  time = performance.now()
}, 60_000)
afterAll(() => (w.dispose(), vi.useRealTimers(), vi.unstubAllGlobals(), vi.restoreAllMocks()))

/** `seconds` go by, a frame at a time. */
function step(seconds: number, each: () => void = () => {}): void {
  for (let i = 0; i < Math.round(seconds * 30); i++) {
    time += FRAME * 1000
    w.loop(time)
    each()
  }
}
/** There, and doing what they came for. */
function settle(at: string, a: Answers = ANSWERS): void {
  w.options.still = true
  press(at, a)
  step(2)
  w.options.still = false
  step(1)
}
/** As Setup does when you go to a question. */
function press(at: string, a: Answers = ANSWERS, back = false): void {
  w.go(at, a, back)
  w.update(a)
}
/** The most `what` changes in one frame, over `seconds`. */
function most(what: () => number, seconds: number, after: () => void = () => {}): number {
  let was = what()
  let found = 0
  after()
  step(seconds, () => {
    const now = what()
    found = Math.max(found, Math.abs(now - was))
    was = now
  })
  return found
}
const round = (minutes: number) => ((minutes % 1440) + 1440) % 1440

describe("Next stop pressed again before they're there", () => {
  it.each([0.4, 0.6, 0.8, 1, 1.2, 1.4, 2])("every %ss, the circle carries on closing from where it is", (gap) => {
    settle("deadline")
    for (const at of ["evening", "bed", "weekend", "brief", "ai"]) {
      const biggest = most(() => w.iris, gap, () => press(at))
      expect(biggest, `on to ${at}`).toBeLessThan(0.2) // opening or closing at its usual speed
    }
    step(8)
    expect(w.iris).toBe(1) // and it opens on the last
    expect(w.trip).toBeNull()
  })
})

describe("out of bed", () => {
  it.each([["wake", "work"], ["bed", "weekend"]])("from %s, they're on their way as soon as they're up", (from, to) => {
    settle(from)
    press(to)
    let clock = 0
    let dark = 0
    step(5, () => {
      clock += FRAME
      if (!dark && w.iris < 0.02) dark = clock
    })
    expect(dark).toBeGreaterThan(2) // up first
    expect(dark).toBeLessThan(3) // 3.5: the quicker climb out was worked out and never used
  })

  const ways = [["bed", "weekend", true], ["wake", "work", true], ["wake", "school", false]] as const
  it.each(ways.flatMap((way) => [0.2, 1, 2.5].map((gap) => [...way, gap] as const)))("from %s to %s and back (on: %s) after %ss, before they've left it, they get in again", (here, next, on, gap) => {
    settle(here)
    press(next, ANSWERS, !on)
    step(gap)
    press(here, ANSWERS, on)
    let gotIn = false
    step(17, () => (gotIn ||= !!w.script)) // out, back to it, in, and woken by the alarm
    const bed = w.act.bed!
    expect(gotIn).toBe(true)
    expect(bed.duvet.fold).toBeCloseTo(here === "wake" ? bed.waist : bed.closed, 1) // the covers over them, not thrown back
  }, 30_000)
})

describe("the sky, when a time is changed", () => {
  const later = { ...ANSWERS, evening_from: "17:00" }
  it.each([0.1, 0.5, 0.9, 1.2, 1.8, 2.2, 3, 5])("%ss after coming home, the light glides to it", (gap) => {
    settle("deadline")
    press("evening")
    step(gap)
    let was = w.minutes
    let biggest = 0
    w.update(later)
    step(6, () => {
      const jump = Math.abs(((w.minutes - was + 2160) % 1440) - 720)
      if (w.iris > 0.05) biggest = Math.max(biggest, jump) // in the dark it may be any time
      was = w.minutes
    })
    expect(round(w.minutes)).toBe(17 * 60)
    expect(biggest).toBeLessThan(15) // 120 in a frame
  })

  it("twice within a second, it turns from where it is", () => {
    settle("evening")
    const biggest = most(() => w.minutes, 0.6, () => w.update(later))
    const again = most(() => w.minutes, 3, () => w.update({ ...ANSWERS, evening_from: "20:00" }))
    expect(Math.max(biggest, again)).toBeLessThan(15)
    expect(round(w.minutes)).toBe(20 * 60)
  })
})

describe("two stops on the same day", () => {
  /** How many hours go by on the way, there and back counted. */
  const hours = (from: string, to: string, change: Partial<Answers>, back = false) => {
    const a = { ...ANSWERS, ...change }
    settle(from, a)
    let was = w.minutes
    let gone = 0
    press(to, a, back)
    step(7, () => {
      gone += Math.abs(((w.minutes - was + 2160) % 1440) - 720) // a day on is the same time
      was = w.minutes
    })
    return gone / 60
  }
  it.each([
    ["up at 4:30, from the start", "hello", "school", { wake: "04:30" }, false, 2.2],
    ["and back to it", "school", "hello", { wake: "04:30" }, true, 2.2],
    ["up at 3:59 PM, to the library", "wake", "work", { wake: "15:59" }, false, 3],
    ["a bedtime at 5 AM is that night's", "evening", "bed", { evening_from: "17:00", bedtime: "05:00" }, false, 12],
    ["and back", "bed", "evening", { evening_from: "17:00", bedtime: "05:00" }, true, 12],
    ["another day's stop is the time on to it", "weekend", "brief", { wake: "07:30" }, false, 19],
  ] as const)("%s", (_, from, to, change, back, most) => {
    expect(hours(from, to, change as Partial<Answers>, back)).toBeCloseTo(most, 0)
  })
})

describe("the note on the board, your mind changed while it moves", () => {
  const note = () => {
    let found: Note | null = null
    w.sites.get("hall")!.group.traverse((o) => {
      if (o.userData?.live && Math.abs(o.position.y - 1.74) < 0.001) found = o
    })
    return found as unknown as Note
  }
  const day = () => (note().position.x + 0.448) / 0.224
  it.each([
    ["to another day", [[3, 0.8], [0, 3]]],
    ["back to the first, and then another", [[3, 0.8], [1, 3], [2, 3]]],
    ["back before the hand's there, and then another", [[3, 0.3], [1, 3], [2, 3]]],
  ])("%s", (_, picks) => {
    settle("deadline")
    step(3)
    for (const [early, wait] of picks) {
      const biggest = most(day, wait, () => w.update({ ...ANSWERS, finish_early_days: early }))
      expect(biggest, `${early} days early`).toBeLessThan(0.35) // carried there, not there at once
    }
    expect(day()).toBeCloseTo(4 - picks.at(-1)![0], 2)
    expect(note().position.z).toBeCloseTo(0.056, 3) // on the board
    w.update(ANSWERS)
    step(3)
  })
})

describe("in winter", () => {
  /** The flakes in the room they're in. */
  const inside = () => {
    const { min, max } = w.act.site.room!
    const { points } = w.snow
    const at = points.geometry.attributes.position.array
    let n = 0
    for (let i = 0; i < at.length; i += 3) {
      const [x, y, z] = [at[i] + points.position.x, at[i + 1] + points.position.y, at[i + 2] + points.position.z]
      if (x > min.x && x < max.x && z > min.y && z < max.y && y > 0.3 && y < 3) n++
    }
    return n
  }
  it.each(["wake", "work", "evening", "bed", "brief", "ai"])("no snow falls in the room at %s, and it does outside", (at) => {
    settle(at)
    for (let i = 0; i < 10; i++) {
      step(0.5)
      expect(inside()).toBe(0)
    }
    const { points } = w.snow
    const heights = [...points.geometry.attributes.position.array].filter((_, i) => i % 3 === 1)
    expect(heights.filter((y) => y > 0 && y < 3).length).toBeGreaterThan(50) // still down the street
  })
})
