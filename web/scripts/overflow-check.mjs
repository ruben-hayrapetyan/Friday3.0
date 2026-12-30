#!/usr/bin/env node
// Looks for text or boxes painting past the box they sit in, on Friday's pages at a laptop's width and a phone's
// (14 Nov: the Google card's last lines ran under the next card, and the calendars table's last column past its panel).
// It serves Alex's lived-in sample (`fridayd demo --case alex --ready`, about a minute and a half to build) or uses one
// already running (--url), drives headless Chrome over its DevTools protocol (Node's own WebSocket: nothing to
// install), visits each page and its panels and dialogs, runs overflow-detect.js on each (text or a box past the box
// it's in, a line cut part way, a scrolling column free to squeeze its rows, one control over another, a control the
// Now dock covers at its tallest), and exits 1 if
// anything spills or a page couldn't be reached. About four minutes in all.
//
//   node web/scripts/overflow-check.mjs [--url http://127.0.0.1:8791] [--shots folder] [--only text|text] [--widths 1440,390]
//
// Chrome: CHROME, else Google Chrome's usual place on a Mac, else `google-chrome` on the PATH. The sample serves
// web/dist (build it first), or FRIDAY_WEB_DIST; OVERFLOW_PROGRESS=1 says each page and its time as it goes.

import { mkdirSync, readFileSync, writeFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { CLICK, HELD, SETTLE, evaluate, go, load, openChrome, press, serveSample, until, wait } from "./browser.mjs"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const DETECT = readFileSync(path.join(HERE, "overflow-detect.js"), "utf8")
const SIZES = { 1440: [1440, 900], 390: [390, 844] }

const args = process.argv.slice(2)
const option = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : undefined)
const only = option("--only")
const shots = option("--shots")
const widths = (option("--widths") ?? "1440,390").split(",").map(Number)
// a state's own `also`: widths between a laptop's and a phone's it's looked at too, unless the widths are given
const between = option("--widths") ? [] : [720, 1000]

// What to look at: a page (or, given the server's address, a function finding one), and what to press there first.
// `open` presses every folded row's button (in the page's column, or in the one a selector names); `each` opens every
// match of a selector in turn (pressing Escape between, or its own button again with `keep`), pressing `after` in each (one button, or a few in turn); `keys` are pressed as a person would; `click` is a button's name (its words or aria-label), and one
// ending in "?" is pressed only if it's there; `waits` are words to look for before it's looked at. `type` is written
// in the to-do page's add box.
/** Friday working out a new plan, held: the server's status with a plan one generation behind. */
const replanningNow = async (base) => {
  const status = await (await fetch(`${base}/api/q/status`)).json()
  return { status: { ...status, plan_generation: status.generation - 1 } }
}
/** Work that will be late and work slipping: the lateness note, with its count, in the Plan header (20 Nov: on phones
 * the To-do button ran past the edge beside it, which a week with no late work never showed). */
const lateNow = async (base) => {
  const status = await (await fetch(`${base}/api/q/status`)).json()
  const due = new Date(Date.now() + 86400000).toISOString().slice(0, 16)
  return {
    status: {
      ...status,
      late_items: [{ item_id: 1, title: "Problem set 7", due, hours: 2 }],
      slipping: [{ item_id: 2, title: "Reading response", due, hours: 1, planned: false }],
    },
  }
}
/** The same while Friday works out a new plan: the note with "Replanning…" beside it, at every width (25 Dec: at 720 the
 * note was squeezed to its icon, its count under the word). */
const lateReplanning = async (base) => {
  const { status } = await lateNow(base)
  return { status: { ...status, plan_generation: status.generation - 1 } }
}
/** The Inbox's question about late work: a short name and a long one, each with its due (25 Dec: at 720 "gym" was under
 * "due Wed, Dec 23, end of day"). */
