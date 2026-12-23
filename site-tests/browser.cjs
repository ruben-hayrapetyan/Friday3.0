// A made-up browser for the site's own scripts (23 Dec, the audit): one of its pages read into elements, a clock that
// moves only when told (setTimeout, requestAnimationFrame and performance.now go by it), answers from the site written
// down beforehand, and what a person does on the page, in order. Only what the scripts here use is made up.
//
//   node browser.cjs SCENARIO.json    → the last line printed: what each step saw, as JSON
// A scenario: { page, scripts, url, agent, platform, touch, width, reduced, stored, clock, answers, steps }.
// `answers`: by address, each asked's answer in turn, the last again after that: { status, body, after } or "offline".
// `steps`: { click | type+value | submit | hash, then wait: ms, then see: "a JS expression" }.
const fs = require("fs")
const scene = JSON.parse(fs.readFileSync(process.argv[2], "utf8"))

// the page's elements
const VOID = new Set(["meta", "link", "img", "input", "br", "hr", "path", "source"])
const decode = (s) => s.replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&")
class Style {
  setProperty(name, value) { this[name] = value }
}
class Node {
  constructor(tag) {
    this.tag = tag; this.attrs = {}; this.children = []; this.parentNode = null; this.style = new Style(); this.heard = {}
    this.dataset = new Proxy(this, {
      get: (n, k) => n.attrs["data-" + k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())],
      set: (n, k, v) => { n.attrs["data-" + k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())] = String(v); return true },
    })
    const names = () => (this.attrs.class || "").split(/\s+/).filter(Boolean)
    this.classList = {
      contains: (c) => names().includes(c), add: (...c) => { this.attrs.class = [...new Set([...names(), ...c])].join(" ") },
      remove: (...c) => { this.attrs.class = names().filter((n) => !c.includes(n)).join(" ") },
      toggle: (c, on = !names().includes(c)) => { this.classList[on ? "add" : "remove"](c) },
    }
  }
  get id() { return this.attrs.id || "" }
  get className() { return this.attrs.class || "" }
  set className(v) { this.attrs.class = v }
  get hidden() { return "hidden" in this.attrs }
  set hidden(on) { if (on) this.attrs.hidden = ""; else delete this.attrs.hidden }
  get disabled() { return "disabled" in this.attrs }
  set disabled(on) { if (on) this.attrs.disabled = ""; else delete this.attrs.disabled }
  get checked() { return "checked" in this.attrs }
  set checked(on) { if (on) this.attrs.checked = ""; else delete this.attrs.checked }
  get value() { return this.typed ?? this.attrs.value ?? (this.tag === "textarea" ? this.textContent : "") }
  set value(v) { this.typed = String(v) }
  get name() { return this.attrs.name || "" }
  get type() { return this.attrs.type || "" }
  get firstChild() { return this.children[0] || null }
  get lastChild() { return this.children[this.children.length - 1] || null }
  get textContent() { return this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join("") }
  set textContent(v) { this.children = v === "" ? [] : [String(v)] }
  set innerHTML(v) { this.children = []; parse(String(v), this) }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null }
  setAttribute(k, v) { this.attrs[k] = String(v) }
  removeAttribute(k) { delete this.attrs[k] }
  appendChild(n) { if (n.parentNode) n.remove(); n.parentNode = this; this.children.push(n); return n }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter((c) => c !== this); this.parentNode = null }
  addEventListener(kind, run) { (this.heard[kind] ||= []).push(run) }
  getBoundingClientRect() { return { width: 132, height: 200, left: 0, top: 0 } }
  get offsetWidth() { return 100 }
  get clientWidth() { return scene.width || 1200 }
  all() { return this.children.flatMap((c) => (typeof c === "string" ? [] : [c, ...c.all()])) }
  querySelectorAll(q) { return this.all().filter((n) => q.split(",").some((one) => matches(n, one.trim(), this))) }
  querySelector(q) { return this.querySelectorAll(q)[0] || null }
  closest(q) { for (let n = this; n; n = n.parentNode) if (matches(n, q)) return n; return null }
  get elements() {
    const fields = this.querySelectorAll("input, textarea"), found = {}
    for (const f of fields) if (f.name) (found[f.name] ||= []).push(f)
    for (const [k, v] of Object.entries(found)) found[k] = v[0].type !== "radio" ? v[0] : {
      get value() { return (v.find((r) => r.checked) || { value: "" }).value }, set value(to) { v.forEach((r) => { r.checked = r.value === to }) } }
    return found
  }
}
const simple = (n, part) => {
  const bits = part.match(/^[a-z0-9]+|\.[\w-]+|#[\w-]+|\[[^\]]+\]/gi) || []
  return bits.join("") === part && bits.every((b) =>
    b[0] === "." ? n.classList.contains(b.slice(1)) : b[0] === "#" ? n.id === b.slice(1)
      : b[0] === "[" ? ((m) => m[2] === undefined ? m[1] in n.attrs : n.attrs[m[1]] === m[2])(b.match(/^\[([\w-]+)(?:="?([^"\]]*)"?)?\]$/)) : n.tag === b)
}
function matches(n, selector) {
  const parts = selector.split(/\s+/)
  if (!simple(n, parts.pop())) return false
  for (let up = n.parentNode; parts.length && up; up = up.parentNode) if (simple(up, parts[parts.length - 1])) parts.pop()
  return !parts.length
}
function parse(html, into) {
  const seen = /<!--[\s\S]*?-->|<!doctype[^>]*>|<script\b[^>]*>[\s\S]*?<\/script>|<style\b[^>]*>[\s\S]*?<\/style>|<\/([a-z0-9]+)>|<([a-z0-9]+)((?:\s+[^\s=>\/]+(?:="[^"]*")?)*)\s*\/?>|[^<]+/gi
  let at = into
  for (const m of html.matchAll(seen)) {
    if (m[1]) { let up = at; while (up !== into && up.tag !== m[1]) up = up.parentNode; at = up === into ? at : up.parentNode }
    else if (m[2]) {
      const n = new Node(m[2].toLowerCase())
      for (const a of (m[3] || "").matchAll(/([^\s=]+)(?:="([^"]*)")?/g)) n.attrs[a[1]] = decode(a[2] || "")
      at.appendChild(n)
      if (!VOID.has(n.tag)) at = n
    } else if (!m[0].startsWith("<")) at.children.push(decode(m[0]))
  }
}

// the clock
let now = scene.clock || 0, turn = 0
const opened = now
const due = []
globalThis.setTimeout = (run, ms = 0) => { due.push({ at: now + ms, n: ++turn, run }); return turn }
globalThis.requestAnimationFrame = (run) => setTimeout(() => run(now - opened), 1000 / 60)
Object.defineProperty(globalThis, "performance", { value: { now: () => now - opened } })
Date.now = () => now
const settle = async () => { for (let i = 0; i < 12; i++) await null }
async function wait(ms) {
  const end = now + ms
  for (;;) {
    await settle()
    due.sort((a, b) => a.at - b.at || a.n - b.n)
    if (!due.length || due[0].at > end) break
    const next = due.shift()
    now = Math.max(now, next.at)
    next.run()
  }
  now = end
}

// the rest of the browser
const root = new Node("#document")
parse(fs.readFileSync(scene.page, "utf8"), root)
const windowHeard = {}
const seen = { went: [], reloads: 0, asked: [], copied: [] }
const url = new URL(scene.url || "https://friday-scheduler.com/")
const place = { get hash() { return url.hash }, get href() { return url.href }, set href(to) { seen.went.push(to) }, hostname: url.hostname,
  origin: url.origin, search: url.search, pathname: url.pathname, reload() { seen.reloads++ } }
const put = (name, value) => Object.defineProperty(globalThis, name, { value, configurable: true, writable: true })
put("location", place)
put("navigator", { userAgent: scene.agent || "", platform: scene.platform || "", maxTouchPoints: scene.touch || 0,
  clipboard: { writeText: async (text) => { seen.copied.push(text) } } })
put("document", { querySelector: (q) => root.querySelector(q), querySelectorAll: (q) => root.querySelectorAll(q),
  getElementById: (id) => root.all().find((n) => n.id === id) || null, createElement: (tag) => new Node(tag), documentElement: root.all()[0] })
const stored = scene.stored || {}
put("sessionStorage", scene.stored === null ? { getItem() { throw new Error("refused") }, setItem() { throw new Error("refused") }, removeItem() { throw new Error("refused") } }
  : { getItem: (k) => (k in stored ? stored[k] : null), setItem: (k, v) => { stored[k] = String(v) }, removeItem: (k) => { delete stored[k] } })
put("window", globalThis)
globalThis.innerWidth = scene.width || 1200
globalThis.isSecureContext = true
globalThis.matchMedia = (q) => ({ matches: /reduced-motion/.test(q) ? !!scene.reduced : /max-width: 620px/.test(q) ? innerWidth <= 620 : false })
globalThis.addEventListener = (kind, run) => (windowHeard[kind] ||= []).push(run)
const answers = scene.answers || {}
globalThis.fetch = (address) => new Promise((done, fail) => {
  seen.asked.push(address)
  const turns = answers[address] || ["offline"], a = turns.length > 1 ? turns.shift() : turns[0]
  setTimeout(() => (a === "offline" ? fail(new TypeError("offline")) : done({ status: a.status || 200, json: async () => a.body })), a.after || 0)
})

// Whether a person sees it: not hidden, nor in something hidden, as the page's own rules for `hidden` and the inline
// styles say (what the stylesheets hide by state is checked on their own)
const shows = (n) => { for (let up = n; up && up.tag !== "#document"; up = up.parentNode) if (up.hidden || up.style.display === "none") return false; return true }
const $ = (q) => root.querySelector(q), $$ = (q) => root.querySelectorAll(q)
const words = (n) => n.textContent.replace(/\s+/g, " ").trim()
const fire = (n, kind, more = {}) => {
  const e = { target: n, prevented: false, preventDefault() { this.prevented = true }, ...more }
  for (let up = n; up; up = up.parentNode) (up.heard[kind] || []).forEach((run) => run(e))
  return e
}
;(async () => {
  for (const script of scene.scripts) (0, eval)(fs.readFileSync(script, "utf8"))
  const out = []
  for (const step of scene.steps || []) {
    if (step.click) { const n = $(step.click); if (n.disabled) out.push("disabled: " + step.click); else fire(n, "click") }
    if (step.type) $(step.type).value = step.value
    if (step.submit) fire($(step.submit), "submit")
    if (step.hash) { url.hash = step.hash; (windowHeard.hashchange || []).forEach((run) => run({})) }
    await wait(step.wait || 0)
    if (step.see) out.push(eval(step.see))
  }
  console.log("\n" + JSON.stringify(out))
  process.exit(0)
})()
