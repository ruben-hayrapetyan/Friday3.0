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
// Settings → Repeating's row at 390px (4 Dec): a toggle, a dot, the repeat (its title, its words, its menus) and, on the
// right, when it's next and where it's from. `right` is the right column's width rule: "auto" took the row and squeezed
// the repeat to 0px; the fix keeps it to max-content, at most a third of the window (max(120px, 32vw): 125px at 390px).
const repeating = (right, cap = "") => `<div style="width:378px;font:12px monospace"><div style="display:grid;grid-template-columns:36px 10px minmax(0,1fr) ${right} 28px;gap:12px;align-items:center;border-bottom:1px solid #ccc">
  <span style="width:36px;height:20px;background:#9bd"></span><span style="width:10px;height:10px;background:#db4"></span>
  <span style="display:flex;flex-direction:column;gap:2px;min-width:0"><button style="all:unset;font-size:13px;font-weight:600;overflow:hidden;text-overflow:ellipsis">Cornell Rocketry general meeting</button>
    <span style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">Every Wednesday, 7pm–8pm · ends <button style="display:inline-flex;min-width:0;border:1px solid #888;padding:2px 6px"><span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">Never</span><i style="display:inline-block;width:12px;height:12px;background:#888"></i></button>
    · <button style="display:inline-flex;min-width:0;border:1px solid #888;padding:2px 6px"><span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">Rocketry</span><i style="display:inline-block;width:12px;height:12px;background:#888"></i></button></span></span>
  <span style="display:flex;flex-direction:column;align-items:flex-end;gap:2px;${cap}"><span>Next Wed 11 Nov 7pm</span><span>From Clubs; times follow the calendar</span></span>
  <span style="width:28px;height:28px;background:#eee"></span></div></div>`
const SQUEEZED = "a control squeezed past its words"
const OVER = "words drawn over other words"
const HEAD = "a page's button past the side of its head"
// To-do's head (25 Dec): its lists, `beside` them, then View options, in a window `width` px wide
const head = (width, lists, beside = "") => `<div style="width:${width}px"><div class="fr-page-head" style="display:flex;gap:8px;overflow-x:auto;white-space:nowrap;font:12px sans-serif">
  <span class="fr-seg" style="flex:none;width:${lists}px"><button>Short term</button><button style="margin-left:${lists - 160}px">Due</button></span>${beside}<button style="flex:none;width:36px">⋯</button></div></div>`
