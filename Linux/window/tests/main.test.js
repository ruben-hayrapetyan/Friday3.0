// main.js itself, run beside a stand-in for Electron (desktop.js): what it does with Friday's answers, links, Quit, the
// startup file and downloads.
import assert from "node:assert/strict"
import { EventEmitter } from "node:events"
import { writeFileSync } from "node:fs"
import { test } from "node:test"
import { opened, until, wait } from "./desktop.js"

const TIMING = { ready: true, timer: { item_id: 4, title: "Essay", elapsed_s: 1800 }, alongside: [] }
const ESSAY = { item: { title: "Essay", amount: "estimate", done_min: 30, remaining_min: 60 } }

// ---- the top bar while Friday is busy

test("a Friday that's only busy keeps what the top bar shows; one that has gone is said", async (t) => {
  // 24 Dec, the audit: a look that wasn't answered in five seconds said "Friday isn't running", with Pause and Done gone
  const waiting = [{ key: "suggestion:9", title: "Lab report" }]
  const w = await opened(t, { args: ["--hidden"], answers: { status: TIMING, item: ESSAY, notifications: { inbox: true, clock: "12h", events: [], waiting } } })
  const timing = ["Essay · 30m", "Pause", "Done", "Inbox", "Open Friday", "New to-do…", "Quit Friday"]
  await until("the menu", () => w.menu().length)
  assert.deepEqual(w.menu(), timing)
  const ring = w.did.icon
  for (const late of ["status", "item", "notifications"]) {
    const { [late]: said } = w.friday.answers
    w.friday.answers[late] = undefined
    await w.look()
    assert.deepEqual(w.menu(), timing, `${late} late`)
    assert.equal(w.did.icon, ring, `the ring, ${late} late`)
    w.friday.answers[late] = said
  }
  w.friday.answers.status = undefined
  w.later(70_000)
  await w.look()
  assert.deepEqual(w.menu()[0], "Friday isn't running", "a minute without a word")
  w.friday.answers.status = TIMING
  await w.look()
  assert.deepEqual(w.menu(), timing, "and back")
  w.friday.stop()
  await w.look()
  assert.deepEqual(w.menu(), ["Friday isn't running", "Open Friday", "New to-do…", "Quit Friday"], "nothing there: said at once")
})

test("what's next stays while only that answer is late", async (t) => {
  const next = { title: "Dinner", start: "2099-01-01T18:00" }
  const w = await opened(t, { args: ["--hidden"], answers: { now: { current: null, next } } })
  await until("the menu", () => w.menu().length)
  assert.equal(w.menu()[0], "Next: Dinner · Jan 1, 6pm")
  w.friday.answers.now = undefined
  await w.look()
  assert.equal(w.menu()[0], "Next: Dinner · Jan 1, 6pm")
  w.friday.answers.now = { current: null, next: null }
  await w.look()
  assert.equal(w.menu()[0], "Nothing planned next")
})
