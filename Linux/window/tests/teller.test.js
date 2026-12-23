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

test("what it heard is given back: the icon's count is of the same answer", async () => {
  const p = phone()
  const t = p.make()
  assert.equal(await t.look(at - 60_000), p.said)
  p.said = null
  assert.equal(await t.look(at - 50_000), null)
})

test("looked at every few seconds, one set moments before it's due is told, one deleted by then isn't, each once", async () => {
  // 23 Dec, the audit: looked at once a minute, the first was never told and the second was
  const p = phone()
  const t = p.make()
  const said = (now) => ({ ...p.said, events: [{ ...lab, id: 8, title: "Call Sam" }, lab].filter((e) =>
    (e.id === 8 ? now < at - 10_000 : now >= at - 20_000) && Date.parse(e.at) > now) }) // as the server lists them
  for (let now = at - 60_000; now <= at + 60_000; now += 5000) {
    p.said = said(now + 300)
    await t.look(now + 300)
    t.tick(now + 400)
  }
  assert.deepEqual(p.shown.map(([title]) => title), ["Chem lab"])
})

test("a look answered after the one that came next is old news: nothing told twice, or brought back", async () => {
  const p = phone(["suggestion:1"])
  const answers = []
  const t = new Teller({ ask: () => new Promise((r) => answers.push(r)), show: (b) => p.shown.push(b.title), load: () => p.kept, keep: (seen) => (p.kept = seen) })
  const one = { inbox: true, clock: "12h", events: [lab], waiting: [{ key: "suggestion:1", title: "One" }] }
  const two = { ...one, events: [], waiting: [...one.waiting, { key: "suggestion:2", title: "Two" }] }
  const [first, second] = [t.look(at - 60_000), t.look(at - 55_000)]
  answers[1](two)
  assert.equal(await second, two)
  answers[0](one)
  await first
  const third = t.look(at - 50_000)
  answers[2](two)
  await third
  t.tick(at + 100)
  assert.deepEqual(p.shown, ["New in your Inbox"])
})

test("Friday not answering changes nothing", async () => {
  const p = phone(["suggestion:1"])
  p.said = null
  const t = p.make()
  await t.look(0)
  assert.deepEqual([p.shown, p.kept], [[], ["suggestion:1"]])
})