const lines = (lineHeight) => `<p style="width:120px;font:12px sans-serif;line-height:${lineHeight};margin:0">Words that wrap over three lines here, at this spacing</p>`
const menu = (width, label = "Rocketry") => `<button style="display:inline-flex;width:${width}px;border:1px solid #888;padding:2px 6px;font:12px monospace"><span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${label}</span></button>`
const cases = [
  ["the label 6px past the diamond's center is over it (the screenshot)", timeline(6), true, MARK],
  ["the label 12px past it is clear of it", timeline(12), false, MARK],
  ["a long name cut short with an ellipsis before a mark is clear of it", `<div style="position:relative;font:12px sans-serif"><div style="width:90px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">Prep: PHYS 1112 Prelim 2</div><span data-mark style="position:absolute;left:104px;top:2px;width:10px;height:10px;background:#7c6"></span></div>`, false, MARK],
  ["the same name whole runs over it", `<div style="position:relative;font:12px sans-serif"><div style="white-space:nowrap">Prep: PHYS 1112 Prelim 2</div><span data-mark style="position:absolute;left:104px;top:2px;width:10px;height:10px;background:#7c6"></span></div>`, true, MARK],
  ["a dot with a gap before its words is fine", `<span style="display:inline-flex;gap:6px;align-items:center"><span data-mark style="width:7px;height:7px;border-radius:50%;background:#7c6"></span>Lunch</span>`, false, MARK],
  ["words drawn over a marked dot are found", `<div style="position:relative"><span data-mark style="position:absolute;left:0;top:2px;width:8px;height:8px;border-radius:50%;background:#7c6"></span><span style="position:absolute;left:3px;top:0">Due</span></div>`, true, MARK],
  ["a shape not marked as a mark is left alone (a checkbox beside its row's words)", `<div style="position:relative"><span style="position:absolute;left:0;top:2px;width:8px;height:8px;background:#7c6"></span><span style="position:absolute;left:3px;top:0">Done</span></div>`, false, MARK],
  ["a popup's title over a mark on the page under it is its own layer", `<div style="position:relative;height:40px"><span data-mark style="position:absolute;left:20px;top:10px;width:10px;height:10px;background:#7c6"></span></div><div class="fr-float" style="position:fixed;left:0;top:0;width:200px;background:#222;color:#fff;font:16px serif">PHYS 1112 Prelim 2</div>`, false, MARK],
  ["a floating bar's button under a taller dock is found (the screenshot: 96px under 147px)", dock + pickBar(96), true, DOCK],
  ["a floating bar standing above the dock is fine", dock + pickBar(159), false, DOCK],
  ["a floating bar drawn over the dock is fine (it's on top)", dock + pickBar(96, 30), false, DOCK],
  ["a button in the page under the dock is found, as before", dock + `<div style="height:100vh;display:flex;align-items:flex-end"><button style="margin:0 0 40px 300px">Accept</button></div>`, true, DOCK],
  ["Repeating's row as it was at 390px: its menus are empty boxes", repeating("auto"), true, SQUEEZED],
  ["Repeating's row as it was at 390px: its words are drawn over where it's from", repeating("auto"), true, OVER],
  ["Repeating's row as it is now: its menus show their words", repeating("minmax(0,max-content)", "text-align:right;max-width:125px"), false, SQUEEZED],
  ["Repeating's row as it is now: nothing drawn over anything", repeating("minmax(0,max-content)", "text-align:right;max-width:125px"), false, OVER],
  ["lines of a paragraph at usual spacing aren't over each other", lines(1.2), false, OVER],
  ["nor a tight heading's, set solid", lines(1), false, OVER],
  ["lines squeezed to 10px apart in 12px text are", lines("10px"), true, OVER],
  ["words placed over other words are found", `<div style="position:relative;font:12px sans-serif"><span>Next Wed 11 Nov</span><span style="position:absolute;left:20px;top:2px">From Clubs</span></div>`, true, OVER],
  ["a popup's words over the page's are its own layer", `<p style="font:12px sans-serif">The page under it</p><div role="dialog" style="position:fixed;left:0;top:0;background:#fff;font:12px sans-serif">A popup over the page</div>`, false, OVER],
  ["a screen reader's words over others aren't drawn", `<div style="position:relative;font:12px sans-serif"><span>Shown</span><span style="position:absolute;left:0;top:0;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)">For a screen reader</span></div>`, false, OVER],
  ["a heading set solid, its em boxes 2px together, reads fine (the brief's \"Good morning\")", `<h1 style="width:240px;font:600 40px serif;line-height:0.95;margin:0">Good morning</h1>`, false, OVER],
  ["a button showing its count, its words wrapped onto a line out of sight (a break day's line)", `<button style="display:flex;flex-direction:row-reverse;flex-wrap:wrap;overflow:hidden;height:22px;width:60px;font:11.5px sans-serif;padding:0 8px"><span style="line-height:22px">0/2</span><span style="line-height:22px;white-space:nowrap">2 things to do</span></button>`, false, SQUEEZED],
  ["a note wider than its band, wrapped onto a line out of sight (a break's band beside its day's list, 22 Dec)", `<div style="display:flex;flex-wrap:wrap;width:94px;height:22px;box-sizing:border-box;padding:3px 8px;font:12px/16px sans-serif;overflow:hidden;background:#cde"><b style="flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">Thanksgiving break</b><span style="flex:none;white-space:nowrap">Light · about 2h a day</span></div>`, false, "text cut by its box"],
  ["the same note cut at the band's side, on the line that shows, is still found", `<div style="display:flex;width:94px;height:22px;box-sizing:border-box;padding:3px 8px;font:12px/16px sans-serif;overflow:hidden;background:#cde"><span style="flex:none;white-space:nowrap">Light · about 2h a day</span></div>`, true, "text cut by its box"],
  ["a button folded out of sight top to bottom isn't squeezed", `<div style="height:0;overflow:hidden">${menu(120, "Breakfast ×6")}</div>`, false, SQUEEZED],
  ["buttons past the end of a line that ends in an ellipsis are cut whole, not squeezed (Insights at 390px)", `<div style="width:160px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:12px sans-serif"><button>Dinner ×6</button> 5 of 6 h · <button>Breakfast ×6</button> · <button>Lunch ×5</button></div>`, false, SQUEEZED],
  ["a menu cut to a few letters and a dot still says what it is", menu(56), false, SQUEEZED],
  ["one squeezed to a sliver doesn't", menu(16), true, SQUEEZED],
  ["a button of an icon alone has no words to squeeze", `<button aria-label="Delete" style="width:16px;height:16px;padding:0"><svg width="12" height="12"></svg></button>`, false, SQUEEZED],
  ["a menu scrolled out of its list is still whole", `<div style="height:40px;overflow:auto"><div style="height:200px"></div>${menu(120)}</div>`, false, SQUEEZED],
  ["a squeezed row under the fold of a scrolling column, in a box that cuts, is found (Settings' column)", `<div style="height:200px;overflow:hidden"><div style="height:200px;overflow:auto"><div style="height:400px"></div>${repeating("auto")}</div></div>`, true, OVER],
  ["and its menus too", `<div style="height:200px;overflow:hidden"><div style="height:200px;overflow:auto"><div style="height:400px"></div>${repeating("auto")}</div></div>`, true, SQUEEZED],
  ["words scrolled under a sticky header with a background are covered, not crossed", `<div style="height:80px;overflow:auto;font:12px sans-serif"><div style="position:sticky;top:0;background:#fff;height:20px">Sat 5</div><div style="height:6px"></div><div style="margin-top:-24px">9:30am–10:30am</div><div style="height:200px"></div></div>`, false, OVER],
  ["a card with a background over the page's words covers them", `<div style="position:relative;font:12px sans-serif"><span>Next Wed 11 Nov</span><span style="position:absolute;left:20px;top:2px;background:#fff">From Clubs</span></div>`, false, OVER],
  ["words under a see-through box are crossed all the same", `<div style="position:relative;font:12px sans-serif"><span>Next Wed 11 Nov</span><span style="position:absolute;left:20px;top:2px;border:1px solid #888">From Clubs</span></div>`, true, OVER],
  ["a block scrolled out of the hours isn't under the header above them", `<div style="font:12px sans-serif"><div style="height:20px">This week</div><div style="height:100px;overflow:auto"><div style="height:300px;margin-top:-30px"></div></div></div><script>document.currentScript.previousElementSibling.lastElementChild.innerHTML = '<div style="height:60px"></div><div>MATH 1910 WebWork 9</div><div style="height:400px"></div>'; document.currentScript.previousElementSibling.lastElementChild.scrollTop = 70</script>`, false, OVER],
  ["a page's button pushed out of its head by what's beside it is found", head(390, 300, `<span style="flex:none;width:80px">Replanning</span>`), true, HEAD],
  ["one that fits isn't", head(390, 300), false, HEAD],
  ["tabs that scroll sideways are fine: the next one shows at the edge (Insights)", head(390, 500).replace(/<button style="flex:none.*?<\/button>/, ""), false, HEAD],
  ["words scrolled under others in a list are still apart", `<div style="height:30px;overflow:auto;font:12px sans-serif"><p style="margin:0">One</p><p style="margin:0">Two</p><p style="margin:0">Three</p></div>`, false, OVER],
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
