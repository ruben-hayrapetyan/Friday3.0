// The tray: the same cases as the Mac's menu bar (Mac/Tests/main.swift, MenuBarTimer).
import assert from "node:assert/strict"
import { test } from "node:test"
import { estimate, firstLine, fraction, iconPixels, long, short, timed, timers, waitingCount } from "../timer.js"

test("how long, in whole minutes, as the approved menu has it", () => {
  assert.equal(long(0), "just started")
  assert.equal(long(59.9), "just started")
  assert.equal(long(-5), "just started", "a clock that ran back")
  assert.equal(long(60), "1m")
  assert.equal(long(3599), "59m")
  assert.equal(long(3600), "1h")
  assert.equal(long(3723), "1h 2m")
  assert.equal(short("x".repeat(40)), "x".repeat(40))
  assert.equal(short("x".repeat(41)), `${"x".repeat(39)}…`)
})

test("how far along your estimate", () => {
  assert.equal(estimate({ amount: "estimate", done_min: 30, remaining_min: 90 }), 120)
  assert.equal(estimate({ amount: "open", done_min: 30, remaining_min: null }), null)
  assert.equal(estimate({ amount: "estimate", done_min: 0, remaining_min: 0 }), null)
  assert.equal(estimate(null), null)
  assert.equal(fraction(30, 30 * 60, 120), 0.5)
  assert.ok(fraction(30, 120 * 60, 120) > 1)
  assert.equal(fraction(30, 60, null), null)
})

test("the menu's first line: what's timed and for how long, else what's on now, else what's next", () => {
  assert.equal(firstLine({ timing: { title: "Essay", seconds: 62 } }), "Essay · 1m")
  assert.equal(firstLine({ next: { title: "Chem 2090 Lec", start: "2026-12-22T13:00" }, clock: "12h", today: "2026-12-22" }), "Next: Chem 2090 Lec · 1pm")
  assert.equal(firstLine({ next: { title: "Chem 2090 Lec", start: "2026-12-22T13:00" }, clock: "24h", today: "2026-12-22" }), "Next: Chem 2090 Lec · 13:00")
  assert.equal(firstLine({ next: { title: "Essay", start: "2026-12-23T09:30" }, clock: "12h", today: "2026-12-22" }), "Next: Essay · Wed 9:30am")
  assert.equal(firstLine({}), "Nothing planned next")
  // 22 Dec, on a real Ubuntu: "Nothing planned next", over a plan that said Now: Essay draft, 3pm–5pm
  const now = { title: "Essay draft", start: "2026-12-22T15:00", end: "2026-12-22T17:00" }
  const next = { title: "Dinner", start: "2026-12-22T18:00" }
  assert.equal(firstLine({ now, clock: "12h", today: "2026-12-22" }), "Now: Essay draft · until 5pm")
  assert.equal(firstLine({ now, next, clock: "24h", today: "2026-12-22" }), "Now: Essay draft · until 17:00")
  assert.equal(firstLine({ now: { ...now, end: "2026-12-23T01:30" }, clock: "12h", today: "2026-12-22" }), "Now: Essay draft · until 1:30am")
  assert.equal(firstLine({ now, timing: { title: "Essay", seconds: 62 } }), "Essay · 1m")
  assert.equal(firstLine({ now, off: true }), "Friday isn't running")
  assert.equal(firstLine({ off: true }), "Friday isn't running")
})

test("what's next a week or more away has its date: a weekday would be this week's (24 Dec, the audit)", () => {
  const next = (start, today = "2026-12-24") => firstLine({ next: { title: "Essay", start }, clock: "12h", today })
  assert.equal(next("2026-12-24T10:00"), "Next: Essay · 10am")
  assert.equal(next("2026-12-30T10:00"), "Next: Essay · Wed 10am", "six days")
  assert.equal(next("2026-12-31T10:00"), "Next: Essay · Dec 31, 10am", "a week: today is a Thursday too")
  assert.equal(next("2027-01-07T10:00"), "Next: Essay · Jan 7, 10am")
})

test("what's timed, for what Friday answered: an item it didn't answer about keeps its name and ring", () => {
  // 24 Dec, the audit: with only that question late, the menu said "Timing" and the ring fell to empty
  const status = { timer: { item_id: 4, title: "Essay", elapsed_s: 1800 }, alongside: [] }
  const item = { title: "Essay", amount: "estimate", done_min: 30, remaining_min: 60 }
  const first = timed(status, item, null)
  assert.deepEqual(first, { id: 4, title: "Essay", seconds: 1800, others: [], done: 30, length: 90 })
  assert.deepEqual(timed({ timer: { ...status.timer, elapsed_s: 1805 } }, null, first), { ...first, seconds: 1805 })
  assert.deepEqual(timed({ timer: { item_id: 5, title: "Reading", elapsed_s: 5 } }, null, first), { id: 5, title: "Reading", seconds: 5, others: [], done: 0, length: null }, "another's: not the first one's ring")
  assert.equal(timed({ timer: { item_id: 4, elapsed_s: 5 } }, null, first).title, "Essay")
  assert.equal(timed({ timer: { item_id: 4, elapsed_s: 5 } }, null, null).title, "Timing")
  assert.equal(timed({ timer: null }, null, first), null, "stopped")
  assert.equal(timed({ timer: { item_id: 4, title: "Essay", elapsed_s: 5 } }, { ...item, amount: "open" }, first).length, null, "made open-ended since: no ring")
})

