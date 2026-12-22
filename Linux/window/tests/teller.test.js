import assert from "node:assert/strict"
import { test } from "node:test"
import { Teller } from "../telling.js"

const at = Date.parse("2026-10-19T12:50:00-04:00")
const lab = { id: 7, title: "Chem lab", start: "2026-10-19T13:00", at: "2026-10-19T12:50:00-04:00", all_day: false, location: "Baker 200" }

function phone(kept = null) {
  const p = { said: { inbox: true, clock: "12h", events: [lab], waiting: [] }, shown: [], kept }
  p.make = () => new Teller({
    ask: async () => p.said,
    show: (banner, page) => p.shown.push([banner.title, banner.body, page]),
    load: () => p.kept,
    keep: (seen) => { p.kept = seen },
  })
  return p
}

test("an event at its moment, once, opening the plan", async () => {
  const p = phone()
  const t = p.make()
  await t.look(at - 90_000)
  t.tick(at - 10_000)
  assert.deepEqual(p.shown, [])
  t.tick(at + 100)
  t.tick(at + 10_000)
  assert.deepEqual(p.shown, [["Chem lab", "1pm · Baker 200", "/"]])
})

test("the server leaves an alert out once its moment came: a look at that very moment still tells it", async () => {
  const p = phone()
  const t = p.make()
  await t.look(at - 60_000)
  p.said = { ...p.said, events: [] }
  await t.look(at + 50)
  assert.equal(p.shown.length, 1)
})

test("taken off or moved before its moment: not told", async () => {
  const p = phone()
  const t = p.make()
  await t.look(at - 120_000)
  p.said = { ...p.said, events: [] }
  await t.look(at - 60_000)
  t.tick(at + 100)
  assert.deepEqual(p.shown, [])
})

test("the Inbox's, once, across a restart of the app too", async () => {
  const p = phone()
  p.said = { ...p.said, events: [], waiting: [{ key: "suggestion:1", title: "One" }] }
  await p.make().look(0)
  assert.deepEqual(p.shown, [], "the first look ever")
  p.said = { ...p.said, waiting: [...p.said.waiting, { key: "suggestion:2", title: "Did you finish it?" }] }
  await p.make().look(1) // opened again
  assert.deepEqual(p.shown, [["New in your Inbox", "Did you finish it?", "/inbox"]])
  await p.make().look(2)
  assert.equal(p.shown.length, 1)
})

test("Friday not answering changes nothing", async () => {
  const p = phone(["suggestion:1"])
  p.said = null
  const t = p.make()
  await t.look(0)
  assert.deepEqual([p.shown, p.kept], [[], ["suggestion:1"]])
})