const lateAsked = async (base) => {
  const { status } = await lateNow(base)
  const due = new Date(Date.now() - 9 * 86400000).toISOString().slice(0, 10) // said in full: "due Wed, Dec 23, end of day"
  const item = (id, title, hours) => ({ item_id: id, title, due: `${due}T04:00`, hours, planned: true, waiting: [], waits_for: null })
  const asked = { key: "late", kind: "late", title: "2 things will be late", detail: "Friday can make room (skip an event, a later night, something softer later), or leave it late.", hours: 26, items: [item(1, "gym", 24), item(2, "Psychology research methods final paper draft", 2)], options: [], evidence: [] }
  return { status: { ...status, decisions: [asked] } }
}
// Nights kept (23 Dec, the audit): the sample never tracks sleep, so each night's four times, drawn over one another
// at a phone's width, were never looked at.
const nightsKept = async (base) => {
  const [settings, sleep] = await Promise.all(["settings", "sleep"].map(async (name) => (await fetch(`${base}/api/q/${name}`)).json()))
  const day = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10)
  const night = (n) => ({ date: day(n), done: `${day(n)}T21:15`, bed: `${day(n)}T22:45`, up: `${day(n - 1)}T07:30`, ready: `${day(n - 1)}T10:10`, done_timed: true, ready_timed: true, slept_min: 525, planned_min: 480, zone: n === 3 ? "America/Los_Angeles" : null })
  return { settings: { ...settings, sleep_tracking: { ...settings.sleep_tracking, on: true } }, sleep: { ...sleep, on: true, nights: [1, 2, 3].map(night) } }
}
// Late work's window with every kind of row (30 Nov): one to tick, an event to work through, the event picker opened
// and Leave it late, long names included.
const lateOptions = async () => {
  const day = new Date(Date.now() + 86400000).toISOString().slice(0, 10)
  return {
    triage: {
      late_items: [
        { item_id: 1, title: "Psychology research methods final paper draft", due: `${day}T23:59`, hours: 2.5 },
        { item_id: 2, title: "Problem set 7", due: `${day}T12:00`, hours: 1 },
      ],
      late_ids: [1, 2],
      options: [
        { action: "Work an hour more on Wed (3 h instead of 2 h)", steps: [], late_hours_saved: 1, side_effects: ["Wed: 3 h of work on your break"], skip_title: null },
        { action: "Get up an hour earlier tomorrow, at 6:30am", steps: [], late_hours_saved: 1, side_effects: ["An hour less sleep tonight"], skip_title: null },
        { action: "Work through Engineering Leadership Seminar Series (Tue 4:30pm)", steps: [], late_hours_saved: 1.5, side_effects: ["You've worked through it before", "It stays on your calendar; Friday plans work in its time"], skip_title: "Engineering Leadership Seminar Series" },
      ],
      events: [
        { id: 1, title: "Engineering Leadership Seminar Series: Building Teams That Last", start: `${day}T16:30`, end: `${day}T18:00` },
        { id: 2, title: "Club meeting", start: `${day}T19:00`, end: `${day}T20:00` },
      ],
    },
  }
}
// How well Friday's lengths do (24 Dec, change 7): the table with its two rows, and the line before there's enough to say;
// the sample has too few timed for the table.
const howWell = (lengths) => async (base) => ({ insights: { ...(await (await fetch(`${base}/api/q/insights?weeks=4`)).json()), lengths: { typed: 0, judged: 0, friday_off: null, inside: null, you_off: null, ...lengths } } })
// 24 Dec, the user's answers: more finished projects than the shelf opens with, a shove that asks first in What if, and
// an event whose calendar has more of it than another service's can take
const manyFinished = () => ({ projects_finished: Array.from({ length: 47 }, (_, i) => ({ id: 9000 + i, title: i % 9 ? `Lab report ${47 - i}` : "Rocketry design review with the recovery system", area: "Rocketry", finished: `2026-0${1 + (i % 9)}-12T16:00`, steps: 1 + (i % 5), estimate_min: 240, actual_min: 200 + 10 * i })) })
const shoveAsks = () => ({ whatif_shove: { must_do: [{ item_id: 1, title: "Psychology research methods final paper draft", extra_late_hours: 2.5, planned_hours_in_range: 2 }, { item_id: 2, title: "Problem set 7", extra_late_hours: 1, planned_hours_in_range: 1 }], nothing: null } })
const staysBehind = async (base) => {
  await withEvent(base)
  const q = async (name) => (await fetch(`${base}/api/q/${name}`)).json()
  const on = (cid, name, account) => ({ id: cid, name, account, writable: true, on: true, color: null })
  return { item: { ...(await q(`item?id=${eventMade}`)), stays_behind: "Its 3 guests, 2 attachments and video call stay behind", whole_to: [] }, google_calendars: [on("a", "Classes", "you@school.edu"), on("b", "Research group at the hospital", "a.long.name.of.yours@gmail.com")] }
}
const SETTINGS = ["appearance", "calendars", "tags", "schedule", "repeating", "breaks", "integrations", "phone", "tokens", "shortcuts", "updates", "advanced"]
/** The sample with None chosen as its AI (its own is a stand-in for Claude). */
async function noAi(base) {
  const [settings, inbox] = await Promise.all(["settings", "inbox"].map(async (q) => (await fetch(`${base}/api/q/${q}`)).json()))
  const why = "No AI is chosen: choose one in Settings → Integrations → AI"
  return {
    settings: { ...settings, llm: { ...settings.llm, provider: "none", model: "", small_model: "" } },
    inbox: { ...inbox, llm: { ...inbox.llm, provider: "none", name: "AI", ready: false, key: false, cli: false, why } },
  }
}
const STATES = [
  { name: "plan day", path: "/", keys: ["d"] },
  { name: "plan 3 days", path: "/", keys: ["3"] },
  { name: "plan week", path: "/", keys: ["w"] },
  { name: "plan month", path: "/", keys: ["m"] },
  { name: "plan block card", path: "/", keys: ["w"], each: "[data-block-key]", most: 3 },
  // 16 Nov (IMG 4240): an event's Category list ran across the whole window, its left edge cut off
  { name: "event category menu", path: (base) => withEvent(base), keys: ["w"], each: '[data-block-key^="F"]', most: 2, after: "Category of" },
  { name: "plan to-do drawer", path: "/", click: ["To-do list"], on: "computer" },
  // 3 Dec (the user's screenshot): ⌘-click picks; the bar of what's picked stood at a fixed height and the Now bar,
  // taller with its morning rows up, covered it. `pick` ⌘-clicks the last `most` matches.
  { name: "plan picked blocks", path: "/", keys: ["w"], pick: '[data-block-key^="T"]', most: 2 },
  { name: "plan picked events", path: (base) => withEvent(base), keys: ["w"], pick: '[data-block-key^="F"]', most: 2 },
  { name: "to-do picked", path: "/todo", pick: ".fr-todo-line", most: 2 },
  { name: "plan menu", path: "/", click: ["Plan…"] },
  // 19 Nov: the Breaks button where the Inbox tray was, and its panel; the header at every width (`--widths`)
  { name: "plan breaks panel", path: "/", click: ["Breaks|Plan…"] }, // the narrowest: Breaks is the Plan menu's first row
  { name: "what if", path: "/", click: ["Plan…", "What if"] },
  // 20 Nov, the user's screenshot: with What if on and a lateness note, "Replanning…" was drawn over Day and 3 days
  { name: "what if, replanning", path: "/", answer: replanningNow, click: ["Plan…", "What if"] },
  { name: "what if tried, replanning", path: "/", answer: replanningNow, click: ["Plan…", "What if", "Show the changes?", "dinner with Sam", "Try"] },
  { name: "plan week, replanning", path: "/", answer: replanningNow, keys: ["w"] },
  { name: "plan week, late work", path: "/", answer: lateNow, keys: ["w"] },
  { name: "plan week, late work, replanning", path: "/", answer: lateReplanning, keys: ["w"], also: [720, 1000] },
  { name: "inbox, late work asked about", path: "/inbox", answer: lateAsked, waits: "2 things will be late", click: ["2 things will be late"], also: [720, 1000] },
  { name: "what if, late work", path: "/", answer: lateNow, click: ["Plan…", "What if"] },
  // 24 Dec: what you type read as a to-do or a rule, a shove that asks first, a whole day you skip, and each view while
  // its days load
  { name: "what if, read as", path: "/", click: ["Plan…", "What if", "Show the changes?", "dinner with Sam"] },
  { name: "what if, shove asks", path: "/", answer: shoveAsks, click: ["Plan…", "What if", "Plan…", "Shove", "Next hour"] },
  { name: "whole day skipped", path: (base) => withWholeDay(base), keys: ["w"], each: '.fr-whole-day[title^="Career fair"]', most: 1, after: "Skip it|I'm going" },
  { name: "plan week, loading", path: "/", answer: () => ({ calendar: HELD }), keys: ["w"], waits: "Reading your " },
  { name: "plan day, loading", path: "/", answer: () => ({ calendar: HELD }), keys: ["d"], waits: "Reading your day…" },
  { name: "plan month, loading", path: "/", answer: () => ({ calendar: HELD }), keys: ["m"], waits: "Reading your month…" },
  { name: "event calendar menu", path: (base) => withEvent(base), answer: staysBehind, keys: ["w"], get each() { return `[data-block-key="F${eventMade}"]` }, most: 1, after: ["Edit", "Calendar"] },
  { name: "search", path: "/", keys: ["Meta+k"] },
  { name: "what's on this page", path: "/", click: ["Menu?", "What's on this page"], on: "computer" },
  { name: "tour", path: "/", click: ["Menu?", "What's on this page", "Take the tour"], then: ["Next", "Next", "Next"], on: "computer" },
  // a phone's own (change 1, 25 Dec; src/phone): its tour from Search, More, the eye's views, + and what it asks
  { name: "tour on a phone", path: "/more", click: ["Search"], type: "tour", then: ["Take the tour", ...Array(7).fill("Next")], on: "phone" },
  { name: "more", path: "/more", on: "phone" },
  { name: "eye menu", path: "/", click: ["Show"], on: "phone" },
  { name: "add sheet", path: "/", click: ["Add"], type: "linear algebra problem set 12, problems 1-9 due fri ~4h", on: "phone" },
  { name: "add sheet, which day", path: "/", click: ["Add"], type: "dinner with Alexandria Montgomery-Okonkwo 7-9", on: "phone" },
  { name: "to-do add sheet", path: "/todo", click: ["Add"], on: "phone" },
  { name: "to-do", path: "/todo" },
  // half a screen too (24 Dec, the audit: beside its details the list had no room for a title)
  // 24 Dec, change 7: how sure a length is and why, under its track; yours, with what Friday would say; and half done,
  // with what's timed beside it and what's left under it
  { name: "to-do length, Friday's", path: (base) => lengthOf(base, "friday"), also: [720, 1000] },
  { name: "to-do length, yours", path: (base) => lengthOf(base, "yours"), also: [720, 1000] },
  { name: "to-do length, half done", path: (base) => lengthOf(base, "half"), also: [720, 1000] },
  { name: "to-do length, time not said", path: (base) => lengthOf(base, "timed"), also: [720, 1000] },
  { name: "add box, Friday's length", path: "/todo", type: "linear algebra problem set 12, problems 1-9 due fri" },
  { name: "add box, your length", path: "/todo", type: "linear algebra problem set 12, problems 1-9 due fri ~4h" },
  { name: "to-do details", path: "/todo", each: ".fr-todo-line", most: 2, also: [720, 1000] },
  { name: "to-do details, how far a change goes", path: (base) => repeating(base), click: ["Soft", "Hard"] },
  { name: "projects & exams", path: "/projects" },
  { name: "finished projects, all of them", path: "/projects", answer: manyFinished, click: ["Finished", "Show older"] },
  { name: "new exam", path: "/projects", click: ["New exam"] },
  { name: "new project", path: "/projects", click: ["New project"] },
  { name: "deadline rows", path: "/projects", each: 'section[aria-label="With a deadline"] [role="button"]', most: 3 },
  { name: "new ongoing project", path: "/projects", click: ["New ongoing project|New ongoing"] },
  // 17 Nov: a project, an exam and an ongoing project open in a popup in the middle of the screen; each looked at
  // as it opens, with its rows open, and with its dropdowns open over it
  { name: "project popup", path: (base) => opened(base, "project") },
  { name: "project popup rows", path: (base) => opened(base, "project"), open: "[role=dialog]" },
  { name: "project popup step length", path: (base) => opened(base, "project"), click: ["Length of Research"] },
  { name: "project popup project menu", path: (base) => opened(base, "project"), click: ["Project"] },
  { name: "project popup tag menu", path: (base) => opened(base, "project"), click: ["Tag for Rocketry design review"] },
  { name: "project popup any time", path: (base) => opened(base, "project"), click: ["Rehearse waits|Rehearse doesn't wait"] }, // the 1440 run made it any time: either way
  { name: "exam popup", path: (base) => opened(base, "exam") },
  { name: "exam popup rows", path: (base) => opened(base, "exam"), open: "[role=dialog]", click: ["Add prep"] },
  // its day, start and length, opened by a click on its time (6 Dec)
  { name: "exam popup time", path: (base) => opened(base, "exam"), open: "[role=dialog]", click: ["When: "] },
  { name: "exam popup prep due", path: (base) => opened(base, "exam"), each: '[role=dialog] [role=listitem] [aria-label^="When "]', most: 1 },
  { name: "exam popup prep length", path: (base) => opened(base, "exam"), each: '[role=dialog] [role=listitem] [aria-label^="Length of "]', most: 1 },
  { name: "ongoing popup", path: (base) => opened(base, "ongoing") },
  { name: "ongoing popup rows", path: (base) => opened(base, "ongoing"), each: '[role=dialog] [aria-expanded="false"]:not([aria-haspopup])', most: 6, keep: true },
  { name: "inbox", path: "/inbox" },
  { name: "inbox messages", path: "/inbox", each: '[aria-label="Waiting for you"] [role="listitem"] > button, [aria-label="Waiting for you"] > button', most: 12 },
  { name: "insights", path: "/insights" },
  { name: "insights, how well lengths do", path: "/insights", answer: howWell({ timed: 66, need: 30, judged: 56, friday_off: 1.7, inside: 0.67, typed: 20, you_off: 1.45 }) },
  { name: "insights, lengths not judged yet", path: "/insights", answer: howWell({ timed: 12, need: 30 }) },
  { name: "insights sleep", path: "/insights?tab=sleep" }, // 30 Nov: the period's figures, beside the period picked
  { name: "insights sleep, nights kept", path: "/insights?tab=sleep", answer: nightsKept },
  { name: "insights meals", path: "/insights?tab=meals" },
  { name: "insights this week", path: "/insights?tab=week" }, // 22 Nov: what the review is for, and its steps
  { name: "sleep & meals", path: "/body" },
  { name: "rules", path: "/rules" },
  { name: "rules why", path: "/rules", click: ["Why?"] },
  { name: "rule box", path: "/rules", click: ["New rule|Add a rule|Add rule"] },
  { name: "brief", path: "/", click: ["Plan…", "Morning brief"] },
  // Breaks (breaks/): a break this week with a long name, its band, its days' lines, a day's list, its popup and the
  // chooser of what pauses; Take a break from Pace; and a suggested one in the Inbox.
  { name: "plan break week", path: (base) => onBreak(base), keys: ["3"] },
  // 22 Nov, the user's screenshot: the week, a break and the To-do list open: the band wrapped over five lines
  { name: "plan break week with to-do", path: (base) => onBreak(base), keys: ["w"], click: ["To-do list"], on: "computer" },
  { name: "break day list", path: (base) => onBreak(base), keys: ["d"] }, // beside its hours since 20 Dec (breaks/BreakLane)
  // 25 Dec: the hours had 26 px of a phone's 390 while the day's plan was on its way
  { name: "break day, its plan on the way", path: (base) => onBreak(base), answer: () => ({ plan: HELD }), keys: ["d"] },
  { name: "break popup", path: (base) => onBreak(base), keys: ["3"], each: ".fr-break-band", most: 1 },
  { name: "break popup pauses", path: (base) => onBreak(base), keys: ["3"], each: ".fr-break-band", most: 1, after: "Every repeating event" },
  { name: "take a break", path: "/", click: ["Plan…", "Pace", "Take a break"] },
  // its Work list, the widest menu: on a phone its hints wrap inside the screen (6 Dec: it was 440px on a 390px screen)
  { name: "take a break work list", path: "/", click: ["Plan…", "Pace", "Take a break", "Work during the break"] },
  { name: "inbox suggested break", path: async (base) => (await onBreak(base), "/inbox") },
  { name: "what changed", path: "/", click: ["Plan…", "What changed"] },
  { name: "other ways", path: "/", click: ["Plan…", "Other ways"] },
  { name: "shove", path: "/", click: ["Plan…", "Shove"] },
  { name: "pace", path: "/", click: ["Plan…", "Pace"] },
  { name: "ask", path: "/", click: ["Plan…", "Ask "] },
  // 24 Dec: None as the AI: its box, and what the menu and Ask say instead of asking
  { name: "ask, no AI", path: "/", answer: noAi, click: ["Plan…", "Ask "] },
  { name: "the AI's box, None", path: "/settings/integrations?open=ai", answer: noAi },
  { name: "triage", path: "/?triage" },
  { name: "triage, late work", path: "/?triage", answer: lateOptions, click: ["Pick an event to work through…"] },
  { name: "update popup", path: "/settings/updates", answer: () => ({ update_status: UPDATE }), click: ["See what's new"] },
  // 18 Nov: test users (H224): the code box, a long name the site knows the code by, a code it doesn't know, and the
  // popup offering a version for test users
  { name: "updates test user box", path: "/settings/updates", answer: () => ({ update_status: UPDATE }) },
  { name: "updates test user", path: "/settings/updates", answer: () => ({ update_status: TESTER({ name: "Alexandria Montgomery-Okonkwo", known: true }) }) },
  { name: "updates test code unknown", path: "/settings/updates", answer: () => ({ update_status: TESTER({ name: null, known: false }) }) },
  { name: "update popup test users", path: "/settings/updates", answer: () => ({ update_status: TESTER({ name: "Ana", known: true }) }), click: ["See what's new"] },
  { name: "terms changed", path: "/", answer: async (base) => ({ terms: { ...(await (await fetch(`${base}/api/q/terms`)).json()), accepted: "2026-01-01", needed: true, changes: ["Section 3 says plainly what Friday's code comes with", "The section on which law applies is gone"] } }) },
  { name: "setup walk", path: "/settings/integrations", click: ["Change a Setup answer", "All of Setup"], then: Array(16).fill("Start walking|Next stop|Continue") },
  { name: "setup, an answer from the last page", path: "/settings/integrations", click: ["Change a Setup answer", "All of Setup"], then: [...Array(14).fill("Start walking|Next stop"), "Heavy days"] },
  // 24 Dec: Restore… under "Back up": its list, what goes, and the way back to today (a "…" here would be a menu's)
  { name: "restore, which one", path: "/settings/integrations", answer: () => ({ backups: BACKUPS() }), click: ["Restore"] },
  { name: "restore, what goes", path: "/settings/integrations", answer: () => ({ backups: BACKUPS(), backup_look: { file: "b", name: "Wed, Dec 31, 2025, 3:30am", said: "What you did since then goes: 126 to-dos added, 12 events added only in Friday, 84 ticked off, 37 other changes.", nothing: false } }), click: ["Restore", "Wed, Dec 31, 2025, 3:30am"] },
  { name: "restored", path: "/settings/integrations", answer: () => ({ backups: BACKUPS({ restored: "Wed, Dec 31, 2025, 3:30am", come_back: "a" }) }) },
  ...SETTINGS.map((s) => ({ name: `settings ${s}`, path: `/settings/${s}`, open: true })),
  { name: "integrations boxes", path: "/settings/integrations", each: "[data-integration]", open: true },
]

