#!/usr/bin/env node
// The layout check's own rules on made-up pages, in headless Chrome (30 Nov: the Projects timeline's label sat on its
// diamond and no rule looked for words over a mark; the check had no tests of its own). Exits 1 on a wrong answer.
//
//   node web/scripts/overflow-detect.test.mjs

import { readFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { evaluate, load, openChrome } from "./browser.mjs"

const detect = readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), "overflow-detect.js"), "utf8")
const page = (body) => "data:text/html," + encodeURIComponent(`<!doctype html><body style="margin:0;font:11px monospace">${body}</body>`)
// the timeline's diamond (10px turned 45°, a 2px ring) and its label `gap` px past the diamond's center
const timeline = (gap) => `<div style="position:relative;width:300px;height:26px">
  <span data-milestone style="position:absolute;left:95px;top:8px;width:10px;height:10px;transform:rotate(45deg);background:#222;box-shadow:0 0 0 2px #7c6"></span>
  <span style="position:absolute;left:${100 + gap}px;top:5px;white-space:nowrap;color:#e55">Exam Sun 13</span></div>`
// the Now dock at the window's foot, 147px tall as with its morning rows up, and a bar of picked things floating at
// `bottom` px with its own layer (z) above or below the dock's (3 Dec, the user's screenshot)
const dock = `<div data-tour="now" style="position:fixed;left:100px;right:100px;bottom:0;height:147px;background:#333;z-index:20"></div>`
const pickBar = (bottom, z = 8) => `<div class="fr-float" style="position:fixed;left:50px;right:50px;bottom:${bottom}px;height:44px;z-index:${z};background:#eee"><button style="margin:8px 0 0 160px">Done</button></div>`
const DOCK = "a control under the Now dock, even scrolled to the end"
const MARK = "words over a mark"
const cases = [
  ["the label 6px past the diamond's center is over it (the screenshot)", timeline(6), true, MARK],
  ["the label 12px past it is clear of it", timeline(12), false, MARK],
  ["a dot with a gap before its words is fine", `<span style="display:inline-flex;gap:6px;align-items:center"><span data-mark style="width:7px;height:7px;border-radius:50%;background:#7c6"></span>Lunch</span>`, false, MARK],
  ["words drawn over a marked dot are found", `<div style="position:relative"><span data-mark style="position:absolute;left:0;top:2px;width:8px;height:8px;border-radius:50%;background:#7c6"></span><span style="position:absolute;left:3px;top:0">Due</span></div>`, true, MARK],
  ["a shape not marked as a mark is left alone (a checkbox beside its row's words)", `<div style="position:relative"><span style="position:absolute;left:0;top:2px;width:8px;height:8px;background:#7c6"></span><span style="position:absolute;left:3px;top:0">Done</span></div>`, false, MARK],
  ["a floating bar's button under a taller dock is found (the screenshot: 96px under 147px)", dock + pickBar(96), true, DOCK],
  ["a floating bar standing above the dock is fine", dock + pickBar(159), false, DOCK],
  ["a floating bar drawn over the dock is fine (it's on top)", dock + pickBar(96, 30), false, DOCK],
  ["a button in the page under the dock is found, as before", dock + `<div style="height:100vh;display:flex;align-items:flex-end"><button style="margin:0 0 40px 300px">Accept</button></div>`, true, DOCK],
]

const { page: tab, close } = await openChrome()
let wrong = 0
try {
  for (const [said, body, found, kind] of cases) {
    await load(tab, page(body))
    const findings = (await evaluate(tab, detect)).filter((f) => f.kind === kind)
    const ok = findings.length > 0 === found
    if (!ok) wrong++
    console.log(`${ok ? "ok  " : "WRONG"} ${said}${findings.length ? `: ${findings.map((f) => f.by).join("; ")}` : ""}`)
  }
} finally {
  close()
}
process.exit(wrong ? 1 : 0)
