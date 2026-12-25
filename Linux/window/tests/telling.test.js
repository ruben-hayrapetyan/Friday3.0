// What Linux tells you: the same cases as the iPhone's and the Mac's (iPhone/Tests/main.swift, Mac/Shared/Telling.swift).
import assert from "node:assert/strict"
import { test } from "node:test"
import { dueNow, eventBanner, eventId, inbox, inboxBanner, time } from "../telling.js"

const w = (keys) => keys.map((key) => ({ key, title: `About ${key}` }))
const on = (keys) => ({ inbox: true, events: [], waiting: w(keys) })
const lab = { id: 7, title: "Chem lab", start: "2026-10-19T13:00", at: "2026-10-19T12:50:00-04:00", all_day: false, location: " Baker 200 " }
const day = { id: 8, title: "Remy's Birthday", start: "2026-10-22T00:00", at: "2026-10-21T09:00:00-04:00", all_day: true, location: null }

test("the Inbox's new things, each once", () => {
  let r = inbox(on(["decision:late", "suggestion:4"]), null)
  assert.deepEqual(r.tell, [], "a first look tells nothing")
  r = inbox(on(["decision:late", "suggestion:4", "suggestion:9"]), r.seen)
  assert.deepEqual(r.tell.map((t) => t.key), ["suggestion:9"])
  r = inbox(on(["decision:late", "suggestion:4", "suggestion:9"]), r.seen)
  assert.deepEqual(r.tell, [], "told once")
  r = inbox(on(["decision:late"]), r.seen)
  r = inbox(on(["decision:late", "suggestion:4"]), r.seen)
  assert.deepEqual(r.tell.map((t) => t.key), ["suggestion:4"], "answered, then back: new again")
  r = inbox({ ...on(["decision:late", "suggestion:4", "suggestion:12"]), inbox: false }, r.seen)
  assert.deepEqual(r.tell, [], "switched off: seen, not told")
  r = inbox(on(["decision:late", "suggestion:4", "suggestion:12"]), r.seen)
  assert.deepEqual(r.tell, [], "switched on again: what came meanwhile isn't new")
})

test("the banners", () => {
  assert.deepEqual(inboxBanner(w(["suggestion:9"])), { title: "New in your Inbox", body: "About suggestion:9" })
  assert.deepEqual(inboxBanner(w(["a", "b", "c"])), { title: "New in your Inbox", body: "3 new things" })
  assert.equal(inboxBanner([]), null)
  assert.deepEqual(eventBanner(lab, "12h"), { title: "Chem lab", body: "1pm · Baker 200" })
  assert.equal(eventBanner(lab, "24h").body, "13:00 · Baker 200")
  assert.deepEqual(eventBanner(day, "12h"), { title: "Remy's Birthday", body: "Thu, all day" })
})

test("an alert told on another day says which day its event is, as on the Mac and iPhone", () => {
  // 24 Dec, the audit: told a day before, an interview said "1pm", as if it were now; told a week before, "Thu, all day"
  const interview = { ...lab, start: "2026-12-25T13:00", location: null }
  const told = (at, e = interview, clock = "12h") => eventBanner({ ...e, at }, clock).body
  assert.equal(told("2026-12-25T12:50:00-05:00"), "1pm")
  assert.equal(told("2026-12-24T13:00:00-05:00"), "Fri 1pm")
  assert.equal(told("2026-12-24T13:00:00-05:00", interview, "24h"), "Fri 13:00")
  assert.equal(told("2026-12-24T23:30:00-05:00", { ...interview, start: "2026-12-25T00:15", location: "Baker 200" }), "Fri 12:15am · Baker 200", "less than an hour before, on the day before")
  assert.equal(told("2026-12-19T13:00:00-05:00"), "Fri 1pm", "six days before")
  assert.equal(told("2026-12-18T13:00:00-05:00"), "Dec 25, 1pm", "a week before: this Friday is another")
  const trip = { ...day, start: "2026-12-31T00:00" }
  assert.equal(told("2026-12-31T09:00:00-05:00", trip), "Thu, all day")
  assert.equal(told("2026-12-25T09:00:00-05:00", trip), "Thu, all day")
  assert.equal(told("2026-12-24T09:00:00-05:00", trip), "Dec 31, all day")
  assert.equal(told("2026-12-17T09:00:00-05:00", { ...trip, start: "2027-01-01" }), "Jan 1, all day", "another year")
  assert.equal(told("2026-10-26T00:30:00-04:00", { ...interview, start: "2026-11-02T00:30" }), "Nov 2, 12:30am", "a week with the clocks changed in it")
})

test("times as Friday says them", () => {
  assert.equal(time("2026-10-19T00:05", "12h"), "12:05am")
  assert.equal(time("2026-10-19T12:00", "12h"), "12pm")
  assert.equal(time("2026-10-19T23:30", "12h"), "11:30pm")
  assert.equal(time("2026-10-19T09:05", "24h"), "09:05")
  assert.equal(time("", "12h"), "")
})

// Linux has no system to leave an alert waiting with, so the app tells each at its moment.
const at = Date.parse(lab.at)

test("an event is told at its moment, once", () => {
  assert.deepEqual(dueNow([lab, day], { now: at - 1, last: at - 60_000, told: new Set() }), [])
  assert.deepEqual(dueNow([lab, day], { now: at, last: at - 60_000, told: new Set() }), [lab])
  assert.deepEqual(dueNow([lab], { now: at + 1000, last: at - 1000, told: new Set([eventId(lab)]) }), [])
})

test("a computer that slept through an alert tells it on waking, if its event hasn't begun long ago", () => {
  assert.deepEqual(dueNow([lab], { now: at + 5 * 60_000, last: at - 3600_000, told: new Set() }), [lab])
  assert.deepEqual(dueNow([lab], { now: at + 3 * 3600_000, last: at - 3600_000, told: new Set() }), [], "hours late: nothing")
  assert.deepEqual(dueNow([lab], { now: at + 5 * 60_000, last: at + 60_000, told: new Set() }), [], "its moment was before Friday looked")
})

test("told late: within ten minutes of its moment whatever its event, or while its event is ahead; an all-day one through its day", () => {
  const starting = { ...lab, at: "2026-10-19T13:00:00-04:00" } // its alert at the event's own time
  const begins = Date.parse(starting.at)
  const woken = (e, now) => dueNow([e], { now, last: Date.parse(e.at) - 3600_000, told: new Set() }).length === 1
  assert.ok(woken(starting, begins + 10 * 60_000), "ten minutes into it")
  assert.ok(!woken(starting, begins + 10 * 60_000 + 1), "a moment more: old news")
  assert.ok(woken({ ...lab, at: "2026-10-19T09:00:00-04:00" }, begins - 1), "hours late, its event still ahead")
  assert.ok(woken(day, Date.parse("2026-10-22T23:59:00-04:00")), "the birthday, at its day's end")
  assert.ok(!woken(day, Date.parse("2026-10-23T00:00:00-04:00")), "and not the day after")
})

test("moved, it's a new alert; the old one is never told", () => {
  const moved = { ...lab, start: "2026-10-19T14:00", at: "2026-10-19T13:50:00-04:00" }
  assert.notEqual(eventId(moved), eventId(lab))
  assert.deepEqual(dueNow([moved], { now: at, last: at - 60_000, told: new Set() }), [])
})