const BACKUPS = (went = {}) => ({ backups: [["a", "today, 12:45pm", true], ["c", "last night, 3:30am", false], ["b", "Wed, Dec 31, 2025, 3:30am", false]].map(([file, name, before]) => ({ file, name, at: "2025-12-31T03:30", before })), restored: null, come_back: null, ...went })

// A newer Friday to update to, as Settings → Updates would show one (a Friday run from its code never looks).
const NOTES = (v) => ({ version: v, released: "2026-11-10", summary: `Friday ${v} plans around your shifts and reads your school's calendar feeds.`, new: ["Shifts from When I Work, Deputy and Homebase, planned around like classes"], changed: ["Settings open where you left them"], fixed: ["Sync now after the Mac wakes from sleep"] })
const UPDATE = { checks: true, have: "0.3.3", last_checked: new Date().toISOString(), state: "idle", progress: 0, message: null, versions: [NOTES("0.4.0"), NOTES("0.3.4")], popup: false, whats_new: [], restart: "now", staged: null }
const TESTER = (said) => ({ ...UPDATE, versions: [{ ...NOTES("0.4.1"), test: true }, NOTES("0.4.0")], test_user: { code: "K7QF-29XM", ...said } })

// What the popups show: Alex's sample has exams but no projects or ongoing projects, so one of each is made once,
// with long names and a step of every kind, and its address given.
const made = {}
async function opened(base, kind) {
  const q = async (name) => (await fetch(`${base}/api/q/${name}`)).json()
  const c = async (name, body) => (await fetch(`${base}/api/c/${name}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })).json()
  if (kind === "exam") return `/projects?exam=${(await q("exams"))[0].item.id}`
  if (!made[kind]) {
    if (kind === "project") {
      const due = new Date(Date.now() + 20 * 86_400_000).toISOString().slice(0, 10)
      const id = (await c("add", { title: "Rocketry design review", preset: "Project", due: `${due}T17:00`, duration_min: 600, area: "Rocketry" })).result.item.id
      for (const [title, minutes] of [["Research", 120], ["Draft the slides on the recovery system and the parachute deployment altitude", 240], ["Rehearse", 60], ["Print handouts", 30]]) await c("add", { title, parent_id: id, duration_min: minutes })
      await c("add", { title: "Lab notebook cleanup", preset: "Project", duration_min: 240 }) // another, for its Project menu
      made[kind] = `/projects?id=${id}`
    } else made[kind] = `/projects?ongoing=${(await c("ongoing_add", { title: "Guitar practice", hours_per_week: 4, area: null })).result.id}`
    await wait(1500) // planned
  }
  return made[kind]
}

// Four to-dos with every way a length is said in the details, made once with long names (24 Dec, change 7).
const lengthsMade = {}
async function lengthOf(base, which) {
  if (!lengthsMade[which]) {
    const c = async (name, body) => (await fetch(`${base}/api/c/${name}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })).json()
    const add = async (title, more = {}) => (await c("add", { title, preset: "Assignment", ...more })).result.item.id
    const id = await add(`Linear algebra problem set ${which}: problems 1-8, and the long proof at the end of chapter 4`, which === "yours" ? { duration_min: 240 } : {})
    if (which === "half") await c("progress", { id, share: 0.5 })
    if (which === "timed") {
      // an hour and a quarter of yesterday, by the sample's own clock
      const { today } = await (await fetch(`${base}/api/q/calendar?start=2026-01-01&days=1`)).json()
      const day = new Date(Date.parse(`${today}T00:00Z`) - 86_400_000).toISOString().slice(0, 10)
      await c("log", { id, start: `${day}T13:00`, end: `${day}T14:15` })
    }
    lengthsMade[which] = id
    await wait(1500) // planned
  }
  return `/todo?item=${lengthsMade[which]}`
}

