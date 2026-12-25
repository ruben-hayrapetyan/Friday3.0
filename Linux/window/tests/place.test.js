import assert from "node:assert/strict"
import { test } from "node:test"
import { placeOf } from "../place.js"

const laptop = { x: 0, y: 32, width: 1366, height: 736 } // 1366 × 768 under a top bar
const desk = { x: 0, y: 0, width: 2560, height: 1408 }
const beside = { x: 2560, y: 200, width: 1920, height: 1080 }

test("the first time, its own size where the screen has room", () => {
  assert.deepEqual(placeOf(null, [desk], desk), { width: 1280, height: 840 })
})

test("never bigger than the screen, with room left for the desktop's title bar (22 Dec: on 1360 × 860 its foot was off the screen)", () => {
  const at = placeOf(null, [laptop], laptop)
  assert.ok(at.width <= laptop.width && at.height <= laptop.height - 32, JSON.stringify(at))
  const tiny = { x: 0, y: 0, width: 1024, height: 600 }
  const small = placeOf({ x: 0, y: 0, width: 1280, height: 840 }, [tiny], tiny)
  assert.ok(small.width <= 1024 && small.height <= 568 && small.width >= 360, JSON.stringify(small))
})

test("where you left it, on whichever screen", () => {
  assert.deepEqual(placeOf({ x: 100, y: 80, width: 1000, height: 700 }, [desk], desk), { x: 100, y: 80, width: 1000, height: 700 })
  assert.deepEqual(placeOf({ x: 2700, y: 300, width: 1000, height: 700 }, [desk, beside], desk), { x: 2700, y: 300, width: 1000, height: 700 })
})

test("hanging off an edge, it stays while there's enough of it to take hold of; else it opens whole", () => {
  const left = (x, y) => placeOf({ x, y, width: 1000, height: 700 }, [desk], desk)
  const whole = { width: 1000, height: 700 }
  assert.deepEqual(left(-919, 100), { x: -919, y: 100, ...whole }, "81 pixels of its right side")
  assert.deepEqual(left(-920, 100), whole)
  assert.deepEqual(left(2479, 100), { x: 2479, y: 100, ...whole }, "81 of its left")
  assert.deepEqual(left(2480, 100), whole)
  assert.deepEqual(left(100, 1327), { x: 100, y: 1327, ...whole }, "its title bar above the foot")
  assert.deepEqual(left(100, 1328), whole)
  assert.deepEqual(left(100, -10), { x: 100, y: -10, ...whole })
  assert.deepEqual(left(100, -11), whole, "its title bar is above the screen")
})

test("left on a screen that's gone, it opens in the middle of this one, at its size", () => {
  assert.deepEqual(placeOf({ x: 2700, y: 300, width: 1000, height: 700 }, [desk], desk), { width: 1000, height: 700 })
})

test("left big on the big screen, it fits the laptop's", () => {
  const at = placeOf({ x: 0, y: 0, width: 2500, height: 1300 }, [laptop], laptop)
  assert.ok(at.width <= laptop.width && at.height <= laptop.height - 32)
})

test("anything else kept (a file changed by hand) is as the first time", () => {
  for (const kept of [{}, { width: "wide", height: 3 }, { width: NaN, height: 700 }, { x: 5, y: null, width: 900 }])
    assert.deepEqual(placeOf(kept, [desk], desk), { width: 1280, height: 840 })
})