test("Pause and Done are for the timer the menu names, not whichever was started last (23 Dec, the audit)", () => {
  // you switch to Reading on your phone; for five seconds the menu still says Essay, and its Done marked Reading done
  assert.deepEqual(timers({ id: 7, title: "Essay", seconds: 62 }), [{ name: "Essay · 1m", acts: [{ label: "Pause", send: { id: 7 } }, { label: "Done", send: { id: 7, done: true } }] }])
  assert.deepEqual(timers(null), [], "nothing timed: neither is there")
  assert.notDeepEqual(timers({ id: 7, title: "Essay", seconds: 62 }), timers({ id: 8, title: "Essay", seconds: 62 }), "another of the same name, as long: the menu is built again")
})

test("several timed at once: each by its name, with a Pause and a Done of its own, the one started last first", () => {
  // 27 Dec, a user: "you should be able to choose which task to "pause" or check off "done" for when timing multiple at once"
  const alongside = [{ item_id: 9, title: "Listen to the lecture", elapsed_s: 3737 }, { item_id: 8, title: "Laundry", elapsed_s: 1482 }] // as Friday says them: in the order started
  const timing = timed({ timer: { item_id: 7, title: "Problem set 4", elapsed_s: 737 }, alongside }, null, null)
  const all = timers(timing)
  assert.deepEqual(all.map(({ name }) => name), ["Problem set 4 · 12m", "Laundry · 24m", "Listen to the lecture · 1h 2m"])
  assert.deepEqual(all.map(({ acts }) => acts.map(({ send }) => send)), [7, 8, 9].map((id) => [{ id }, { id, done: true }]))
  assert.equal(timers({ ...timing, others: [{ id: 8, title: "x".repeat(41), seconds: 0 }] })[1].name, `${"x".repeat(39)}… · just started`)
})

test("their minutes turn together: a menu built again closes under your pointer", () => {
  const at = (s) => timers({ id: 7, title: "Essay", seconds: 600 + s, others: [{ id: 8, title: "Laundry", seconds: 1230 + s }, { id: 9, title: "Wash", seconds: 45 + s }] }).map(({ name }) => name).join()
  const turns = Array.from({ length: 180 }, (_, s) => s).filter((s) => s && at(s) !== at(s - 1))
  assert.deepEqual(turns, [60, 120])
})

const at = (px, size, x, y) => [...px.subarray((y * size + x) * 4, (y * size + x) * 4 + 4)]
const isRed = ([b, g, r, a]) => a > 100 && r > 150 && g < 110 && b < 110

test("the icon's ring: the way along, the extra past the estimate red", () => {
  const size = 32
  const half = iconPixels({ size, fraction: 0.5, ink: [255, 255, 255] })
  assert.equal(half.length, size * size * 4)
  assert.ok(at(half, size, 30, 16)[3] > 200, "right of it: done")
  assert.ok(at(half, size, 1, 16)[3] < 120, "left of it: only the track")
  assert.ok(at(half, size, 1, 16)[3] > 20, "the track is there")
  assert.equal(at(half, size, 16, 16)[3], 0, "empty inside")
  const over = iconPixels({ size, fraction: 1.25, ink: [255, 255, 255] })
  assert.ok(isRed(at(over, size, 25, 7)), `past it: red at the top right ${at(over, size, 25, 7)}`)
  assert.ok(!isRed(at(over, size, 1, 16)), "the rest isn't")
})

test("the Inbox's count is a dot on the icon, only while something waits", () => {
  const size = 32
  const none = iconPixels({ size, fraction: 0, ink: [255, 255, 255], waiting: 0 })
  const some = iconPixels({ size, fraction: 0, ink: [255, 255, 255], waiting: 2 })
  assert.notDeepEqual(none, some)
  // 22 Dec, the review: a suggestion was told in a notification while the icon had no dot (it counted decisions alone)
  assert.equal(waitingCount({ inbox: true, waiting: [{ key: "decision:late:4" }, { key: "suggestion:1" }] }), 2, "what the notifications tell")
  assert.equal(waitingCount({ inbox: false, waiting: [{ key: "suggestion:1" }] }), 1, "with them switched off too")
  assert.equal(waitingCount({}), 0)
  assert.equal(waitingCount(null), 0)
})