// A break from today for five days with a long name, and an all-day "Spring break" a few weeks on that the Inbox
// suggests as one; made once a width, and the break deleted when the width is done (offBreak): 21 Nov, made at
// 1440px it stayed for 390px, whose week was then all Off break with no block to open.
let breakMade = null
let spring = false
async function onBreak(base) {
  if (!breakMade) {
    const c = async (name, body) => (await fetch(`${base}/api/c/${name}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })).json()
    // the sample's own days, not this computer's or UTC's: past midnight here it can still be yesterday there, and the
    // break began on the last day in view (22 Dec, 2am: ten notes "cut", two pages with no list)
    const { today } = await (await fetch(`${base}/api/q/calendar?start=2026-01-01&days=1`)).json()
    const day = (n) => new Date(Date.parse(`${today}T00:00Z`) + n * 86_400_000).toISOString().slice(0, 10)
    const made = await c("vacation_add", { name: "Thanksgiving break at my grandparents' house in Vermont", start: day(0), end: day(4) })
    if (!spring) await c("add", { title: "Spring break", when: "fixed", start: `${day(20)}T00:00`, end: `${day(27)}T00:00` })
    spring = true
    breakMade = made.result.vacation.id
    await wait(1500) // planned
  }
  return "/"
}

// An event an hour from now, made once: on a weekend Alex's sample has none where a phone's week starts (21 Nov,
// Saturday: the event category menu had no event to open at 390px).
let eventMade = null // its number
async function withEvent(base) {
  if (!eventMade) {
    const at = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}T${String(d.getHours()).padStart(2, "0")}:00`
    const start = new Date(Date.now() + 3_600_000)
    const body = { title: "Study group", when: "fixed", start: at(start), end: at(new Date(start.getTime() + 3_600_000)) }
    const added = await fetch(`${base}/api/c/add`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
    eventMade = (await added.json()).result.item.id
    await wait(1500) // planned
  }
  return "/"
}

/** A whole-day event today, made once, to skip or go to. */
let wholeDayMade = false
async function withWholeDay(base) {
  if (wholeDayMade) return "/"
  // the date the calendar opens on, which turns at midnight by Friday's clock; `today` is your planning day's, which turns
  // at 4am (30 Dec: checked at 3am the event was yesterday's, and a narrow page shows only today)
  const { now } = await (await fetch(`${base}/api/q/calendar?start=2026-01-01&days=1`)).json()
  const today = now.slice(0, 10)
  const next = new Date(Date.parse(`${today}T00:00Z`) + 86_400_000).toISOString().slice(0, 10)
  const body = { title: "Career fair and the evening's company dinners", when: "fixed", start: `${today}T00:00`, end: `${next}T00:00`, blocks_time: true }
  await fetch(`${base}/api/c/add`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
  wholeDayMade = true
  await wait(1500) // planned
  return "/"
}

/** The details of a to-do that repeats. */
async function repeating(base) {
  const items = await (await fetch(`${base}/api/q/items?status=todo`)).json()
  return `/todo?item=${items.find((i) => i.series_id !== null && i.when !== "fixed").id}`
}

async function offBreak(base) {
  if (!breakMade) return
  await fetch(`${base}/api/c/vacation_delete`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ id: breakMade }) })
  breakMade = null
  await wait(1500) // planned again
}


// In the page: the Now dock as tall as it gets with a sleep row, a meal row and another timer's row up (about 110px
// more than the sample shows at most hours), so the room a page leaves for it is checked at its tallest.
const TALL_DOCK = `new Promise((done) => {
  const dock = document.querySelector("[data-tour=now]")
  if (dock && !dock.querySelector("[data-tall-dock]")) {
    const rows = document.createElement("div")
    rows.setAttribute("data-tall-dock", "")
    rows.style.height = "110px"
    dock.prepend(rows)
  }
  requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 50)))
})`

/** In the page: words typed in a field, as React hears them. */
const TYPE = (field, words) => `(() => {
  const el = document.querySelector(${JSON.stringify(field)})
  if (!el) return false
  el.focus()
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, ${JSON.stringify(words)})
  el.dispatchEvent(new Event("input", { bubbles: true }))
  return true
})()`

async function look(page, label, findings, width) {
  await evaluate(page, TALL_DOCK)
  const found = await evaluate(page, DETECT)
  for (const f of found) findings.push({ state: label, width, ...f })
  if (process.env.OVERFLOW_PROGRESS) console.error(`${width}px ${label}: ${found.length}`)
  if (found.length && shots) {
    mkdirSync(shots, { recursive: true })
    const { data } = await page("Page.captureScreenshot", { format: "png" })
    writeFileSync(path.join(shots, `${width}-${label.replace(/[^a-z0-9]+/gi, "-")}.png`), Buffer.from(data, "base64"))
  }
  return found.length
}


const PHONE = 600 // src/shell/layout.ts
/** What the Plan menu has is under a phone's More tab. */
const byMore = (name) => (name === "Plan…" ? ["More"] : name === "Breaks|Plan…" ? ["More", "Breaks"] : [name])

async function visit(page, base, state, width, findings) {
  const steps = async () => {
    for (const k of state.keys ?? []) await press(page, k), await evaluate(page, SETTLE)
    if (state.pick) {
      const picked = `!!document.querySelector('[aria-label$=" picked"]')`
      const pick = async () => {
        await until(page, `document.querySelectorAll(${JSON.stringify(state.pick)}).length`)
        // the last ones: a past block (done or missed) can't be picked
        const some = await evaluate(page, `[...document.querySelectorAll(${JSON.stringify(state.pick)})].slice(-${state.most ?? 2}).map((el) => (el.scrollIntoView({ block: "center" }), el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, metaKey: true })))).length`)
        if (some) await evaluate(page, SETTLE)
        return some && (await until(page, picked))
      }
      // late in the evening a day has none left to pick (25 Dec): the next page's
      if (!(await pick()) && !((await until(page, CLICK("Next"))) && (await evaluate(page, SETTLE), await pick()))) throw new Error(`no bar of picked things after ⌘-clicking ${state.pick}`)
    }
    for (const name of width < PHONE ? (state.click ?? []).flatMap(byMore) : (state.click ?? [])) {
      if (name.endsWith("?") && !name.endsWith("Why?")) {
        await evaluate(page, CLICK(name.slice(0, -1))) // only where there is one (the menu of a narrow window)
        await evaluate(page, SETTLE)
        continue
      }
      if (!(await until(page, CLICK(name)))) throw new Error(`no "${name}" to press`)
      await evaluate(page, SETTLE)
    }
    if (state.waits && !(await until(page, `document.body.innerText.includes(${JSON.stringify(state.waits)})`))) throw new Error(`"${state.waits}" never said`)
  }
  await go(page, base, typeof state.path === "function" ? await state.path(base) : state.path)
  const scope = typeof state.open === "string" ? state.open : ".fr-gutter"
  if (state.open) await evaluate(page, `document.querySelectorAll(${JSON.stringify(`${scope} [aria-expanded="false"]:not([aria-haspopup])`)}).forEach((b) => b.click())`).then(() => evaluate(page, SETTLE))
  await steps()
  if (state.type) {
    if (!(await until(page, TYPE(".ph-sheet input, " + '[role=dialog] input[aria-label="Search"], input[aria-label^="Add a"], textarea[aria-label^="Add a"]', state.type)))) throw new Error("no add box to type in")
    await wait(600) // read, and its length back
    await evaluate(page, SETTLE)
  }
  if (!state.each) {
    await look(page, state.name, findings, width)
    for (const [step, name] of (state.then ?? []).entries()) {
      if (!(await evaluate(page, CLICK(name)))) break
      await evaluate(page, SETTLE)
      await look(page, `${state.name}, step ${step + 2}`, findings, width)
    }
    return
  }
  const count = Math.min(await until(page, `document.querySelectorAll(${JSON.stringify(state.each)}).length`), state.most ?? 99)
  if (!count) throw new Error(`nothing matches ${state.each}`)
  for (let i = 0; i < count; i++) {
    const label = await evaluate(page, `(() => { const el = document.querySelectorAll(${JSON.stringify(state.each)})[${i}]; if (!el) return null; el.scrollIntoView({ block: "center" }); el.click(); return (el.getAttribute("data-integration") || el.getAttribute("aria-label") || el.textContent || "").replace(/\\s+/g, " ").trim().slice(0, 40) })()`)
    if (label === null) break
    await evaluate(page, SETTLE)
    if (state.open) await evaluate(page, `document.querySelectorAll('[role=dialog] [aria-expanded="false"]:not([aria-haspopup])').forEach((b) => b.click())`).then(() => evaluate(page, SETTLE))
    for (const name of [state.after ?? []].flat()) {
      if (!(await until(page, CLICK(name)))) throw new Error(`no "${name}" to press in ${label}`)
      await evaluate(page, SETTLE)
    }
    await look(page, `${state.name}: ${label}`, findings, width)
    if (state.keep) {
      // a row of a popup: closed again by its own button, the popup staying open
      await evaluate(page, `(() => { const el = document.querySelectorAll('[aria-expanded="true"]:not([aria-haspopup])'); el.forEach((b) => b.click()) })()`)
      await evaluate(page, SETTLE)
      continue
    }
    if (state.after) await press(page, "Escape") // the open list first, then the card
    await press(page, "Escape")
    await evaluate(page, SETTLE)
  }
}

async function main() {
  const started = Date.now()
  const given = option("--url")
  const sample = given ? { base: given.replace(/\/$/, ""), stop: () => {} } : await serveSample({ prefix: "friday-overflow-" })
  const { page, close, answer } = await openChrome()
  const findings = []
  const problems = []
  try {
    for (const width of [...widths, ...between]) {
      const [w, h] = SIZES[width] ?? [width, 900]
      await page("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: false })
      for (const state of STATES) {
        if (only && !only.split("|").some((o) => state.name.includes(o))) continue
        if (state.on && (state.on === "phone") !== width < PHONE) continue
        if (!widths.includes(width) && !state.also?.includes(width)) continue
        const began = Date.now()
        try {
          await answer(state.answer && (await state.answer(sample.base)))
          await visit(page, sample.base, state, width, findings)
        } catch (error) {
          problems.push(`${width}px ${state.name}: ${error.message}`)
        }
        if (process.env.OVERFLOW_PROGRESS) console.error(`  ${width}px ${state.name} took ${((Date.now() - began) / 1000).toFixed(1)}s`)
      }
      await offBreak(sample.base)
    }
  } finally {
    close()
    sample.stop()
  }
  for (const f of findings) console.log(`${f.width}px  ${f.state}\n  ${f.kind} ${f.by}\n  at ${f.where}\n  "${f.text}"`)
  for (const p of problems) console.log(`couldn't look: ${p}`)
  const seconds = Math.round((Date.now() - started) / 1000)
  console.log(`${findings.length} overflow${findings.length === 1 ? "" : "s"} found, ${problems.length} page${problems.length === 1 ? "" : "s"} not reached, in ${seconds}s`)
  process.exit(findings.length || problems.length ? 1 : 0)
}

for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => process.exit(130))

main().catch((error) => {
  console.error(error)
  process.exit(2)
})
